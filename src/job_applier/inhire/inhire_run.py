import logging
import time
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.inhire.form_parser import FieldOwner, InHireField
from job_applier.inhire.inhire_browser import InHireBrowser, InHireFormError, SubmissionState
from job_applier.inhire.inhire_guard import InHireGuard
from job_applier.linkedin.browser_window import BrowserClosedError, PageLoadError
from job_applier.linkedin.job_scanner import ScanResult
from job_applier.linkedin.pacer import Pacer
from job_applier.linkedin.rehearsal_evidence import RehearsalEvidence
from job_applier.linkedin.run_stop import StopRun
from job_applier.linkedin.session_guard import SessionBlockedError
from job_applier.models.form_field import FieldAnswer, FormField
from job_applier.models.job_application import JobApplication, ScanStatus
from job_applier.models.resume import Contact
from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.resume.resume_upload_file import MissingResumeError, ResumeUploadFile, ResumeUploadFileLoader
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.application_tracker import ApplicationTracker

logger = logging.getLogger(__name__)

Answers = list[tuple[InHireField, FieldAnswer]]


class InHireRun(ABC):
    """Percorre as vagas da InHire: abre cada página e preenche os campos obrigatórios com resposta segura.

    O que o robô não sabe por natureza (CPF, endereço, listas do site) fica para a pessoa, na janela. Já uma pergunta
    da empresa sem resposta deixa a vaga pendente, sem preencher nada, para ser respondida no painel. O que acontece
    depois de preencher fica com as subclasses.
    """

    PENDING = "com pergunta sem resposta"
    NOT_OPENED = "não abriram"
    CHANGED = "mudaram durante a execução"
    _CONTRACT_TYPE = "contractType"
    _SALARY = "salaryExpectation"
    _COUNTRY_CODE = "+55"

    def __init__(
        self,
        browser: InHireBrowser,
        answerer: FormAnswerer,
        contact: Contact,
        resumes: ResumeUploadFileLoader,
        tracker: ApplicationTracker,
        applications: ApplicationRepository,
        pacer: Pacer,
        evidence_dir: Path,
        max_consecutive_failures: int,
        max_jobs: int | None = None,
        now: Callable[[], datetime] = datetime.now,
        sleep: Callable[[float], None] = time.sleep,
        only_retryable: Callable[[list[JobApplication]], list[JobApplication]] = list,
    ) -> None:
        self._browser = browser
        self._answerer = answerer
        self._contact = contact
        self._resumes = resumes
        self._tracker = tracker
        self._applications = applications
        self._pacer = pacer
        self._evidence_dir = evidence_dir
        self._max_consecutive_failures = max_consecutive_failures
        self._max_jobs = max_jobs
        self._now = now
        self._sleep = sleep
        self._only_retryable = only_retryable
        self._guard = InHireGuard()
        self._tally: Counter[str] = Counter()
        self._consecutive_failures = 0

    @property
    @abstractmethod
    def finished_label(self) -> str:
        """Como o resumo chama as vagas que chegaram ao fim."""

    @abstractmethod
    def _finish(
        self, application: JobApplication, resume: ResumeUploadFile, left: Sequence[str], evidence: RehearsalEvidence
    ) -> None:
        """O que fazer com a página preenchida; left são as perguntas que ficaram para a pessoa."""

    def run(self) -> ScanResult:
        jobs = self._jobs()
        try:
            for position, application in enumerate(jobs, start=1):
                self._process(application)
                if position < len(jobs):
                    self._pacer.after_job(position)
        except StopRun as stop:
            return self._result(stop.status, stop.reason)
        except SessionBlockedError as blocked:
            snapshot = self._browser.save_snapshot("inhire-bloqueio")
            return self._result(ScanStatus.STOPPED, f"{blocked.reason} Página salva em {snapshot}.")
        return self._result(
            ScanStatus.COMPLETED, "Vagas da InHire percorridas." if jobs else "Nenhuma vaga da InHire esperando."
        )

    def _jobs(self) -> list[JobApplication]:
        return self._only_retryable(self._applications.list_ready_for_inhire())[: self._max_jobs]

    def stopped(self, reason: str) -> ScanResult:
        return self._result(ScanStatus.STOPPED, reason)

    def _process(self, application: JobApplication) -> None:
        logger.info("Vaga: %s - %s", application.company, application.title)
        if not self._applications.is_current(application):
            self._skip_changed(application)
            return
        try:
            self._guard.check(self._browser.open_job(application.external_apply_url or ""))
            fields = self._browser.read_form()
            application, resume = self._with_resume(application)
        except InHireFormError as error:
            self._keep_in_queue(application, f"{error} Página salva em {self._browser.save_snapshot('inhire-vaga')}.")
            return
        except (PageLoadError, MissingResumeError, PdfExportError) as error:
            self._keep_in_queue(application, str(error))
            return

        evidence = self._evidence_for(application)
        required = [item for item in fields if item.field.required]
        answers, unknown = self._answers(required, application)
        if unknown:
            self._handle_unknown(application, unknown, evidence)
            return
        left = self._fill(required, answers, evidence)
        self._browser.save_screenshot(evidence.screenshot_path(1))
        self._finish(application, resume, left, evidence)

    def _with_resume(self, application: JobApplication) -> tuple[JobApplication, ResumeUploadFile]:
        """O CV da vaga; o PDF que sumiu do histórico é gerado de novo com a descrição guardada."""
        try:
            return application, self._resumes.load(application)
        except MissingResumeError as error:
            logger.warning("%s Gerando de novo.", error)
        restored = self._tracker.record_restored_resume(application, self._resumes.regenerate(application))
        return restored, self._resumes.load(restored)

    def _answers(
        self, required: Sequence[InHireField], application: JobApplication
    ) -> tuple[Answers, list[FormField]]:
        answers: Answers = []
        unknown: list[FormField] = []
        contract = self._contract_answer(required, application)
        for item in required:
            if item.owner is FieldOwner.PROFILE:
                answers.append((item, FieldAnswer(text=self._from_contact(item.name))))
            elif item.owner is FieldOwner.ANSWERS and (item.name == self._CONTRACT_TYPE or item.field.is_empty()):
                asked = self._with_contract(item, contract)
                answer = self._answerer.answer(asked, application)
                if answer is None:
                    unknown.append(item.field)
                else:
                    answers.append((item, answer))
        return answers, unknown

    def _contract_answer(self, required: Sequence[InHireField], application: JobApplication) -> str | None:
        contract = next((item for item in required if item.name == self._CONTRACT_TYPE), None)
        answer = self._answerer.answer(contract.field, application) if contract else None
        return answer.text if answer else None

    def _with_contract(self, item: InHireField, contract: str | None) -> FormField:
        """O valor de PJ é outro: com o tipo de contrato na mesma tela, a pretensão segue a resposta dada a ele."""
        if item.name != self._SALARY or contract is None:
            return item.field
        return item.field.model_copy(update={"question": f"{item.field.question} {contract}"})

    def _from_contact(self, name: str) -> str:
        phone = "".join(character for character in self._contact.phone if character.isdigit())
        return {
            "name": self._contact.full_name,
            "email": self._contact.email,
            "phone": f"+{phone}" if self._contact.phone.startswith("+") else f"{self._COUNTRY_CODE}{phone}",
            "linkedinUsername": str(self._contact.linkedin_url),
        }[name]

    def _fill(self, required: Sequence[InHireField], answers: Answers, evidence: RehearsalEvidence) -> list[str]:
        """Preenche e devolve o que ficou para a pessoa, na ordem em que aparece na página."""
        filled = set()
        for item, answer in answers:
            if self._browser.fill(item, answer):
                filled.add(item.name)
                evidence.record_answer(item.field, answer.text)
        left = [item for item in required if item.name not in filled and self._is_left(item)]
        for item in left:
            evidence.record_left_to_person(item.field)
        return [item.field.question for item in left]

    @staticmethod
    def _is_left(item: InHireField) -> bool:
        return item.owner is FieldOwner.PROFILE or item.field.is_empty()

    def _handle_unknown(
        self, application: JobApplication, unknown: Sequence[FormField], evidence: RehearsalEvidence
    ) -> None:
        for field in unknown:
            evidence.record_unknown(field)
        evidence.record_result("pendente, há pergunta sem resposta")
        self._tracker.record_unknown_questions(application, unknown)
        self._count_success(self.PENDING)
        logger.info("Pergunta sem resposta: responda no painel e rode de novo.")

    def _evidence_for(self, application: JobApplication) -> RehearsalEvidence:
        resume_name = Path(application.resume_path or application.job_key).stem
        return RehearsalEvidence(self._evidence_dir / f"{self._now():%Y-%m-%d_%H-%M-%S}_{resume_name}", application)

    def _keep_in_queue(self, application: JobApplication, reason: str) -> None:
        logger.warning("%s - %s: %s", application.company, application.title, reason)
        self._tracker.record_attempt(application, reason)
        self._tally[self.NOT_OPENED] += 1
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._max_consecutive_failures:
            raise StopRun(f"{self._consecutive_failures} vagas seguidas falharam. Última: {reason}")

    def _skip_changed(self, application: JobApplication) -> None:
        """A pessoa marcou a vaga no painel depois que a fila foi lida: vale o que ela marcou."""
        logger.info("%s - %s: mudou durante a execução; pulada.", application.company, application.title)
        self._tally[self.CHANGED] += 1

    def _count_success(self, tally: str) -> None:
        self._tally[tally] += 1
        self._consecutive_failures = 0

    def _result(self, status: ScanStatus, reason: str) -> ScanResult:
        changed = (self.CHANGED,) if self._tally[self.CHANGED] else ()
        labels = (self.finished_label, self.PENDING, self.NOT_OPENED, *changed)
        return ScanResult(
            status=status,
            reason=f"{reason} Resultado: {', '.join(f'{self._tally[label]} {label}' for label in labels)}.",
            jobs_seen=self._tally.total(),
            jobs_recorded=self._tally[self.finished_label],
        )


class InHireRehearsal(InHireRun):
    """Ensaio: preenche, guarda o print e fecha. A vaga continua com a pessoa, como estava."""

    @property
    def finished_label(self) -> str:
        return "ensaiadas"

    def _finish(
        self, application: JobApplication, resume: ResumeUploadFile, left: Sequence[str], evidence: RehearsalEvidence
    ) -> None:
        self._tracker.record_inhire_rehearsal(application, f"Ensaio em {evidence.folder.name}")
        evidence.record_result("ensaio concluído, nada foi enviado")
        self._count_success(self.finished_label)
        logger.info("Ensaio concluído, nada foi enviado. Print e respostas em %s", evidence.folder)


class InHireAssistance(InHireRun):
    """Preenche e entrega a janela para a pessoa anexar o CV, aceitar os termos, resolver o captcha e enviar.

    O banco registra o envio iniciado antes de a pessoa assumir, e só a mensagem de sucesso do site muda isso. Janela
    fechada, tempo esgotado ou parada deixam a vaga fora de todas as filas: ela pode ter sido enviada.
    """

    _WAIT_SECONDS = 30 * 60
    _CHECK_SECONDS = 1
    _AFTER_SENDING_SECONDS = 5
    _UNCONFIRMED_NOTES = (
        "Página da InHire entregue para envio, sem confirmação: conferir no e-mail se a inscrição chegou. "
        "O robô não repete esta vaga."
    )

    def __init__(
        self, *args, wait_seconds: int = _WAIT_SECONDS, window: str = "na janela do Firefox", **kwargs
    ) -> None:
        super().__init__(*args, **kwargs)
        self._window = window
        self._wait_seconds = wait_seconds

    @property
    def finished_label(self) -> str:
        return "enviadas"

    def _finish(
        self, application: JobApplication, resume: ResumeUploadFile, left: Sequence[str], evidence: RehearsalEvidence
    ) -> None:
        resume_copy = evidence.folder / resume.name
        resume_copy.write_bytes(resume.content)
        if not self._tracker.record_submission_started(application, self._UNCONFIRMED_NOTES):
            evidence.record_result("não entregue, a vaga mudou durante a execução")
            self._skip_changed(application)
            return
        evidence.record_result("entregue à pessoa; sem confirmação de envio até aqui")
        self._hand_over(left, resume_copy)
        state = self._wait_for_person(application)
        if state is SubmissionState.ALREADY_APPLIED:
            self._tracker.record_already_applied(application, "A InHire avisou que você já estava inscrito nesta vaga.")
            evidence.record_result("já havia uma inscrição nesta vaga")
        else:
            self._tracker.record_applied(application, f"Enviada pela InHire; evidências em {evidence.folder.name}")
            evidence.record_result("candidatura enviada")
            self._browser.save_screenshot(evidence.folder / "confirmacao.png")
        self._count_success(self.finished_label)
        logger.info("Confirmado pela InHire: %s - %s", application.company, application.title)
        self._sleep(self._AFTER_SENDING_SECONDS)

    def _hand_over(self, left: Sequence[str], resume_copy: Path) -> None:
        logger.info("==== AGORA É COM VOCÊ, %s ====", self._window)
        if left:
            logger.info("1. Preencha: %s", "; ".join(left))
        logger.info("%d. Anexe o currículo: %s", 2 if left else 1, resume_copy.resolve())
        logger.info("%d. Confira tudo, aceite os termos e envie.", 3 if left else 2)
        logger.info(
            "Espero até %d minutos. Se você fechar a janela sem enviar, a vaga sai da fila e fica para conferir.",
            self._wait_seconds // 60,
        )

    def _wait_for_person(self, application: JobApplication) -> SubmissionState:
        name = f"{application.company} - {application.title}"
        for _ in range(self._wait_seconds):
            try:
                state = self._browser.submission_state()
            except BrowserClosedError as error:
                raise StopRun(f"A janela foi fechada antes da confirmação da InHire: {name}.") from error
            if state is not SubmissionState.WAITING:
                return state
            self._sleep(self._CHECK_SECONDS)
        raise StopRun(f"O tempo de espera acabou sem a confirmação da InHire: {name}.")

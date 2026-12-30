import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from job_applier.linkedin.easy_apply_form import (
    ApplicationForm,
    EasyApplyFormError,
    EasyApplySubmissionUnconfirmedError,
    EasyApplySubmitClickError,
)
from job_applier.linkedin.easy_apply_run import EasyApplyRun
from job_applier.linkedin.rehearsal_evidence import RehearsalEvidence
from job_applier.linkedin.run_stop import StopRun
from job_applier.models.job_application import JobApplication, ScanStatus

logger = logging.getLogger(__name__)


class EasyApplySubmission(EasyApplyRun):
    """Candidatura real: preenche o formulário como o ensaio e, na tela final, clica em "Enviar candidatura".

    Entram primeiro as vagas que já passaram no ensaio, depois as novas, por aderência. Com daily_limit, para
    ao atingir o limite diário de envios (contado pela data do envio); sem ele, envia a fila toda. Cada envio
    deixa prints, o respostas.txt e o print da confirmação em data/envios, e a página depois do envio fica
    em data/debug, para conferir o layout da confirmação.

    O banco registra o envio iniciado antes do clique, e só a confirmação muda isso. Se ela não aparecer, ou se o
    programa for encerrado no meio, a vaga fica fora de todas as filas até ser conferida no site: tentar de novo
    às cegas poderia enviar a mesma candidatura duas vezes. Sem confirmação, a execução também para.
    """

    _SNAPSHOT_PREFIX = "envio"

    def __init__(
        self,
        *args: Any,
        daily_limit: int | None = None,
        retry_pending: bool = False,
        only_retryable: Callable[[list[JobApplication]], list[JobApplication]] = list,
        today: Callable[[], date] = date.today,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._retry_pending = retry_pending
        self._only_retryable = only_retryable
        self._daily_limit = daily_limit
        self._today = today
        self._sent_before_run: int | None = None

    @property
    def finished_label(self) -> str:
        return "enviadas"

    def _jobs(self) -> list[JobApplication]:
        jobs = self._applications.list_ready_for_submission(self._retry_pending)
        return self._only_retryable(jobs)[: self._max_jobs]

    def _ensure_can_continue(self) -> None:
        if self._daily_limit is None:
            return
        if self._sent_before_run is None:
            self._sent_before_run = self._applications.count_applied_on(self._today())
        if self._sent_before_run + self._tally[self.finished_label] >= self._daily_limit:
            raise StopRun(f"Limite diário de envios atingido ({self._daily_limit}).", ScanStatus.COMPLETED)

    def _finish(self, form: ApplicationForm, application: JobApplication, evidence: RehearsalEvidence) -> None:
        job_id = self._job_id(application)
        try:
            step = form.read_step()
            if not self._tracker.record_submission_started(application):
                self._discard(form, job_id)
                evidence.record_result("não enviada, a vaga mudou durante a execução")
                self._skip_changed(application)
                return
            form.submit(step)
        except EasyApplySubmissionUnconfirmedError as error:
            detail = f"{error}{self._saved_page_note(job_id)}"
            self._tracker.record_submission_unconfirmed(application, detail)
            evidence.record_result(f"envio não confirmado: {error}")
            raise StopRun(f"{application.company} - {application.title}: {detail}")
        except EasyApplySubmitClickError as error:
            self._tracker.record_submission_unconfirmed(application, f"{error} Conferir a vaga no LinkedIn.")
            evidence.record_result(f"envio não confirmado: {error}")
            self._discard(form, job_id)
            self._count_failure(self.FAILED, evidence.folder)
            return
        except EasyApplyFormError as error:
            self._browser.ensure_open()
            self._discard(form, job_id)
            self._tracker.record_failure(application, str(error))
            evidence.record_result(f"erro ao enviar: {error}")
            self._count_failure(self.FAILED, evidence.folder)
            return

        self._tracker.record_applied(application, f"Enviada; evidências em {evidence.folder.name}")
        evidence.record_result("candidatura enviada")
        self._count_success(self.finished_label)
        logger.info("Candidatura enviada: %s - %s", application.company, application.title)
        self._keep_confirmation(form, evidence, job_id)
        form.close_after_sending()

    def _saved_page_note(self, job_id: str) -> str:
        """O navegador pode ter fechado: sem a página salva, o motivo da falha continua registrado."""
        try:
            snapshot = self._browser.save_snapshot(f"{self._SNAPSHOT_PREFIX}-{job_id}")
        except Exception as error:
            logger.warning("Não consegui salvar a página do envio sem confirmação: %r", error)
            return ""
        return f" Página salva em {snapshot}."

    def _keep_confirmation(self, form: ApplicationForm, evidence: RehearsalEvidence, job_id: str) -> None:
        """A candidatura já está registrada: um print que falha não pode interromper a execução."""
        try:
            form.save_screenshot(evidence.folder / "confirmacao.png")
            self._browser.save_snapshot(f"{self._SNAPSHOT_PREFIX}-{job_id}")
        except Exception as error:
            logger.warning("Não consegui guardar a confirmação do envio: %r", error)

    def _completion_message(self) -> str:
        return "Fila de envio percorrida."

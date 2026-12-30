from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from job_applier.models.form_field import FormField
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.models.job_posting import ApplyType, JobPosting
from job_applier.resume.resume_generator import GeneratedResume, JobEvaluation
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.blocking_question_repository import BlockingQuestionRepository
from job_applier.storage.company_response_repository import CompanyResponseRepository
from job_applier.storage.excel_report_writer import ExcelReportWriter
from job_applier.storage.pending_question_notes import PendingQuestionNotes
from job_applier.storage.scan_run_repository import ScanRunRepository
from job_applier.storage.unknown_question_repository import UnknownQuestionRepository


class ApplicationTracker:
    """Registra no banco cada vaga processada e mantém a planilha de acompanhamento em dia."""

    _RECENT_RUNS_IN_REPORT = 100
    _SUBMISSION_STARTED_NOTES = (
        "Envio iniciado, sem confirmação: conferir no LinkedIn se a candidatura foi enviada. O robô não repete esta vaga."
    )
    _UNKNOWN_APPLY_NOTES = (
        "Não reconheci o botão de candidatura: confira no LinkedIn se dá para se candidatar ou se você já se "
        "candidatou. O robô não tenta esta vaga."
    )

    def __init__(
        self,
        applications: ApplicationRepository,
        questions: UnknownQuestionRepository,
        blocking: BlockingQuestionRepository,
        runs: ScanRunRepository,
        responses: CompanyResponseRepository,
        report: ExcelReportWriter,
        project_root: Path,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._applications = applications
        self._questions = questions
        self._blocking = blocking
        self._runs = runs
        self._responses = responses
        self._report = report
        self._project_root = project_root
        self._now = now

    def record(self, generated: GeneratedResume, posting: JobPosting | None = None) -> JobApplication:
        return self._save(
            generated.evaluation,
            posting,
            resume_path=self._relative_to_project(generated.path),
            status=self._status_with_resume(posting),
            notes=self._UNKNOWN_APPLY_NOTES if posting and posting.apply_type is ApplyType.UNKNOWN else None,
        )

    def record_skipped(self, evaluation: JobEvaluation, posting: JobPosting | None, reason: str) -> JobApplication:
        return self._save(evaluation, posting, resume_path=None, status=ApplicationStatus.SKIPPED, notes=reason)

    def record_rehearsal_ready(self, application: JobApplication, notes: str) -> None:
        self._update_status(application, ApplicationStatus.REHEARSED, notes)

    def record_unknown_questions(self, application: JobApplication, fields: Sequence[FormField]) -> None:
        """Guarda as perguntas para o usuário responder e deixa a vaga pendente até lá.

        Perguntas e vaga levam o mesmo instante: assim o resumo do dia sabe quais perguntas são da última
        tentativa (as de tentativas anteriores podem já ter sido respondidas por regras novas).
        """
        moment = self._moment()
        self._blocking.replace(application.id, fields, moment)
        for field in fields:
            options = [option.label for option in field.options]
            self._questions.register(field.question, application.id, moment, field.kind, options)
        self._applications.update_status(
            application.job_key,
            ApplicationStatus.UNKNOWN_QUESTION_PENDING,
            PendingQuestionNotes.write([field.question for field in fields]),
            moment,
        )

    def record_unavailable(self, application: JobApplication, reason: str) -> None:
        self._update_status(application, ApplicationStatus.SKIPPED, reason)

    def record_submission_started(self, application: JobApplication, notes: str = _SUBMISSION_STARTED_NOTES) -> bool:
        """Chamado antes do clique em enviar: se a execução parar a partir daqui, a vaga não volta para a fila.

        Falso quando a pessoa marcou a vaga nesse meio-tempo: a candidatura não pode ser enviada.
        """
        return self._applications.start_submission(application, notes, self._moment())

    def record_inhire_rehearsal(self, application: JobApplication, notes: str) -> None:
        """O ensaio não muda quem envia: a vaga continua esperando pela pessoa."""
        self._update_status(application, ApplicationStatus.MANUAL_APPLICATION_PENDING, notes)

    def record_already_applied(self, application: JobApplication, notes: str) -> None:
        """Candidatura feita em outro momento: sem data de envio, para não contar como enviada hoje."""
        self._update_status(application, ApplicationStatus.APPLIED, notes)

    def record_submission_unconfirmed(self, application: JobApplication, reason: str) -> None:
        """Mantém a vaga fora das filas, agora com o motivo de não haver confirmação."""
        self._update_status(application, ApplicationStatus.SUBMISSION_STARTED, reason)

    def record_applied(self, application: JobApplication, notes: str) -> None:
        self._applications.mark_applied(application.job_key, notes, self._moment())

    def record_failure(self, application: JobApplication, reason: str) -> None:
        self._update_status(application, ApplicationStatus.FAILED, reason)

    def record_attempt(self, application: JobApplication, reason: str) -> None:
        """Anota por que a tentativa não deu certo sem tirar a vaga da fila.

        A data da última mudança fica como está: é por ela que o resumo do dia sabe quais perguntas ainda travam a
        vaga. A anotação vai depois do que já havia e troca a da tentativa anterior, para não crescer sem fim.
        """
        previous = (application.notes or "").partition(PendingQuestionNotes.ATTEMPT_LABEL)[0].strip()
        attempt = f"{PendingQuestionNotes.ATTEMPT_LABEL} {self._moment():%d/%m/%Y %H:%M}: {reason}"
        self._applications.update_notes(application.job_key, f"{previous} {attempt}".strip())

    def record_restored_resume(self, application: JobApplication, path: Path) -> JobApplication:
        """Aponta a vaga para o PDF gerado no lugar do que sumiu e a devolve atualizada."""
        resume_path = self._relative_to_project(path)
        self._applications.update_resume(application.job_key, resume_path)
        return application.model_copy(update={"resume_path": resume_path})

    def refresh_report(self) -> None:
        """Recria a planilha; lança SpreadsheetLockedError se ela estiver aberta no Excel."""
        self._report.write(
            self._applications.list_all(),
            self._questions.list_all(),
            self._runs.list_recent(self._RECENT_RUNS_IN_REPORT),
            self._responses.list_all(),
        )

    @staticmethod
    def _status_with_resume(posting: JobPosting | None) -> ApplicationStatus:
        """O robô só envia Candidatura Simplificada; qualquer outra vaga do LinkedIn fica com a pessoa.

        Sem anúncio (comando cv, a partir de um arquivo), a pessoa pediu só o CV.
        """
        if posting is None or posting.apply_type is ApplyType.EASY_APPLY:
            return ApplicationStatus.CV_GENERATED
        return ApplicationStatus.MANUAL_APPLICATION_PENDING

    def _save(
        self,
        evaluation: JobEvaluation,
        posting: JobPosting | None,
        resume_path: str | None,
        status: ApplicationStatus,
        notes: str | None = None,
    ) -> JobApplication:
        moment = self._moment()
        job = evaluation.job
        return self._applications.save(
            JobApplication(
                job_key=job.key(),
                company=job.company,
                title=job.title,
                location=job.location,
                url=str(job.url) if job.url else None,
                description=job.text,
                locale=evaluation.analysis.locale,
                focus=" + ".join(sorted(evaluation.analysis.focus)),
                is_unwanted_role=evaluation.analysis.is_unwanted_role,
                fit_percentage=evaluation.fit.percentage,
                matched_terms=evaluation.fit.matched_terms,
                missing_terms=evaluation.fit.missing_terms,
                resume_path=resume_path,
                apply_type=posting.apply_type if posting else None,
                external_apply_url=posting.external_apply_url if posting else None,
                applicants=posting.applicants if posting else None,
                posted_on=posting.posted_on if posting else None,
                status=status,
                notes=notes,
                created_at=moment,
                updated_at=moment,
            )
        )

    def _update_status(self, application: JobApplication, status: ApplicationStatus, notes: str) -> None:
        self._applications.update_status(application.job_key, status, notes, self._moment())

    def _moment(self) -> datetime:
        return self._now().replace(microsecond=0)

    def _relative_to_project(self, path: Path) -> str:
        """Caminho relativo à raiz do projeto, válido tanto no Docker quanto no Windows."""
        return path.resolve().relative_to(self._project_root.resolve()).as_posix()

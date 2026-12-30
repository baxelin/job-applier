import logging
import threading
from collections.abc import Callable, Mapping
from datetime import date, datetime, time
from typing import ClassVar

from job_applier.models.job_application import ApplicationStatus, JobApplication, MarkingAction
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.excel_report_writer import SpreadsheetLockedError
from job_applier.storage.job_marking_repository import JobMarkingRepository

logger = logging.getLogger(__name__)


class JobNotFoundError(Exception):
    """Não existe vaga com esse id."""


class JobChangedError(Exception):
    """A vaga já não é a que a pessoa viu, ou a situação dela não aceita essa marcação."""


class CommandRunningError(Exception):
    """Um comando usa a fila de vagas agora."""


class SentDateError(Exception):
    """O dia do envio ainda não chegou."""


class JobMarker:
    """O que a pessoa decide sobre uma vaga: já se candidatou, descartou ou conferiu um envio duvidoso.

    Nenhuma marcação leva a uma situação que o robô envia sozinho. A vaga conferida como não enviada fica para a
    pessoa; se for da InHire, volta para a lista em que o robô só preenche. Só desfazer pode devolver uma vaga à
    fila, e apenas a que já estava nela.
    """

    _WAITING: ClassVar = (MarkingAction.APPLIED, MarkingAction.DISCARDED)
    _CHECKED: ClassVar = (MarkingAction.CONFIRMED_SENT, MarkingAction.CONFIRMED_NOT_SENT)
    _ACTIONS: ClassVar[Mapping[ApplicationStatus, tuple[MarkingAction, ...]]] = {
        ApplicationStatus.MANUAL_APPLICATION_PENDING: _WAITING,
        ApplicationStatus.UNKNOWN_QUESTION_PENDING: _WAITING,
        ApplicationStatus.CV_GENERATED: _WAITING,
        ApplicationStatus.REHEARSED: _WAITING,
        ApplicationStatus.SUBMISSION_STARTED: _CHECKED,
        ApplicationStatus.FAILED: (*_CHECKED, MarkingAction.DISCARDED),
        ApplicationStatus.SKIPPED: (MarkingAction.APPLIED,),
        ApplicationStatus.APPLIED: (),
    }
    _RESULTS: ClassVar[Mapping[MarkingAction, ApplicationStatus]] = {
        MarkingAction.APPLIED: ApplicationStatus.APPLIED,
        MarkingAction.CONFIRMED_SENT: ApplicationStatus.APPLIED,
        MarkingAction.CONFIRMED_NOT_SENT: ApplicationStatus.MANUAL_APPLICATION_PENDING,
        MarkingAction.DISCARDED: ApplicationStatus.SKIPPED,
    }
    _NOTES: ClassVar[Mapping[MarkingAction, str]] = {
        MarkingAction.APPLIED: "você já se candidatou",
        MarkingAction.CONFIRMED_SENT: "você conferiu, e a candidatura foi enviada",
        MarkingAction.CONFIRMED_NOT_SENT: "você conferiu, e a candidatura não foi enviada",
        MarkingAction.DISCARDED: "vaga descartada por você",
    }

    def __init__(
        self,
        markings: JobMarkingRepository,
        applications: ApplicationRepository,
        refresh_report: Callable[[], None],
        is_busy: Callable[[], bool],
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._markings = markings
        self._applications = applications
        self._refresh_report = refresh_report
        self._is_busy = is_busy
        self._now = now
        self._report_lock = threading.Lock()

    @classmethod
    def actions_for(cls, job: JobApplication) -> tuple[MarkingAction, ...]:
        return cls._ACTIONS[job.status]

    def find(self, job_id: str) -> JobApplication:
        job = next((job for job in self._applications.list_all() if str(job.id) == job_id), None)
        if job is None:
            raise JobNotFoundError
        return job

    def before(self, job: JobApplication) -> JobApplication | None:
        """Como a vaga fica se a última marcação for desfeita."""
        return self._markings.before(job)

    def suggested_day(self, job: JobApplication, action: MarkingAction) -> date:
        """O dia da tentativa do robô, quando a pessoa confirma que foi ela que deu certo; senão, hoje."""
        return job.updated_at.date() if action is MarkingAction.CONFIRMED_SENT else self.today()

    def today(self) -> date:
        return self._now().date()

    def mark(self, job_id: str, version: str, action: MarkingAction, sent_on: date | None = None) -> bool:
        """Grava a marcação; sent_on None = a pessoa não lembra o dia. Falso quando só a planilha não atualizou."""
        job = self._current(job_id, version)
        if action not in self.actions_for(job):
            raise JobChangedError
        moment = self._now().replace(microsecond=0)
        status = self._RESULTS[action]
        applied_at = job.applied_at
        if status is ApplicationStatus.APPLIED and applied_at is None:
            applied_at = self._sent_moment(sent_on, moment)
        if not self._markings.mark(job, action, status, self._notes(job, action, moment), applied_at, moment):
            raise JobChangedError
        return self._update_report()

    def undo(self, job_id: str, version: str) -> bool:
        """Devolve a vaga ao que era antes da última marcação. Falso quando só a planilha não atualizou."""
        if not self._markings.undo(self._current(job_id, version)):
            raise JobChangedError
        return self._update_report()

    def _current(self, job_id: str, version: str) -> JobApplication:
        job = self.find(job_id)
        if job.version != version:
            raise JobChangedError
        if self._is_busy():
            raise CommandRunningError
        return job

    @staticmethod
    def _sent_moment(sent_on: date | None, moment: datetime) -> datetime | None:
        if sent_on is None:
            return None
        if sent_on > moment.date():
            raise SentDateError
        return moment if sent_on == moment.date() else datetime.combine(sent_on, time())

    @classmethod
    def _notes(cls, job: JobApplication, action: MarkingAction, moment: datetime) -> str:
        """A marcação vem antes da observação original: o robô troca o fim do texto a cada nova tentativa."""
        marking = f"Marcada em {moment:%d/%m/%Y %H:%M}: {cls._NOTES[action]}."
        return f"{marking} Antes: {job.notes}" if job.notes else marking

    def _update_report(self) -> bool:
        """A marcação já está no banco: a planilha que não pôde ser refeita se atualiza no próximo comando."""
        try:
            with self._report_lock:
                self._refresh_report()
        except (SpreadsheetLockedError, OSError) as error:
            logger.warning("%s", error)
            return False
        return True

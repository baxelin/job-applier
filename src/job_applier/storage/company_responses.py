import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.company_response_repository import CompanyResponseRepository, ResponseHistory
from job_applier.storage.report_refresher import ReportRefresher
from job_applier.storage.saved_job_errors import JobChangedError, JobNotFoundError


class InvalidResponseError(Exception):
    """O retorno não pode ser gravado como foi preenchido; a mensagem é para a pessoa."""


@dataclass(frozen=True)
class ResponseDraft:
    """O que a pessoa preencheu."""

    stage: ResponseStage
    responded_on: date
    notes: str = ""


class CompanyResponses:
    """Registra, corrige e apaga os retornos das empresas, só em candidaturas enviadas.

    Nunca muda a vaga, então não espera um comando terminar: o robô não mexe em candidatura enviada. As mudanças
    devolvem falso quando só a planilha não foi atualizada.
    """

    MAX_NOTES = 5000
    _CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

    def __init__(
        self,
        responses: CompanyResponseRepository,
        applications: ApplicationRepository,
        report: ReportRefresher,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._responses = responses
        self._applications = applications
        self._report = report
        self._now = now

    def today(self) -> date:
        return self._now().date()

    def open(self, job_id: str) -> ResponseHistory:
        job = self._applications.find(job_id)
        if job is None:
            raise JobNotFoundError
        return self._responses.history_of(job)

    def add(self, job_id: str, version: str, draft: ResponseDraft) -> bool:
        seen = self._current(job_id, version)
        moment = self._now()
        response = CompanyResponse(
            application_id=seen.job.id, created_at=moment, updated_at=moment, **self._checked(seen, draft)
        )
        return self._finish(self._responses.add(seen, response))

    def correct(self, job_id: str, response_id: str, version: str, draft: ResponseDraft) -> bool:
        seen = self._current(job_id, version)
        response = self._chosen(seen, response_id)
        corrected = response.model_copy(update={**self._checked(seen, draft), "updated_at": self._now()})
        return self._finish(self._responses.replace(seen, corrected))

    def remove(self, job_id: str, response_id: str, version: str) -> bool:
        seen = self._current(job_id, version)
        return self._finish(self._responses.delete(seen, self._chosen(seen, response_id)))

    def _current(self, job_id: str, version: str) -> ResponseHistory:
        seen = self.open(job_id)
        if seen.version != version or not seen.is_open:
            raise JobChangedError
        return seen

    @staticmethod
    def _chosen(seen: ResponseHistory, response_id: str) -> CompanyResponse:
        response = seen.find(response_id)
        if response is None:
            raise JobChangedError
        return response

    def _checked(self, seen: ResponseHistory, draft: ResponseDraft) -> dict[str, object]:
        sent_on = seen.job.applied_at.date() if seen.job.applied_at else None
        if draft.responded_on > self.today():
            raise InvalidResponseError(
                "Esse dia ainda não chegou. Use o dia em que a empresa respondeu e escreva a data da entrevista nas "
                "anotações."
            )
        if sent_on and draft.responded_on < sent_on:
            raise InvalidResponseError(
                f"A candidatura foi enviada em {sent_on:%d/%m/%Y}: escolha esse dia ou um depois dele."
            )
        notes = self._CONTROL_CHARACTERS.sub("", draft.notes.replace("\r\n", "\n").replace("\r", "\n")).strip()
        if len(notes) > self.MAX_NOTES:
            raise InvalidResponseError(f"As anotações podem ter até {self.MAX_NOTES} letras. Encurte o texto.")
        return {"stage": draft.stage, "responded_on": draft.responded_on, "notes": notes or None}

    def _finish(self, saved: bool) -> bool:
        if not saved:
            raise JobChangedError
        return self._report.refresh()

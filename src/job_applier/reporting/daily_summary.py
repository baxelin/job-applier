from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.models.job_application import ApplicationStatus, JobApplication, UnknownQuestion
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.company_response_repository import CompanyResponseRepository
from job_applier.storage.unknown_question_repository import UnknownQuestionRepository


@dataclass(frozen=True)
class DailySummary:
    """O que aconteceu num dia e o que está esperando pelo usuário (este último, de todos os dias)."""

    day: date
    sent: tuple[JobApplication, ...]
    seen: int
    skipped: int
    ready_to_send: int
    manual_pending: int
    inhire_pending: int
    to_check: tuple[JobApplication, ...]
    question_pending: int
    inhire_question_pending: int
    unconfirmed: tuple[JobApplication, ...]
    failed: tuple[JobApplication, ...]
    open_questions: tuple[UnknownQuestion, ...]
    without_response: int
    responses: Mapping[ResponseStage, int]
    responses_of_the_day: tuple[tuple[JobApplication, CompanyResponse], ...]

    @property
    def with_resume(self) -> int:
        return self.seen - self.skipped

    @property
    def has_responses(self) -> bool:
        return any(self.responses.values())


class DailySummaryBuilder:
    """Monta o resumo do dia a partir do banco: enviadas, vagas novas, pendências, perguntas que travam vagas e
    quantas vagas estão em cada retorno (vale o mais recente de cada uma)."""

    def __init__(
        self,
        applications: ApplicationRepository,
        questions: UnknownQuestionRepository,
        responses: CompanyResponseRepository,
    ) -> None:
        self._applications = applications
        self._questions = questions
        self._responses = responses

    def build(self, day: date) -> DailySummary:
        records = self._applications.list_all()
        inhire = self._applications.list_ready_for_inhire()
        inhire_new = self._count(inhire, ApplicationStatus.MANUAL_APPLICATION_PENDING)
        inhire_with_question = self._count(inhire, ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        to_check = tuple(item for item in records if item.needs_apply_check)
        seen_today = [item for item in records if item.created_at.date() == day]
        return DailySummary(
            day=day,
            sent=tuple(item for item in records if item.applied_at and item.applied_at.date() == day),
            seen=len(seen_today),
            skipped=sum(item.status is ApplicationStatus.SKIPPED and not item.is_discarded for item in seen_today),
            ready_to_send=len(self._applications.list_ready_for_submission()),
            manual_pending=self._count(records, ApplicationStatus.MANUAL_APPLICATION_PENDING) - len(to_check) - inhire_new,
            inhire_pending=inhire_new,
            to_check=to_check,
            question_pending=self._count(records, ApplicationStatus.UNKNOWN_QUESTION_PENDING) - inhire_with_question,
            inhire_question_pending=inhire_with_question,
            unconfirmed=self._with_status(records, ApplicationStatus.SUBMISSION_STARTED),
            failed=self._with_status(records, ApplicationStatus.FAILED),
            open_questions=tuple(question for question in self._questions.list_all() if question.blocks_a_job),
            without_response=sum(item.awaits_response for item in records),
            responses={
                stage: sum(item.response is not None and item.response.stage is stage for item in records)
                for stage in ResponseStage
            },
            responses_of_the_day=self._responses_of(day, records),
        )

    def _responses_of(
        self, day: date, records: list[JobApplication]
    ) -> tuple[tuple[JobApplication, CompanyResponse], ...]:
        jobs = {item.id: item for item in records}
        return tuple(
            (jobs[response.application_id], response)
            for response in self._responses.list_all()
            if response.responded_on == day
        )

    @staticmethod
    def _with_status(records: list[JobApplication], status: ApplicationStatus) -> tuple[JobApplication, ...]:
        return tuple(item for item in records if item.status is status)

    @staticmethod
    def _count(records: list[JobApplication], status: ApplicationStatus) -> int:
        return sum(item.status is status for item in records)

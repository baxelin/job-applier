from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import ClassVar, Self

from job_applier.models.company_response import ResponseStage
from job_applier.models.job_application import ApplicationStatus, JobApplication


class ResponseMeasure(StrEnum):
    """O que se conta nos envios. Vale o histórico inteiro da vaga: uma entrevista seguida de recusa é um convite.

    Um envio recente fica fora das outras medidas mesmo que já tenha resposta: contar só os recentes que já
    responderam aumentaria a taxa. "Em análise" não é resposta, porque costuma ser um aviso automático.
    """

    RECENT = "recentes"
    EVALUATED = "avaliadas"
    ANSWERED = "responderam"
    INVITED = "chamaram"

    @property
    def label(self) -> str:
        return {
            self.RECENT: f"Enviadas há menos de {ResponseRate.DAYS_TO_ANSWER} dias",
            self.EVALUATED: f"Enviadas há {ResponseRate.DAYS_TO_ANSWER} dias ou mais",
            self.ANSWERED: "Com entrevista, proposta ou recusa",
            self.INVITED: "Com entrevista ou proposta",
        }[self]

    def matches(self, job: JobApplication, today: date) -> bool:
        if job.status is not ApplicationStatus.APPLIED:
            return False
        if self.is_recent(job, today):
            return self is self.RECENT
        match self:
            case self.EVALUATED:
                return True
            case self.ANSWERED:
                return not ResponseRate.ANSWERS.isdisjoint(job.response_stages)
            case self.INVITED:
                return not ResponseRate.INVITATIONS.isdisjoint(job.response_stages)
        return False

    @staticmethod
    def is_recent(job: JobApplication, today: date) -> bool:
        """Sem o dia do envio, vale a última mudança da vaga: o envio aconteceu nesse dia ou antes."""
        return (today - (job.applied_at or job.updated_at).date()).days < ResponseRate.DAYS_TO_ANSWER


@dataclass(frozen=True)
class ResponseRate:
    """As respostas que um grupo de envios teve. A porcentagem só existe com envios suficientes para comparar."""

    DAYS_TO_ANSWER: ClassVar = 14
    MINIMUM_SENDS: ClassVar = 10
    INVITATIONS: ClassVar = frozenset({ResponseStage.INTERVIEW, ResponseStage.OFFER})
    ANSWERS: ClassVar = INVITATIONS | {ResponseStage.REJECTED}

    name: str | None
    sent: int
    recent: int
    evaluated: int
    answered: int
    invited: int

    @classmethod
    def of(cls, name: str | None, sent: Sequence[JobApplication], today: date) -> Self:
        def count(measure: ResponseMeasure) -> int:
            return sum(measure.matches(job, today) for job in sent)

        return cls(
            name=name,
            sent=len(sent),
            recent=count(ResponseMeasure.RECENT),
            evaluated=count(ResponseMeasure.EVALUATED),
            answered=count(ResponseMeasure.ANSWERED),
            invited=count(ResponseMeasure.INVITED),
        )

    @property
    def is_reliable(self) -> bool:
        return self.evaluated >= self.MINIMUM_SENDS

    @property
    def answered_percentage(self) -> int | None:
        return self._percentage(self.answered)

    @property
    def invited_percentage(self) -> int | None:
        return self._percentage(self.invited)

    def _percentage(self, count: int) -> int | None:
        return round(100 * count / self.evaluated) if self.is_reliable else None

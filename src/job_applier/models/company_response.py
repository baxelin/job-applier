from datetime import date, datetime
from enum import StrEnum

from job_applier.models.base import NonEmptyText, StrictModel


class ResponseStage(StrEnum):
    """O que a empresa respondeu, na ordem em que costuma acontecer."""

    UNDER_REVIEW = "em_analise"
    INTERVIEW = "entrevista"
    OFFER = "proposta"
    REJECTED = "recusa"


class CompanyResponse(StrictModel):
    """Um retorno da empresa, registrado pela pessoa. Uma vaga pode ter vários (duas entrevistas e uma recusa)."""

    id: int | None = None
    application_id: int
    stage: ResponseStage
    responded_on: date
    notes: NonEmptyText | None = None
    created_at: datetime
    updated_at: datetime

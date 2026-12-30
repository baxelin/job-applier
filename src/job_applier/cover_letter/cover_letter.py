from datetime import datetime
from typing import Protocol

from job_applier.models.base import Locale, NonEmptyText, StrictModel
from job_applier.models.job_description import JobDescription


class LetterRequest(StrictModel):
    """O que a pessoa informa para gerar a carta. Sem idioma, vale o da vaga."""

    job: JobDescription
    recipient: NonEmptyText | None = None
    reason: NonEmptyText | None = None
    locale: Locale | None = None


class LetterPdf(StrictModel):
    """O último PDF gerado e o texto que está nele."""

    file_name: NonEmptyText
    text: str


class LetterVersion(Protocol):
    """A carta como a pessoa a abriu: serve para notar que ela mudou depois disso."""

    @property
    def id(self) -> str: ...

    @property
    def version(self) -> str: ...


class CoverLetter(StrictModel):
    """Uma carta guardada: os dados da vaga, o texto que o robô gerou e o texto atual, com as edições da pessoa."""

    id: NonEmptyText
    request: LetterRequest
    locale: Locale
    unwanted_area: str | None = None
    generated_text: NonEmptyText
    text: NonEmptyText
    updated_at: datetime
    pdf: LetterPdf | None = None

    @property
    def job(self) -> JobDescription:
        return self.request.job

    @property
    def version(self) -> str:
        return self.updated_at.isoformat()

    @property
    def is_edited(self) -> bool:
        return self.text != self.generated_text

    @property
    def has_current_pdf(self) -> bool:
        return self.pdf is not None and self.pdf.text == self.text

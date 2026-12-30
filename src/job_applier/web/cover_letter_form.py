from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from job_applier.cover_letter.cover_letter import CoverLetter, LetterRequest
from job_applier.models.base import Locale
from job_applier.models.job_application import JobApplication
from job_applier.models.job_description import JobDescription


@dataclass(frozen=True)
class CoverLetterForm:
    """Os campos da tela Nova carta, como foram digitados."""

    company: str = ""
    title: str = ""
    text: str = ""
    recipient: str = ""
    reason: str = ""
    locale: str = ""

    @classmethod
    def from_request(cls, form: Mapping[str, str]) -> Self:
        def line(name: str) -> str:
            return " ".join(form.get(name, "").split())

        def block(name: str) -> str:
            return form.get(name, "").replace("\r\n", "\n").strip()

        return cls(line("company"), line("title"), block("text"), line("recipient"), block("reason"), line("locale"))

    @classmethod
    def from_job(cls, job: JobApplication) -> Self:
        return cls(company=job.company, title=job.title, text=job.description or "")

    @classmethod
    def from_letter(cls, letter: CoverLetter) -> Self:
        request = letter.request
        return cls(
            company=request.job.company,
            title=request.job.title,
            text=request.job.text,
            recipient=request.recipient or "",
            reason=request.reason or "",
            locale=request.locale.value if request.locale else "",
        )

    def problems(self) -> list[str]:
        required = {
            "Escreva o nome da empresa.": self.company,
            "Escreva o cargo.": self.title,
            "Cole a descrição da vaga.": self.text,
        }
        return [problem for problem, value in required.items() if not value]

    def to_request(self) -> LetterRequest:
        return LetterRequest(
            job=JobDescription(company=self.company, title=self.title, text=self.text),
            recipient=self.recipient or None,
            reason=self.reason or None,
            locale=Locale(self.locale) if self.locale in set(Locale) else None,
        )

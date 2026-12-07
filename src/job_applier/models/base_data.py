from collections.abc import Iterator
from typing import Self

from pydantic import BaseModel, model_validator

from job_applier.models.answer_book import AnswerBook
from job_applier.models.automation_settings import AutomationSettings
from job_applier.models.base import Locale, LocalizedText, StrictModel
from job_applier.models.glossary import Glossary
from job_applier.models.resume import Resume


class MissingEnglishFinder:
    """Acha, num modelo, os textos bilíngues sem a versão em inglês, pelo caminho no JSON."""

    def find(self, value: object, path: str) -> Iterator[str]:
        if isinstance(value, LocalizedText):
            if value.en is None:
                yield path
        elif isinstance(value, BaseModel):
            for name in type(value).model_fields:
                yield from self.find(getattr(value, name), f"{path}.{name}")
        elif isinstance(value, list | tuple):
            for index, item in enumerate(value):
                yield from self.find(item, f"{path}[{index}]")


class BaseData(StrictModel):
    """Conjunto dos dados base, validados também entre si."""

    resume: Resume
    glossary: Glossary
    answer_book: AnswerBook
    settings: AutomationSettings

    @model_validator(mode="after")
    def _skills_exist_in_glossary(self) -> Self:
        unknown_terms = sorted(self.resume.skill_terms() - self.glossary.term_ids())
        if unknown_terms:
            raise ValueError(f"Skills sem termo correspondente no glossário: {', '.join(unknown_terms)}")
        return self

    @model_validator(mode="after")
    def _english_texts_when_english_jobs_are_accepted(self) -> Self:
        if Locale.EN not in self.settings.filters.job_languages:
            return self
        finder = MissingEnglishFinder()
        missing = [*finder.find(self.resume, "cv_base"), *finder.find(self.answer_book, "respostas")]
        if missing:
            shown = ", ".join(missing[:5]) + (f" e mais {len(missing) - 5}" if len(missing) > 5 else "")
            raise ValueError(
                f"Textos sem inglês ({shown}). Escreva o inglês ou tire \"en\" de filters.job_languages no config.json."
            )
        return self

    def describe(self) -> str:
        return (
            f"Dados base válidos: {len(self.resume.experiences)} experiências, "
            f"{len(self.resume.skills)} skills, {len(self.resume.summaries)} resumos, "
            f"{len(self.glossary.terms)} termos, {len(self.answer_book.answers)} respostas "
            f"({len(self.answer_book.unanswered())} sem resposta definida)."
        )

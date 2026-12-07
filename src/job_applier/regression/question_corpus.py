from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from job_applier.linkedin.easy_apply_step_parser import EasyApplyStepParser
from job_applier.models.form_field import FieldKind, FieldOption, FormField
from job_applier.models.glossary import Glossary
from job_applier.regression.read_only_database import ReadOnlyDatabase


@dataclass(frozen=True)
class QuestionCase:
    """Um campo de formulário a responder, com a origem dele (tela real, pergunta registrada ou sintética)."""

    origin: str
    field: FormField

    @property
    def id(self) -> str:
        options = ", ".join(option.label for option in self.field.options)
        return f"{self.origin} | {self.field.kind} | {self.field.question} | {options}"


class QuestionCorpus:
    """Perguntas para comparar as respostas do robô antes e depois de uma mudança.

    Três fontes: os campos das telas reais do formulário salvas em HTML; as perguntas desconhecidas
    registradas nos bancos (como texto e como sim/não); e, para cada termo do glossário, as perguntas
    de "quantos anos com X" e "tem experiência com X", em português e em inglês.
    """

    _YES_NO = {"pt": ("Sim", "Não"), "en": ("Yes", "No")}
    _YEARS_QUESTIONS = (
        "Quantos anos de experiência você tem com {name}?",
        "How many years of experience do you have with {name}?",
    )
    _EXPERIENCE_QUESTIONS = (
        ("pt", "Você tem experiência com {name}?"),
        ("en", "Do you have experience with {name}?"),
    )

    def __init__(self, modal_pages: Iterable[Path], databases: Iterable[Path], glossary: Glossary) -> None:
        self._modal_pages = sorted(modal_pages)
        self._databases = sorted(databases)
        self._glossary = glossary
        self._parser = EasyApplyStepParser()

    def cases(self) -> list[QuestionCase]:
        cases = [*self._from_pages(), *self._from_unknown_questions(), *self._from_glossary()]
        by_id = {case.id: case for case in cases}
        return [by_id[case_id] for case_id in sorted(by_id)]

    def _from_pages(self) -> Iterable[QuestionCase]:
        for page in self._modal_pages:
            for field in self._parser.parse(page.read_text(encoding="utf-8")).fields:
                yield QuestionCase("tela", field)

    def _from_unknown_questions(self) -> Iterable[QuestionCase]:
        for question in sorted({text for database in self._databases for text in self._unknown_questions(database)}):
            yield QuestionCase("desconhecida", FormField(kind=FieldKind.TEXT, question=question))
            for locale in self._YES_NO:
                yield QuestionCase("desconhecida", self._yes_no_field(question, locale))

    def _from_glossary(self) -> Iterable[QuestionCase]:
        for term in self._glossary.terms:
            for template in self._YEARS_QUESTIONS:
                question = template.format(name=term.name)
                yield QuestionCase("glossario", FormField(kind=FieldKind.NUMBER, question=question))
            for locale, template in self._EXPERIENCE_QUESTIONS:
                yield QuestionCase("glossario", self._yes_no_field(template.format(name=term.name), locale))

    def _yes_no_field(self, question: str, locale: str) -> FormField:
        options = tuple(FieldOption(label=label, control=label) for label in self._YES_NO[locale])
        return FormField(kind=FieldKind.RADIO, question=question, options=options)

    @staticmethod
    def _unknown_questions(database: Path) -> list[str]:
        return [row[0] for row in ReadOnlyDatabase(database).rows("SELECT question FROM unknown_questions")]

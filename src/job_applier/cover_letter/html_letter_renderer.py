from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from job_applier.models.base import Locale
from job_applier.models.resume import Contact
from job_applier.resume.html_resume_renderer import HtmlResumeRenderer
from job_applier.resume.resume_labels import ResumeLabels


@dataclass(frozen=True)
class LetterBlock:
    """Linhas seguidas que formam um parágrafo ou uma lista."""

    is_list: bool
    lines: tuple[str, ...]


class HtmlLetterRenderer:
    """Gera o HTML da carta, com o cabeçalho e a aparência do currículo.

    O texto é sempre tratado como texto: uma linha em branco separa parágrafos, e uma linha começada por
    "•" ou "-" vira item de lista.
    """

    TEMPLATES_DIR = Path(__file__).parent / "templates"
    _LIST_MARKERS = ("• ", "- ")

    def __init__(self) -> None:
        self._environment = Environment(
            loader=FileSystemLoader(self.TEMPLATES_DIR),
            autoescape=select_autoescape(["html"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def render(self, text: str, contact: Contact, locale: Locale) -> str:
        return self._environment.get_template("cover_letter.html").render(
            blocks=self._blocks(text),
            contact=contact,
            labels=ResumeLabels(locale),
            locale=locale.value,
            display_url=HtmlResumeRenderer.display_url,
        )

    @classmethod
    def _blocks(cls, text: str) -> list[LetterBlock]:
        blocks = []
        for paragraph in text.split("\n\n"):
            lines = [line.strip() for line in paragraph.split("\n") if line.strip()]
            for is_list, group in groupby(lines, key=lambda line: line.startswith(cls._LIST_MARKERS)):
                blocks.append(LetterBlock(is_list, tuple(line[2:].strip() if is_list else line for line in group)))
        return blocks

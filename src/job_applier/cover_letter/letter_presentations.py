import json
from collections.abc import Collection
from pathlib import Path

from job_applier.config.json_model_loader import DataFileNotFoundError, JsonModelLoader
from job_applier.models.base import Locale, NonEmptyText, Slug, StrictModel
from job_applier.storage.text_file import TextFile


class PresentationText(StrictModel):
    """Texto de apresentação de uma área. Cada idioma é opcional, e um nunca é usado no lugar do outro."""

    pt: NonEmptyText | None = None
    en: NonEmptyText | None = None

    @property
    def is_empty(self) -> bool:
        return self.pt is None and self.en is None

    def in_locale(self, locale: Locale) -> str | None:
        return self.en if locale == Locale.EN else self.pt


class LetterPresentations(StrictModel):
    """Os textos que a pessoa escreveu para as cartas, por área; entram no lugar do resumo do currículo."""

    presentations: dict[Slug, PresentationText] = {}

    def text_for(self, areas: Collection[str], locale: Locale) -> str | None:
        """O texto da primeira das áreas que tem um neste idioma."""
        texts = (self.presentations[area].in_locale(locale) for area in areas if area in self.presentations)
        return next((text for text in texts if text), None)

    def updated_with(self, other: "LetterPresentations") -> "LetterPresentations":
        """Junta os textos novos aos de áreas que a outra não cita; texto vazio apaga o da área."""
        merged = {**self.presentations, **other.presentations}
        return LetterPresentations(presentations={area: text for area, text in merged.items() if not text.is_empty})


class PresentationFile:
    """personal/cartas.json: opcional, separado do currículo."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> LetterPresentations:
        try:
            return JsonModelLoader().load(self._path, LetterPresentations)
        except DataFileNotFoundError:
            return LetterPresentations()

    def save(self, presentations: LetterPresentations) -> None:
        data = presentations.model_dump(mode="json", exclude_none=True)
        TextFile(self._path).replace(json.dumps(data, ensure_ascii=False, indent=2) + "\n")

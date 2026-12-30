from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.cover_letter.cover_letter import LetterRequest
from job_applier.cover_letter.cover_letter_store import CoverLetterStore
from job_applier.cover_letter.cover_letters import CoverLetters
from job_applier.cover_letter.letter_presentations import PresentationFile
from job_applier.models.base import Locale
from job_applier.models.base_data import BaseData
from job_applier.models.job_description import JobDescription
from job_applier.resume.pdf_exporter import PdfExporter

PORTUGUESE_JOB = "Vaga para desenvolver APIs em Python e telas em React, com publicação em Docker. Requisitos: SQL e Git."
ENGLISH_JOB = "We are looking for a developer to build APIs with Python and Docker. You will work with our team."


def letter_request(**changes) -> LetterRequest:
    job = {"company": "Nuvem Fictícia", "title": "Desenvolvedor(a) Python Júnior", "text": PORTUGUESE_JOB}
    job.update({key: changes.pop(key) for key in tuple(changes) if key in job})
    return LetterRequest(job=JobDescription(**job), **changes)


class FixedLoader:
    def __init__(self, base_data: BaseData | None) -> None:
        self.base_data = base_data

    def load(self) -> BaseData:
        if self.base_data is None:
            raise DataFileNotFoundError(Path("personal/cv_base.json"))
        return self.base_data


class FakeExporter(PdfExporter):
    """Guarda o HTML recebido e devolve um PDF de mentira com ele dentro."""

    def __init__(self) -> None:
        self.error: Exception | None = None

    def export(self, html: str) -> bytes:
        if self.error:
            raise self.error
        return b"%PDF " + html.encode("utf-8")


class SteppingClock:
    """Cada consulta anda um segundo, para as versões de uma carta terem horários diferentes."""

    def __init__(self) -> None:
        self._moment = datetime(2026, 12, 30, 9)

    def __call__(self) -> datetime:
        self._moment += timedelta(seconds=1)
        return self._moment


def only_portuguese(base_data: BaseData) -> BaseData:
    filters = base_data.settings.filters.model_copy(update={"job_languages": [Locale.PT]})
    settings = base_data.settings.model_copy(update={"filters": filters})
    return base_data.model_copy(update={"settings": settings})


@pytest.fixture
def exporter() -> FakeExporter:
    return FakeExporter()


@pytest.fixture
def make_letters(tmp_path, example_base_data, exporter) -> Callable[..., CoverLetters]:
    def make(base_data: BaseData = example_base_data) -> CoverLetters:
        return CoverLetters(
            FixedLoader(base_data),
            PresentationFile(tmp_path / "personal" / "cartas.json"),
            CoverLetterStore(tmp_path / "data" / "cartas"),
            exporter_factory=lambda: exporter,
            now=SteppingClock(),
        )

    return make


@pytest.fixture
def letters(make_letters) -> CoverLetters:
    return make_letters()

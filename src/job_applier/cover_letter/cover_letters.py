from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from threading import RLock

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.cover_letter.cover_letter import CoverLetter, LetterPdf, LetterRequest, LetterVersion
from job_applier.cover_letter.cover_letter_file_namer import CoverLetterFileNamer
from job_applier.cover_letter.cover_letter_store import CoverLetterStore
from job_applier.cover_letter.cover_letter_writer import CoverLetterWriter
from job_applier.cover_letter.html_letter_renderer import HtmlLetterRenderer
from job_applier.cover_letter.letter_presentations import LetterPresentations, PresentationFile
from job_applier.models.base import Locale
from job_applier.models.glossary import CareerArea
from job_applier.resume.pdf_exporter import PdfExporter


class LetterTextError(Exception):
    """O texto não pode ser salvo; a mensagem é pensada para a pessoa."""


class LetterChangedError(Exception):
    """A carta mudou depois que a pessoa a abriu (em outra aba, por exemplo)."""


class LetterAlreadyExistsError(Exception):
    """Já há uma carta para a vaga, e ninguém confirmou a troca."""

    def __init__(self, letter: CoverLetter) -> None:
        super().__init__(letter.id)
        self.letter = letter


class EditedLetterError(Exception):
    """Gerar de novo trocaria um texto editado pela pessoa, e ela ainda não confirmou."""


@dataclass(frozen=True)
class LetterDownload:
    name: str
    content: bytes


class CoverLetters:
    """As cartas de apresentação que a pessoa pede: gerar, editar, gerar de novo e transformar em PDF.

    Uma edição nunca se perde sem aviso: trocar um texto editado exige confirmação e deixa uma cópia, e uma aba
    antiga não grava por cima de uma versão mais nova.
    """

    def __init__(
        self,
        base_data_loader: BaseDataLoader,
        presentation_file: PresentationFile,
        store: CoverLetterStore,
        exporter_factory: Callable[[], PdfExporter] = PdfExporter.best_available,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._base_data_loader = base_data_loader
        self._presentation_file = presentation_file
        self._store = store
        self._exporter_factory = exporter_factory
        self._now = now
        self._renderer = HtmlLetterRenderer()
        self._namer = CoverLetterFileNamer()
        self._lock = RLock()

    def all(self) -> list[CoverLetter]:
        return self._store.all()

    def unreadable_files(self) -> list[str]:
        return self._store.unreadable_files()

    def get(self, letter_id: str) -> CoverLetter:
        return self._store.get(letter_id)

    def create(self, request: LetterRequest, replace: bool = False) -> CoverLetter:
        with self._lock:
            existing = self._store.find(self._store.id_for(request.job))
            if existing and not replace:
                raise LetterAlreadyExistsError(existing)
            return self._write(request, existing)

    def save(self, opened: LetterVersion, text: str) -> CoverLetter:
        text = text.replace("\r\n", "\n").strip()
        if not text:
            raise LetterTextError("A carta está vazia. Escreva o texto antes de salvar.")
        with self._lock:
            letter = self._current(opened)
            if text == letter.text:
                return letter
            return self._update(letter, text=text, updated_at=self._now())

    def regenerate(self, opened: LetterVersion, confirmed: bool = False) -> CoverLetter:
        with self._lock:
            letter = self._current(opened)
            if letter.is_edited and not confirmed:
                raise EditedLetterError
            return self._write(letter.request, letter)

    def export_pdf(self, opened: LetterVersion) -> CoverLetter:
        with self._lock:
            letter = self._current(opened)
            contact = self._base_data_loader.load().resume.contact
            content = self._exporter_factory().export(self._renderer.render(letter.text, contact, letter.locale))
            return self._update(letter, pdf=self._store.save_pdf(letter, content, self._now()))

    def pdf(self, letter: CoverLetter) -> LetterDownload:
        contact = self._base_data_loader.load().resume.contact
        return LetterDownload(self._namer.upload_name(contact, letter.locale), self._store.read_pdf(letter))

    def accepts_english(self) -> bool:
        """Só quem aceita vagas em inglês tem o currículo nos dois idiomas."""
        return Locale.EN in self._base_data_loader.load().settings.filters.job_languages

    def areas(self) -> list[CareerArea]:
        return self._base_data_loader.load().glossary.wanted_areas()

    def presentations(self) -> LetterPresentations:
        return self._presentation_file.load()

    def save_presentations(self, presentations: LetterPresentations) -> None:
        with self._lock:
            self._presentation_file.save(self._presentation_file.load().updated_with(presentations))

    def _current(self, opened: LetterVersion) -> CoverLetter:
        letter = self._store.get(opened.id)
        if letter.version != opened.version:
            raise LetterChangedError
        return letter

    def _write(self, request: LetterRequest, replaced: CoverLetter | None) -> CoverLetter:
        moment = self._now()
        written = CoverLetterWriter(
            self._base_data_loader.load(), self._presentation_file.load(), moment.date()
        ).write(request)
        if replaced and replaced.is_edited:
            self._store.keep_edited_text(replaced, moment)
        letter = CoverLetter(
            id=self._store.id_for(request.job),
            request=request,
            locale=written.locale,
            unwanted_area=written.unwanted_area,
            generated_text=written.text,
            text=written.text,
            updated_at=moment,
            pdf=replaced.pdf if replaced else None,
        )
        self._store.save(letter)
        return letter

    def _update(self, letter: CoverLetter, **changes: str | datetime | LetterPdf) -> CoverLetter:
        updated = letter.model_copy(update=changes)
        self._store.save(updated)
        return updated

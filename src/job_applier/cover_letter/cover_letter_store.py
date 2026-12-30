import hashlib
import logging
import re
from datetime import datetime
from pathlib import Path

from job_applier.config.json_model_loader import DataFileNotFoundError, InvalidDataFileError, JsonModelLoader
from job_applier.cover_letter.cover_letter import CoverLetter, LetterPdf
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.job_description import JobDescription
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_file_namer import ResumeFileNamer
from job_applier.storage.text_file import TextFile

logger = logging.getLogger(__name__)


class CoverLetterStore:
    """As cartas em data/cartas: um .json por vaga (mesma empresa e mesmo cargo), os PDFs e as cópias em .txt dos
    textos editados que foram substituídos."""

    _VALID_ID = re.compile(r"[A-Za-z0-9_-]+")

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._archive = ResumeArchive(folder)

    @staticmethod
    def id_for(job: JobDescription) -> str:
        """Nome legível do arquivo; o código no fim separa vagas cujos nomes encurtados ficariam iguais."""
        key = " ".join(TextNormalizer.normalize(f"{job.company}|{job.title}").split())
        code = hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]
        return f"{ResumeFileNamer.slug(key)}_{code}"

    def find(self, letter_id: str) -> CoverLetter | None:
        try:
            return self.get(letter_id)
        except DataFileNotFoundError:
            return None

    def get(self, letter_id: str) -> CoverLetter:
        path = self._folder / f"{letter_id}.json"
        if not self._VALID_ID.fullmatch(letter_id):
            raise DataFileNotFoundError(path)
        return JsonModelLoader().load(path, CoverLetter)

    def all(self) -> list[CoverLetter]:
        """Da mexida mais recentemente para a mais antiga, sem as que não abrem."""
        letters = [letter for path in self._files() if (letter := self._readable(path))]
        return sorted(letters, key=lambda letter: letter.updated_at, reverse=True)

    def unreadable_files(self) -> list[str]:
        return [path.name for path in self._files() if self._readable(path) is None]

    def save(self, letter: CoverLetter) -> None:
        TextFile(self._folder / f"{letter.id}.json").replace(letter.model_dump_json(indent=2) + "\n")

    def keep_edited_text(self, letter: CoverLetter, moment: datetime) -> None:
        name = f"{letter.id}_editada_{moment:%Y-%m-%d_%H-%M-%S-%f}.txt"
        TextFile(self._folder / name).replace(letter.text)

    def save_pdf(self, letter: CoverLetter, content: bytes, moment: datetime) -> LetterPdf:
        """Um arquivo para cada texto: o PDF do mesmo texto é trocado; o de um texto diferente fica guardado."""
        if letter.pdf and letter.has_current_pdf and self._overwrite(letter.pdf, content):
            return letter.pdf
        path = self._archive.save(content, letter.job, moment.date())
        return LetterPdf(file_name=path.name, text=letter.text)

    def read_pdf(self, letter: CoverLetter) -> bytes:
        if letter.pdf is None:
            raise DataFileNotFoundError(self._folder / f"{letter.id}.pdf")
        path = self._folder / Path(letter.pdf.file_name).name
        try:
            return path.read_bytes()
        except OSError as error:
            raise DataFileNotFoundError(path) from error

    def _overwrite(self, pdf: LetterPdf, content: bytes) -> bool:
        """Falso quando o arquivo está aberto em outro programa: o Windows não deixa trocá-lo."""
        try:
            (self._folder / Path(pdf.file_name).name).write_bytes(content)
        except OSError:
            return False
        return True

    def _files(self) -> list[Path]:
        return sorted(self._folder.glob("*.json"))

    @staticmethod
    def _readable(path: Path) -> CoverLetter | None:
        try:
            return JsonModelLoader().load(path, CoverLetter)
        except (InvalidDataFileError, OSError, UnicodeDecodeError) as error:
            logger.warning("Carta que não abre: %s", error)
            return None

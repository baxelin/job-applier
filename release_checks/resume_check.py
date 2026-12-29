import unicodedata
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from release_checks.example_person import ExamplePerson
from release_checks.program_under_test import ProgramUnderTest
from release_checks.release_check_error import ReleaseCheckError


class ResumeCheck:
    """Gera um CV em PDF com os dados de exemplo e uma vaga fictícia, abre o arquivo e procura o texto esperado."""

    JOB_FILE = Path("release_checks") / "samples" / "vaga.txt"
    EXPECTED_TEXTS = (
        "MARIA EXEMPLO",
        "maria.exemplo@example.com",
        "RESUMO",
        "Desenvolvedora júnior com foco em Python",
        "EDUCAÇÃO",
        "EXPERIÊNCIAS",
        "Empresa Exemplo",
        "Desenvolvimento de scripts em Python para automatizar relatórios.",
        "INFORMAÇÕES ADICIONAIS",
    )
    # Edge, Chrome e Chromium assinam assim; o WeasyPrint só existe onde há Pango, e quem baixa o .exe não tem.
    _BROWSER_PRODUCER = "Skia/PDF"

    def __init__(self, program: ProgramUnderTest, project_root: Path) -> None:
        self._program = program
        self._person = ExamplePerson(project_root)
        self._job_file = project_root / self.JOB_FILE

    def run(self, workspace: Path) -> str:
        folder = self._person.create(workspace / "currículo")
        self._program.run(folder, "cv", str(self._job_file))
        path = self._only_pdf(folder / "data" / "cvs")
        text, producer, creator = self._read(path)
        if missing := self.missing_texts(text):
            raise ReleaseCheckError(f"O PDF do CV abriu, mas não tem o texto esperado: {'; '.join(missing)}")
        if not producer.startswith(self._BROWSER_PRODUCER):
            raise ReleaseCheckError(
                f"O PDF do CV foi gerado por '{producer}', e não por um navegador, como no computador de quem usa o "
                "programa."
            )
        return f"o CV em PDF abre e tem o texto esperado (gerado por {producer}, {creator})."

    @classmethod
    def missing_texts(cls, text: str) -> list[str]:
        found = cls._comparable(text)
        return [expected for expected in cls.EXPECTED_TEXTS if cls._comparable(expected) not in found]

    @staticmethod
    def _comparable(text: str) -> str:
        """Sem espaços e com as ligaduras desfeitas: o PDF guarda a posição das letras, não as palavras."""
        return "".join(unicodedata.normalize("NFKC", text).split())

    @staticmethod
    def _only_pdf(folder: Path) -> Path:
        pdfs = list(folder.glob("*.pdf"))
        if len(pdfs) != 1:
            raise ReleaseCheckError(f"O programa deveria criar exatamente um PDF em data/cvs, mas criou {len(pdfs)}.")
        return pdfs[0]

    @staticmethod
    def _read(path: Path) -> tuple[str, str, str]:
        try:
            reader = PdfReader(path, strict=True)
            text = "\n".join(page.extract_text() for page in reader.pages)
            metadata = reader.metadata or {}
            return text, str(metadata.get("/Producer", "?")), str(metadata.get("/Creator", "?"))
        except (PyPdfError, OSError, ValueError, KeyError) as error:
            raise ReleaseCheckError(f"O PDF do CV não abre: {error!r}") from error

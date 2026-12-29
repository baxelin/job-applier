from dataclasses import dataclass
from pathlib import Path

from job_applier.models.base import Locale
from job_applier.models.job_application import JobApplication
from job_applier.models.job_description import JobDescription
from job_applier.models.resume import Contact
from job_applier.resume.resume_file_namer import ResumeFileNamer
from job_applier.resume.resume_generator import ResumeGenerator


class MissingResumeError(Exception):
    """O PDF do CV da vaga não está no histórico ou não pode ser lido; a mensagem é pensada para a pessoa."""


@dataclass(frozen=True)
class ResumeUploadFile:
    """O PDF como a empresa o recebe: conteúdo do histórico com o nome neutro, que não cita a vaga."""

    name: str
    content: bytes


class ResumeUploadFileLoader:
    """Carrega do histórico (data/cvs) o CV gerado para a vaga, pronto para o upload.

    O PDF que sumiu pode ser gerado de novo a partir da descrição guardada no banco, com o currículo de hoje.
    """

    def __init__(
        self,
        project_root: Path,
        contact: Contact,
        generator: ResumeGenerator,
        namer: ResumeFileNamer | None = None,
    ) -> None:
        self._project_root = project_root
        self._contact = contact
        self._generator = generator
        self._namer = namer or ResumeFileNamer()

    def load(self, application: JobApplication) -> ResumeUploadFile:
        if application.resume_path is None:
            raise MissingResumeError("A vaga não tem CV gerado.")
        try:
            content = (self._project_root / application.resume_path).read_bytes()
        except OSError as error:
            raise MissingResumeError(f"O PDF do CV sumiu ou não abre: {application.resume_path}.") from error
        return ResumeUploadFile(
            name=self._namer.upload_name(self._contact, Locale(application.locale)), content=content
        )

    def regenerate(self, application: JobApplication) -> Path:
        """Gera outro PDF para a vaga e devolve o caminho; lança PdfExportError se a máquina não conseguir."""
        if not application.description:
            raise MissingResumeError(
                f"O PDF do CV sumiu ({application.resume_path}) e a vaga não tem a descrição guardada para gerar outro."
            )
        job = JobDescription(
            company=application.company,
            title=application.title,
            text=application.description,
            location=application.location,
            url=application.url,
        )
        return self._generator.generate(job).path

from pathlib import Path, PureWindowsPath

from job_applier.models.job_application import JobApplication
from job_applier.resume.resume_upload_file import MissingResumeError


class SavedResumes:
    """Os PDFs do histórico (data/cvs), só para leitura.

    O caminho vem do banco e o conteúdo vai para o navegador, então nada fora da pasta é entregue: nem por "..",
    nem por atalho, nem por caminho absoluto (que no Windows poderia apontar para outro computador).
    """

    _PDF_SIGNATURE = b"%PDF-"

    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root
        self._folder = project_root / "data" / "cvs"

    def has(self, job: JobApplication) -> bool:
        return self._locate(job) is not None

    def read(self, job: JobApplication) -> bytes:
        path = self._locate(job)
        try:
            content = path.read_bytes() if path else b""
        except OSError as error:
            raise MissingResumeError("O PDF do CV não abre.") from error
        if not content.startswith(self._PDF_SIGNATURE):
            raise MissingResumeError("O PDF do CV não está em data/cvs.")
        return content

    def _locate(self, job: JobApplication) -> Path | None:
        if not job.resume_path or PureWindowsPath(job.resume_path).anchor:
            return None
        try:
            path = (self._project_root / job.resume_path.replace("\\", "/")).resolve()
            is_saved_pdf = (
                path.is_relative_to(self._folder.resolve()) and path.suffix.lower() == ".pdf" and path.is_file()
            )
        except (OSError, ValueError):
            return None
        return path if is_saved_pdf else None

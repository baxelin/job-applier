from job_applier.models.base import Locale
from job_applier.resume.resume_file_namer import ResumeFileNamer


class CoverLetterFileNamer(ResumeFileNamer):
    """Nome da carta enviada à empresa, no mesmo padrão neutro do currículo."""

    _UPLOAD_PREFIX = {Locale.PT: "Carta_Apresentacao", Locale.EN: "Cover_Letter"}

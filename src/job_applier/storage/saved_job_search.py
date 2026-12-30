from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.job_application import JobApplication
from job_applier.storage.application_repository import ApplicationRepository


class SavedJobSearch:
    """Acha uma vaga já registrada pelas palavras da empresa e do cargo, ignorando acentos e maiúsculas."""

    _MAX_RESULTS = 10

    def __init__(self, applications: ApplicationRepository) -> None:
        self._applications = applications

    def find(self, text: str) -> list[JobApplication]:
        """As mais recentes que têm todas as palavras."""
        words = TextNormalizer.normalize(text).split()
        if not words:
            return []
        found = [job for job in self._applications.list_all() if self._has_all(words, job)]
        return found[: self._MAX_RESULTS]

    def by_id(self, job_id: str) -> JobApplication | None:
        return next((job for job in self._applications.list_all() if str(job.id) == job_id), None)

    @staticmethod
    def _has_all(words: list[str], job: JobApplication) -> bool:
        searched = TextNormalizer.normalize(f"{job.company} {job.title}")
        return all(word in searched for word in words)

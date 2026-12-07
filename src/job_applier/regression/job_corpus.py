from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from job_applier.models.job_description import JobDescription
from job_applier.regression.read_only_database import ReadOnlyDatabase


class JobCorpus:
    """Vagas reais gravadas nos bancos (o atual e os backups), para comparar CVs antes e depois de uma mudança.

    Vagas repetidas entre bancos contam uma vez (pela chave da vaga); as sem descrição ficam de fora.
    """

    _QUERY = "SELECT company, title, description, location, url FROM job_applications"

    def __init__(self, databases: Iterable[Path]) -> None:
        self._databases = sorted(databases)

    def jobs(self) -> list[JobDescription]:
        by_key: dict[str, JobDescription] = {}
        for database in self._databases:
            for row in ReadOnlyDatabase(database).rows(self._QUERY):
                job = self._job(*row)
                if job is not None:
                    by_key.setdefault(job.key(), job)
        return [by_key[key] for key in sorted(by_key)]

    @staticmethod
    def _job(
        company: str, title: str, description: str | None, location: str | None, url: str | None
    ) -> JobDescription | None:
        try:
            return JobDescription(
                company=company, title=title, text=description, location=location or None, url=url or None
            )
        except ValidationError:
            return None

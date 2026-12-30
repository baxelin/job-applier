from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from job_applier.storage.database import Database


@dataclass(frozen=True)
class JobFound:
    """Uma busca encontrou a vaga."""

    linkedin_id: str
    search: str
    found_at: datetime


@dataclass(frozen=True)
class JobSkipped:
    """A vaga foi pulada ainda na lista de resultados, sem abrir: não existe em job_applications."""

    linkedin_id: str
    reason: str
    skipped_at: datetime


class JobDiscoveryRepository(ABC):
    """Como as buscas chegaram às vagas. Serve só para as estatísticas: nenhuma fila lê estes dados.

    As buscas de cada vaga também saem em ApplicationRepository.list_all (JobApplication.searches).
    """

    @abstractmethod
    def record(self, items: Iterable[JobFound | JobSkipped]) -> None:
        """Repetir não muda nada: vale a primeira vez de cada busca em cada vaga e de cada vaga pulada."""

    @abstractmethod
    def list_skipped(self) -> list[JobSkipped]: ...


class SqliteJobDiscoveryRepository(JobDiscoveryRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def record(self, items: Iterable[JobFound | JobSkipped]) -> None:
        with self._database.connect() as connection:
            for item in items:
                match item:
                    case JobFound(linkedin_id, search, moment):
                        statement = "INSERT OR IGNORE INTO job_searches (linkedin_id, search, found_at) VALUES (?, ?, ?)"
                        values = (linkedin_id, search, moment.isoformat())
                    case JobSkipped(linkedin_id, reason, moment):
                        statement = "INSERT OR IGNORE INTO skipped_cards (linkedin_id, reason, skipped_at) VALUES (?, ?, ?)"
                        values = (linkedin_id, reason, moment.isoformat())
                connection.execute(statement, values)

    def list_skipped(self) -> list[JobSkipped]:
        with self._database.connect() as connection:
            rows = connection.execute("SELECT * FROM skipped_cards ORDER BY skipped_at, linkedin_id").fetchall()
        return [
            JobSkipped(row["linkedin_id"], row["reason"], datetime.fromisoformat(row["skipped_at"])) for row in rows
        ]

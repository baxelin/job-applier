from abc import ABC, abstractmethod
from datetime import date

from job_applier.storage.database import Database


class UnreadableJobRepository(ABC):
    """Vagas cuja página não pôde ser lida, com a quantidade de dias diferentes em que isso aconteceu."""

    @abstractmethod
    def failed_days(self, linkedin_id: str) -> int:
        """Em quantos dias diferentes a leitura da vaga falhou (0 se nunca falhou)."""

    @abstractmethod
    def record_failure(self, linkedin_id: str, day: date) -> None:
        """Registra a falha; repetir no mesmo dia não aumenta a contagem."""


class SqliteUnreadableJobRepository(UnreadableJobRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def failed_days(self, linkedin_id: str) -> int:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT failed_days FROM unreadable_jobs WHERE linkedin_id = ?", (linkedin_id,)
            ).fetchone()
        return row["failed_days"] if row else 0

    def record_failure(self, linkedin_id: str, day: date) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO unreadable_jobs (linkedin_id, failed_days, last_failed_on) VALUES (?, 1, ?)
                ON CONFLICT (linkedin_id) DO UPDATE SET
                    failed_days = failed_days + (last_failed_on <> excluded.last_failed_on),
                    last_failed_on = excluded.last_failed_on
                """,
                (linkedin_id, day.isoformat()),
            )

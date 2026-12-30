import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from job_applier.models.company_response import CompanyResponse
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.storage.database import Database


@dataclass(frozen=True)
class ResponseHistory:
    """Uma vaga e os retornos dela, do mais antigo para o atual."""

    job: JobApplication
    responses: tuple[CompanyResponse, ...]

    @property
    def version(self) -> str:
        """Identifica o que a pessoa viu, para nunca gravar por cima de uma mudança feita em outra aba."""
        last_id = max((item.id for item in self.responses), default=0)
        last_change = max((item.updated_at.isoformat() for item in self.responses), default="")
        return f"{self.job.version}|{len(self.responses)}|{last_id}|{last_change}"

    @property
    def is_open(self) -> bool:
        """Só uma candidatura enviada recebe retorno."""
        return self.job.status is ApplicationStatus.APPLIED

    def find(self, response_id: str) -> CompanyResponse | None:
        return next((item for item in self.responses if str(item.id) == response_id), None)


class CompanyResponseRepository(ABC):
    """Os retornos das empresas.

    Cada mudança só acontece se a vaga e o histórico ainda forem os que foram lidos: a conferência e a gravação são
    uma operação só. Falso = nada foi gravado.
    """

    @abstractmethod
    def list_all(self) -> list[CompanyResponse]:
        """De todas as vagas, por data; no mesmo dia, na ordem em que foram registrados."""

    @abstractmethod
    def history_of(self, job: JobApplication) -> ResponseHistory: ...

    @abstractmethod
    def add(self, seen: ResponseHistory, response: CompanyResponse) -> bool: ...

    @abstractmethod
    def replace(self, seen: ResponseHistory, response: CompanyResponse) -> bool:
        """Troca o retorno que tem o mesmo id."""

    @abstractmethod
    def delete(self, seen: ResponseHistory, response: CompanyResponse) -> bool: ...


class SqliteCompanyResponseRepository(CompanyResponseRepository):
    _COLUMNS = tuple(name for name in CompanyResponse.model_fields if name != "id")

    def __init__(self, database: Database) -> None:
        self._database = database

    def list_all(self) -> list[CompanyResponse]:
        with self._database.connect() as connection:
            rows = connection.execute("SELECT * FROM company_responses ORDER BY responded_on, id").fetchall()
        return [CompanyResponse.model_validate(dict(row)) for row in rows]

    def history_of(self, job: JobApplication) -> ResponseHistory:
        with self._database.connect() as connection:
            return ResponseHistory(job, self._responses(connection, job))

    def add(self, seen: ResponseHistory, response: CompanyResponse) -> bool:
        columns, values = ", ".join(self._COLUMNS), ", ".join(f":{column}" for column in self._COLUMNS)
        return self._write(
            seen, f"INSERT INTO company_responses ({columns}) VALUES ({values})", response
        )

    def replace(self, seen: ResponseHistory, response: CompanyResponse) -> bool:
        updates = ", ".join(f"{column} = :{column}" for column in self._COLUMNS)
        return self._write(seen, f"UPDATE company_responses SET {updates} WHERE id = :id", response)

    def delete(self, seen: ResponseHistory, response: CompanyResponse) -> bool:
        return self._write(seen, "DELETE FROM company_responses WHERE id = :id", response)

    def _write(self, seen: ResponseHistory, statement: str, response: CompanyResponse) -> bool:
        with self._reserved() as connection:
            if not self._is_unchanged(connection, seen):
                return False
            connection.execute(statement, response.model_dump(mode="json"))
        return True

    @contextmanager
    def _reserved(self) -> Iterator[sqlite3.Connection]:
        """Reserva a escrita antes de conferir: nada muda entre a leitura e a gravação."""
        with self._database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    def _is_unchanged(self, connection: sqlite3.Connection, seen: ResponseHistory) -> bool:
        job = connection.execute(
            "SELECT 1 FROM job_applications WHERE id = ? AND status = ? AND updated_at = ?",
            (seen.job.id, ApplicationStatus.APPLIED.value, seen.job.updated_at.isoformat()),
        ).fetchone()
        return job is not None and self._responses(connection, seen.job) == seen.responses

    @staticmethod
    def _responses(connection: sqlite3.Connection, job: JobApplication) -> tuple[CompanyResponse, ...]:
        rows = connection.execute(
            "SELECT * FROM company_responses WHERE application_id = ? ORDER BY responded_on, id", (job.id,)
        )
        return tuple(CompanyResponse.model_validate(dict(row)) for row in rows)

from abc import ABC, abstractmethod
from datetime import datetime

from job_applier.models.job_application import ApplicationStatus, JobApplication, MarkingAction
from job_applier.storage.database import Database


class JobMarkingRepository(ABC):
    """As marcações feitas pela pessoa, com o que a vaga era antes de cada uma, para poder desfazer.

    As duas mudanças só acontecem se a vaga ainda estiver na versão recebida: a conferência e a gravação são uma
    operação só, porque o robô ou outra aba podem mudá-la nesse meio-tempo.
    """

    @abstractmethod
    def mark(
        self,
        job: JobApplication,
        action: MarkingAction,
        status: ApplicationStatus,
        notes: str,
        applied_at: datetime | None,
        marked_at: datetime,
    ) -> bool:
        """Muda a vaga e guarda o estado anterior; falso, sem gravar nada, quando ela já não é a mesma."""

    @abstractmethod
    def before(self, job: JobApplication) -> JobApplication | None:
        """A vaga como era antes da última marcação; None quando não há marcação para desfazer."""

    @abstractmethod
    def undo(self, job: JobApplication) -> bool:
        """Desfaz a última marcação; falso, sem gravar nada, quando a vaga já não é a mesma ou tem retorno da empresa."""


class SqliteJobMarkingRepository(JobMarkingRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def mark(
        self,
        job: JobApplication,
        action: MarkingAction,
        status: ApplicationStatus,
        notes: str,
        applied_at: datetime | None,
        marked_at: datetime,
    ) -> bool:
        with self._database.connect() as connection:
            saved = connection.execute(
                """
                INSERT INTO job_markings (
                    application_id, action, status, marked_at,
                    previous_status, previous_notes, previous_updated_at, previous_applied_at
                )
                SELECT id, :action, :status, :marked_at, status, notes, updated_at, applied_at
                FROM job_applications WHERE id = :id AND status = :seen_status AND updated_at = :seen_at
                """,
                {
                    "id": job.id,
                    "seen_status": job.status.value,
                    "seen_at": job.updated_at.isoformat(),
                    "action": action.value,
                    "status": status.value,
                    "marked_at": marked_at.isoformat(),
                },
            )
            if not saved.rowcount:
                return False
            connection.execute(
                "UPDATE job_applications SET status = ?, notes = ?, updated_at = ?, applied_at = ? WHERE id = ?",
                (status.value, notes, marked_at.isoformat(), applied_at.isoformat() if applied_at else None, job.id),
            )
        return True

    def before(self, job: JobApplication) -> JobApplication | None:
        with self._database.connect() as connection:
            row = connection.execute(
                """
                SELECT previous_status AS status, previous_notes AS notes, previous_updated_at AS updated_at,
                       previous_applied_at AS applied_at
                FROM job_markings
                WHERE id = (SELECT MAX(id) FROM job_markings WHERE application_id = :id)
                  AND status = :status AND marked_at = :marked_at
                """,
                {"id": job.id, "status": job.status.value, "marked_at": job.updated_at.isoformat()},
            ).fetchone()
        if row is None:
            return None
        return JobApplication.model_validate({**job.model_dump(), **dict(row), "marking": None})

    def undo(self, job: JobApplication) -> bool:
        with self._database.connect() as connection:
            restored = connection.execute(
                """
                UPDATE job_applications SET
                    status = marking.previous_status, notes = marking.previous_notes,
                    updated_at = marking.previous_updated_at, applied_at = marking.previous_applied_at
                FROM job_markings AS marking
                WHERE job_applications.id = :id
                  AND marking.id = (SELECT MAX(id) FROM job_markings WHERE application_id = :id)
                  AND job_applications.status = :status AND job_applications.updated_at = :marked_at
                  AND marking.status = :status AND marking.marked_at = :marked_at
                  AND NOT EXISTS (SELECT 1 FROM company_responses WHERE application_id = :id)
                """,
                {"id": job.id, "status": job.status.value, "marked_at": job.updated_at.isoformat()},
            )
            if not restored.rowcount:
                return False
            connection.execute(
                "DELETE FROM job_markings WHERE id = (SELECT MAX(id) FROM job_markings WHERE application_id = ?)",
                (job.id,),
            )
        return True

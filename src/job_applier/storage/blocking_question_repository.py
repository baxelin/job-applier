import json
import sqlite3
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime

from job_applier.answering.question_key import QuestionKey
from job_applier.models.blocking_question import BlockingQuestion
from job_applier.models.form_field import FormField
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.storage.database import Database
from job_applier.storage.pending_question_notes import PendingQuestionNotes


class BlockingQuestionRepository(ABC):
    """Quais perguntas travaram cada vaga na última tentativa (UnknownQuestionRepository só guarda a última vaga de
    cada pergunta)."""

    @abstractmethod
    def replace(self, application_id: int, fields: Sequence[FormField], seen_at: datetime) -> None:
        """Troca as perguntas da vaga pelas desta tentativa."""

    @abstractmethod
    def of_pending(self, jobs: Sequence[JobApplication]) -> Mapping[int, tuple[BlockingQuestion, ...]]:
        """As perguntas de cada vaga pendente de pergunta, por id. A vaga que falta é a que não dá para saber."""

    @abstractmethod
    def max_lengths(self) -> Mapping[str, int]:
        """O menor limite de caracteres já visto em cada pergunta (QuestionKey.of), em qualquer vaga."""


class SqliteBlockingQuestionRepository(BlockingQuestionRepository):
    """O registro só vale com o mesmo instante da vaga: a v0.1.0 muda a vaga sem mexer nesta tabela.

    Sem registro que valha, a observação da vaga lista as perguntas, e unknown_questions diz o tipo e as opções.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    def replace(self, application_id: int, fields: Sequence[FormField], seen_at: datetime) -> None:
        with self._database.connect() as connection:
            connection.execute("DELETE FROM blocking_questions WHERE application_id = ?", (application_id,))
            connection.executemany(
                "INSERT INTO blocking_questions VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        application_id,
                        position,
                        " ".join(field.question.split()),
                        field.kind.value,
                        json.dumps([option.label for option in field.options], ensure_ascii=False),
                        field.max_length,
                        seen_at.isoformat(),
                    )
                    for position, field in enumerate(fields)
                ],
            )

    def of_pending(self, jobs: Sequence[JobApplication]) -> Mapping[int, tuple[BlockingQuestion, ...]]:
        pending = [job for job in jobs if job.status is ApplicationStatus.UNKNOWN_QUESTION_PENDING]
        if not pending:
            return {}
        with self._database.connect() as connection:
            rows = connection.execute("SELECT * FROM blocking_questions ORDER BY application_id, position").fetchall()
            known = {row["question_key"]: row for row in connection.execute("SELECT * FROM unknown_questions")}
        recorded: dict[tuple[int, str], list[BlockingQuestion]] = defaultdict(list)
        for row in rows:
            recorded[row["application_id"], row["seen_at"]].append(self._recorded(row))
        found = {
            job.id: tuple(recorded.get((job.id, job.updated_at.isoformat())) or self._from_notes(job, known))
            for job in pending
        }
        return {job_id: questions for job_id, questions in found.items() if questions}

    def max_lengths(self) -> Mapping[str, int]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT question, max_length FROM blocking_questions WHERE max_length IS NOT NULL"
            ).fetchall()
        limits: dict[str, int] = {}
        for row in rows:
            key = QuestionKey.of(row["question"])
            limits[key] = min(row["max_length"], limits.get(key, row["max_length"]))
        return limits

    @staticmethod
    def _recorded(row: sqlite3.Row) -> BlockingQuestion:
        return BlockingQuestion(
            question=row["question"],
            field_kind=row["field_kind"],
            options=json.loads(row["options"]),
            max_length=row["max_length"],
        )

    @staticmethod
    def _from_notes(job: JobApplication, known: Mapping[str, sqlite3.Row]) -> list[BlockingQuestion]:
        """Vazio se algum trecho não for uma pergunta conhecida, como a que tem o próprio separador no texto."""
        rows = [known.get(QuestionKey.recorded(question)) for question in PendingQuestionNotes.read(job.notes)]
        if not all(rows):
            return []
        return [
            BlockingQuestion(
                question=row["question"],
                field_kind=row["field_kind"],
                options=json.loads(row["options"]),
                is_complete=False,
            )
            for row in rows
        ]

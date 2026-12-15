import json
import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime

from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.form_field import FieldKind
from job_applier.models.job_application import UnknownQuestion
from job_applier.storage.database import Database


class UnknownQuestionRepository(ABC):
    """Perguntas de formulário sem resposta conhecida, acumuladas para o usuário responder."""

    @abstractmethod
    def register(
        self,
        question: str,
        application_id: int | None,
        seen_at: datetime,
        field_kind: FieldKind | None = None,
        options: Sequence[str] = (),
    ) -> None:
        """Registra a pergunta; se já existir (ignorando maiúsculas e acentos), soma uma ocorrência.

        Tipo do campo e opções ficam os da última vez em que a pergunta apareceu.
        """

    @abstractmethod
    def list_all(self) -> list[UnknownQuestion]:
        """Todas as perguntas, das mais frequentes para as menos frequentes."""


class SqliteUnknownQuestionRepository(UnknownQuestionRepository):
    def __init__(self, database: Database) -> None:
        self._database = database

    def register(
        self,
        question: str,
        application_id: int | None,
        seen_at: datetime,
        field_kind: FieldKind | None = None,
        options: Sequence[str] = (),
    ) -> None:
        text = " ".join(question.split())
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO unknown_questions (
                    question_key, question, occurrences, last_application_id, first_seen_at, last_seen_at,
                    field_kind, options
                ) VALUES (:key, :question, 1, :application_id, :seen_at, :seen_at, :field_kind, :options)
                ON CONFLICT (question_key) DO UPDATE SET
                    occurrences = occurrences + 1,
                    last_application_id = excluded.last_application_id,
                    last_seen_at = excluded.last_seen_at,
                    field_kind = excluded.field_kind,
                    options = excluded.options
                """,
                {
                    "key": TextNormalizer.normalize(text),
                    "question": text,
                    "application_id": application_id,
                    "seen_at": seen_at.isoformat(),
                    "field_kind": field_kind.value if field_kind else None,
                    "options": json.dumps(list(options), ensure_ascii=False),
                },
            )

    def list_all(self) -> list[UnknownQuestion]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT question.id, question.question, question.occurrences,
                       question.first_seen_at, question.last_seen_at, question.field_kind, question.options,
                       application.company AS last_company, application.title AS last_title,
                       application.status AS last_status, application.updated_at AS last_job_updated_at
                FROM unknown_questions AS question
                LEFT JOIN job_applications AS application ON application.id = question.last_application_id
                ORDER BY question.occurrences DESC, question.last_seen_at DESC
                """
            ).fetchall()
        return [self._from_row(row) for row in rows]

    @staticmethod
    def _from_row(row: sqlite3.Row) -> UnknownQuestion:
        return UnknownQuestion.model_validate({**dict(row), "options": json.loads(row["options"])})

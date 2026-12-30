import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from job_applier.models.form_field import FieldKind, FormField
from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.application_tracker import ApplicationTracker
from job_applier.storage.blocking_question_repository import SqliteBlockingQuestionRepository
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.database import Database
from job_applier.storage.excel_report_writer import ExcelReportWriter
from job_applier.storage.scan_run_repository import SqliteScanRunRepository
from job_applier.storage.unknown_question_repository import SqliteUnknownQuestionRepository


def text_field(question: str) -> FormField:
    return FormField(kind=FieldKind.TEXT, question=question)


def database_for(project_root: Path) -> Database:
    return Database(project_root / "data" / "job_applier.db")


def tracker_for(project_root: Path, now: Callable[[], datetime] = datetime.now) -> ApplicationTracker:
    """Tracker real (SQLite + Excel) dentro de uma pasta temporária de testes."""
    database = database_for(project_root)
    return ApplicationTracker(
        SqliteApplicationRepository(database),
        SqliteUnknownQuestionRepository(database),
        SqliteBlockingQuestionRepository(database),
        SqliteScanRunRepository(database),
        SqliteCompanyResponseRepository(database),
        ExcelReportWriter(project_root / "data" / "candidaturas.xlsx", project_root),
        project_root=project_root,
        now=now,
    )


def job_row(company: str, title: str, description: str | None, url: str | None = None) -> tuple:
    return (company, title, description, "São Paulo, SP", url)


class LegacyDatabaseFile:
    """Banco no formato mínimo lido pela regressão, sem as migrações do Database (como um backup antigo)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                "CREATE TABLE job_applications (company TEXT, title TEXT, description TEXT, location TEXT, url TEXT)"
            )
            connection.execute("CREATE TABLE unknown_questions (question TEXT)")

    def add_jobs(self, *rows: tuple) -> "LegacyDatabaseFile":
        with self._connect() as connection:
            connection.executemany("INSERT INTO job_applications VALUES (?, ?, ?, ?, ?)", rows)
        return self

    def add_questions(self, *questions: str) -> "LegacyDatabaseFile":
        with self._connect() as connection:
            connection.executemany("INSERT INTO unknown_questions VALUES (?)", [(question,) for question in questions])
        return self

    def user_version(self) -> int:
        with self._connect() as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0]

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)


def tech_career() -> dict:
    """Categorias e áreas de tecnologia (as do config/termos.json, com menos palavras de título), sempre uma cópia nova."""
    return {
        "categories": [
            {"id": "language"},
            {"id": "frontend"},
            {"id": "backend"},
            {"id": "data"},
            {"id": "cloud"},
            {"id": "devops"},
            {"id": "testing"},
            {"id": "tool", "in_summary": False},
            {"id": "operating_system"},
            {"id": "practice", "in_summary": False},
            {"id": "support", "in_summary": False},
        ],
        "areas": [
            {"id": "dev", "categories": ["language", "frontend", "backend", "data", "testing"], "title_words": ["desenvolvedor"]},
            {"id": "devops", "categories": ["devops", "cloud"], "title_words": ["devops"]},
            {"id": "suporte", "categories": ["support"], "title_words": ["suporte"], "unwanted": True},
        ],
    }

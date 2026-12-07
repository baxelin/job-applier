import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.application_tracker import ApplicationTracker
from job_applier.storage.database import Database
from job_applier.storage.excel_report_writer import ExcelReportWriter
from job_applier.storage.scan_run_repository import SqliteScanRunRepository
from job_applier.storage.unknown_question_repository import SqliteUnknownQuestionRepository


def database_for(project_root: Path) -> Database:
    return Database(project_root / "data" / "job_applier.db")


def tracker_for(project_root: Path, now: Callable[[], datetime] = datetime.now) -> ApplicationTracker:
    """Tracker real (SQLite + Excel) dentro de uma pasta temporária de testes."""
    database = database_for(project_root)
    return ApplicationTracker(
        SqliteApplicationRepository(database),
        SqliteUnknownQuestionRepository(database),
        SqliteScanRunRepository(database),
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

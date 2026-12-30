import sqlite3
from contextlib import closing

import pytest

from job_applier.models.job_application import ApplicationStatus
from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.database import Database

VERSION_1_SCHEMA = """
CREATE TABLE job_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_key TEXT NOT NULL UNIQUE, company TEXT NOT NULL,
    title TEXT NOT NULL, location TEXT, url TEXT, locale TEXT NOT NULL, focus TEXT NOT NULL,
    is_support_role INTEGER NOT NULL, fit_percentage INTEGER NOT NULL, matched_terms TEXT NOT NULL,
    missing_terms TEXT NOT NULL, resume_path TEXT NOT NULL, status TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE unknown_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, question_key TEXT NOT NULL UNIQUE, question TEXT NOT NULL,
    occurrences INTEGER NOT NULL, last_application_id INTEGER REFERENCES job_applications(id),
    first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL
);
INSERT INTO job_applications VALUES (
    7, 'chave', 'Empresa', 'Dev', NULL, NULL, 'pt', 'dev', 0, 80, '["Python"]', '[]',
    'data/cvs/cv.pdf', 'cv_gerado', '2026-10-29T10:00:00', '2026-10-29T10:00:00'
);
"""

VERSION_2_SCHEMA = """
CREATE TABLE job_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_key TEXT NOT NULL UNIQUE, company TEXT NOT NULL,
    title TEXT NOT NULL, location TEXT, url TEXT, description TEXT, locale TEXT NOT NULL, focus TEXT NOT NULL,
    is_support_role INTEGER NOT NULL, fit_percentage INTEGER NOT NULL, matched_terms TEXT NOT NULL,
    missing_terms TEXT NOT NULL, resume_path TEXT, apply_type TEXT, applicants INTEGER, posted_on TEXT,
    status TEXT NOT NULL, notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE unknown_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, question_key TEXT NOT NULL UNIQUE, question TEXT NOT NULL,
    occurrences INTEGER NOT NULL, last_application_id INTEGER REFERENCES job_applications(id),
    first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL
);
INSERT INTO job_applications (
    job_key, company, title, locale, focus, is_support_role, fit_percentage, matched_terms, missing_terms,
    apply_type, status, created_at, updated_at
)
VALUES
    ('externa', 'A', 'Dev', 'pt', 'dev', 0, 80, '[]', '[]', 'site_externo', 'cv_gerado', '2026-10-29', '2026-10-29'),
    ('ignorada', 'B', 'Dev', 'pt', 'dev', 0, 80, '[]', '[]', 'site_externo', 'ignorada', '2026-10-29', '2026-10-29'),
    ('simples', 'C', 'Dev', 'pt', 'dev', 0, 80, '[]', '[]', 'candidatura_simplificada', 'cv_gerado',
     '2026-10-29', '2026-10-29');
PRAGMA user_version = 2;
"""

UNCONFIRMED_NOTES = (
    "Cliquei em enviar, mas o LinkedIn não mostrou a confirmação. Conferir a vaga no site antes de tentar de novo. "
    "Página salva em data/debug/envio-1.html."
)
FAILED_CLICK_NOTES = "Não consegui clicar em 'Enviar candidatura': Locator.click: Timeout 15000ms exceeded."


class TestDatabase:
    def test_new_database_is_created_at_the_latest_version(self, tmp_path):
        database = Database(tmp_path / "novo.db")

        with database.connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

        assert version == 14
        assert {"job_applications", "unknown_questions", "scan_runs", "unreadable_jobs", "job_markings", "company_responses",
                "job_searches", "skipped_cards", "blocking_questions"} <= tables

    def test_migrates_a_version_1_database_keeping_its_data(self, tmp_path):
        path = tmp_path / "antigo.db"
        with sqlite3.connect(path) as connection:
            connection.executescript(VERSION_1_SCHEMA)

        [migrated] = SqliteApplicationRepository(Database(path)).list_all()

        assert (migrated.id, migrated.job_key, migrated.resume_path) == (7, "chave", "data/cvs/cv.pdf")
        assert migrated.notes is None and migrated.applicants is None

    def test_migration_keeps_the_support_flag_as_unwanted_role(self, tmp_path):
        path = tmp_path / "antigo.db"
        with sqlite3.connect(path) as connection:
            connection.executescript(VERSION_1_SCHEMA)
            connection.execute("UPDATE job_applications SET is_support_role = 1 WHERE id = 7")

        [migrated] = SqliteApplicationRepository(Database(path)).list_all()

        assert migrated.is_unwanted_role

    def test_migration_allows_jobs_without_resume(self, tmp_path):
        path = tmp_path / "antigo.db"
        with sqlite3.connect(path) as connection:
            connection.executescript(VERSION_1_SCHEMA)
        database = Database(path)

        with database.connect() as connection:
            connection.execute("UPDATE job_applications SET resume_path = NULL WHERE id = 7")
            resume_path = connection.execute("SELECT resume_path FROM job_applications").fetchone()[0]

        assert resume_path is None

    def test_migration_marks_only_external_jobs_with_resume_as_pending(self, tmp_path):
        path = tmp_path / "antigo.db"
        with sqlite3.connect(path) as connection:
            connection.executescript(VERSION_2_SCHEMA)

        migrated = {item.job_key: item for item in SqliteApplicationRepository(Database(path)).list_all()}

        assert migrated["externa"].status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert migrated["ignorada"].status is ApplicationStatus.SKIPPED
        assert migrated["simples"].status is ApplicationStatus.CV_GENERATED
        assert migrated["externa"].external_apply_url is None

    @pytest.mark.parametrize(
        ("status", "notes", "expected"),
        [
            ("erro", UNCONFIRMED_NOTES, ApplicationStatus.SUBMISSION_STARTED),
            ("erro", FAILED_CLICK_NOTES, ApplicationStatus.SUBMISSION_STARTED),
            ("erro", "Não consegui clicar em 'Avançar': Timeout 15000ms", ApplicationStatus.FAILED),
            ("erro", None, ApplicationStatus.FAILED),
            ("candidatura_enviada", "Enviada", ApplicationStatus.APPLIED),
            ("ensaio_ok", "Ensaio em pasta", ApplicationStatus.REHEARSED),
        ],
    )
    def test_version_7_errors_that_may_have_been_sent_leave_the_retry_queue(self, tmp_path, status, notes, expected):
        path = tmp_path / "versao-7.db"
        self._create_version_7(path)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("UPDATE job_applications SET status = ?, notes = ?", (status, notes))
            before = connection.execute("SELECT * FROM job_applications").fetchall()
        database = Database(path)

        [migrated] = SqliteApplicationRepository(database).list_all()

        assert (migrated.status, migrated.notes) == (expected, notes)
        with database.connect() as connection:
            after = [tuple(row) for row in connection.execute("SELECT * FROM job_applications")]
        assert [tuple(expected.value if value == status else value for value in row) for row in before] == after

    @staticmethod
    def _create_version_7(path) -> None:
        """Banco no formato da v0.1.0: as migrações até a 7, com uma vaga."""
        with closing(sqlite3.connect(path)) as connection:
            for script in Database._MIGRATIONS[:7]:
                connection.executescript(script)
            connection.executescript(
                "INSERT INTO job_applications (job_key, company, title, locale, focus, is_unwanted_role,"
                " fit_percentage, matched_terms, missing_terms, resume_path, apply_type, status, created_at, updated_at)"
                " VALUES ('chave', 'Empresa', 'Dev', 'pt', 'dev', 0, 80, '[]', '[]', 'data/cvs/cv.pdf',"
                " 'candidatura_simplificada', 'cv_gerado', '2026-12-28T10:00:00', '2026-12-28T10:00:00');"
                "PRAGMA user_version = 7;"
            )

    def test_version_8_keeps_every_table_when_it_gains_the_unreadable_jobs(self, tmp_path):
        path = tmp_path / "versao-8.db"
        self._create_version_7(path)
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript(
                f"{Database._MIGRATIONS[7]}"
                "INSERT INTO search_progress VALUES ('dev|SP||', '2026-12-28T10:00:00');"
                "INSERT INTO scan_runs (started_at, status, jobs_seen, jobs_recorded)"
                " VALUES ('2026-12-28T10:00:00', 'concluida', 1, 1);"
                "PRAGMA user_version = 8;"
            )
            before = self._contents(connection)

        with Database(path).connect() as connection:
            after = self._contents(connection)

        assert after.pop("unreadable_jobs") == [] and after.pop("job_markings") == []
        assert after.pop("company_responses") == []
        assert after.pop("job_searches") == [] and after.pop("skipped_cards") == []
        assert after.pop("blocking_questions") == []
        assert after == before

    @pytest.mark.parametrize("version", [7, 9])
    @pytest.mark.parametrize(
        ("apply_type", "status", "expected"),
        [
            ("desconhecido", "cv_gerado", "pendente_aplicar_manualmente"),
            ("desconhecido", "ignorada", "ignorada"),
            ("candidatura_simplificada", "cv_gerado", "cv_gerado"),
            ("candidatura_simplificada", "envio_iniciado", "envio_iniciado"),
            (None, "cv_gerado", "cv_gerado"),
        ],
    )
    def test_forgotten_jobs_without_a_known_apply_button_start_to_appear(
        self, tmp_path, version, apply_type, status, expected
    ):
        path = tmp_path / "antigo.db"
        self._create_version_7(path)
        with closing(sqlite3.connect(path)) as connection:
            for script in Database._MIGRATIONS[7:version]:
                connection.executescript(script)
            connection.execute("UPDATE job_applications SET apply_type = ?, status = ?", (apply_type, status))
            connection.commit()
            connection.execute(f"PRAGMA user_version = {version}")
            before = connection.execute("SELECT * FROM job_applications").fetchone()

        with Database(path).connect() as connection:
            after = tuple(connection.execute("SELECT * FROM job_applications").fetchone())

        changed = {new for old, new in zip(before, after, strict=True) if old != new}
        if expected == status:
            assert changed == set()
        else:
            notes = next(value for value in changed if value != expected)
            assert changed == {expected, notes} and "confira no LinkedIn" in notes

    @staticmethod
    def _contents(connection) -> dict[str, list[tuple]]:
        names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {name: [tuple(row) for row in connection.execute(f"SELECT * FROM {name}")] for name in names}

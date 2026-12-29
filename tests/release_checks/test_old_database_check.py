import shutil
import sqlite3
import sys
from contextlib import closing

import pytest

from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.database import Database
from release_checks.old_database_check import OldDatabaseCheck
from release_checks.program_under_test import ProgramUnderTest
from release_checks.release_check_error import ReleaseCheckError
from tests.conftest import PROJECT_ROOT
from tests.factories import database_for
from tests.release_checks.conftest import FakeProgram

LATEST = len(Database._MIGRATIONS)


def update(folder) -> None:
    with database_for(folder).connect():
        pass


def is_old(folder) -> bool:
    return (folder / "data" / "copias-do-banco").exists()


def update_then(action):
    """Atualiza de verdade e, só no banco antigo, estraga alguma coisa."""

    def run(folder):
        update(folder)
        if is_old(folder):
            action(folder)

    return OldDatabaseCheck(FakeProgram(run), PROJECT_ROOT)


def execute(path, script: str) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(script)


def main_database(folder):
    return folder / "data" / "job_applier.db"


def only_copy(folder):
    [copy] = (folder / "data" / "copias-do-banco").iterdir()
    return copy


class TestOldDatabaseCheck:
    def test_the_real_program_passes(self, workspace):
        program = ProgramUnderTest([sys.executable, "-m", "job_applier"])

        result = OldDatabaseCheck(program, PROJECT_ROOT).run(workspace)

        assert f"da versão 7 para a {LATEST}" in result

    def test_fails_when_the_database_is_not_updated(self, workspace):
        def only_creates_new_ones(folder):
            if not main_database(folder).exists():
                update(folder)

        with pytest.raises(ReleaseCheckError, match=f"versão 7.*{LATEST}"):
            OldDatabaseCheck(FakeProgram(only_creates_new_ones), PROJECT_ROOT).run(workspace)

    def test_fails_when_no_database_is_created(self, workspace):
        with pytest.raises(ReleaseCheckError, match="Não consegui ler o banco"):
            OldDatabaseCheck(FakeProgram(lambda folder: None), PROJECT_ROOT).run(workspace)

    def test_fails_without_the_copy(self, workspace):
        check = update_then(lambda folder: shutil.rmtree(folder / "data" / "copias-do-banco"))

        with pytest.raises(ReleaseCheckError, match="exatamente uma cópia.*0"):
            check.run(workspace)

    @pytest.mark.parametrize(
        "script",
        ["UPDATE job_applications SET notes = 'x' WHERE id = 1", "DELETE FROM scan_runs", "PRAGMA user_version = 8"],
    )
    def test_fails_when_the_copy_is_not_the_original(self, workspace, script):
        check = update_then(lambda folder: execute(only_copy(folder), script))

        with pytest.raises(ReleaseCheckError, match="cópia.*diferente"):
            check.run(workspace)

    def test_fails_when_the_copy_is_not_a_database(self, workspace):
        check = update_then(lambda folder: only_copy(folder).write_bytes(b"nada" * 500))

        with pytest.raises(ReleaseCheckError, match="Não consegui ler o banco"):
            check.run(workspace)

    @pytest.mark.parametrize(
        ("script", "table"),
        [
            ("UPDATE job_applications SET status = 'cv_gerado' WHERE id = 2", "job_applications"),
            ("DELETE FROM job_applications WHERE id = 6", "job_applications"),
            ("INSERT INTO search_progress VALUES ('outra', '2026-12-28')", "search_progress"),
            ("ALTER TABLE scan_runs DROP COLUMN reason", "scan_runs"),
            ("DROP TABLE unknown_questions", "unknown_questions"),
        ],
    )
    def test_fails_when_data_changes(self, workspace, script, table):
        check = update_then(lambda folder: execute(main_database(folder), script))

        with pytest.raises(ReleaseCheckError, match=f"mudou os dados.*{table}"):
            check.run(workspace)

    def test_new_tables_and_columns_are_welcome(self, workspace):
        script = "ALTER TABLE scan_runs ADD COLUMN nova TEXT DEFAULT 'x'; CREATE TABLE nova (id INTEGER)"

        update_then(lambda folder: execute(main_database(folder), script)).run(workspace)


class TestSampleDatabase:
    def test_has_the_format_of_version_7(self, tmp_path):
        """O arquivo saiu do código da v0.1.0: as migrações até a 7 continuam produzindo as mesmas colunas."""
        sample, migrated = tmp_path / "exemplo.db", tmp_path / "migrado.db"
        execute(sample, (PROJECT_ROOT / OldDatabaseCheck.SAMPLE).read_text(encoding="utf-8"))
        execute(migrated, "".join(Database._MIGRATIONS[:7]))

        assert self._columns(sample) == self._columns(migrated)

    def test_the_program_reads_every_job(self, tmp_path):
        path = tmp_path / "data" / "job_applier.db"
        path.parent.mkdir()
        execute(path, (PROJECT_ROOT / OldDatabaseCheck.SAMPLE).read_text(encoding="utf-8"))

        assert len(SqliteApplicationRepository(Database(path)).list_all()) == 6

    @staticmethod
    def _columns(path) -> dict[str, list[tuple]]:
        with closing(sqlite3.connect(path)) as connection:
            tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            return {table: connection.execute(f"PRAGMA table_info({table})").fetchall() for table in tables}

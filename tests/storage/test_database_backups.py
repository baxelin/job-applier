import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.database import Database
from job_applier.storage.database_backups import DatabaseBackupError, DatabaseBackups, DatabaseUpdateError

MOMENT = datetime(2026, 12, 29, 18, 30, 5)
LATEST = len(Database._MIGRATIONS)
OPEN_DATABASE = (
    "import sys; from pathlib import Path; from job_applier.storage.database import Database\n"
    "with Database(Path(sys.argv[1])).connect() as connection:\n"
    "    print(connection.execute('PRAGMA user_version').fetchone()[0])"
)


def create_database(path: Path, version: int, status: str = "cv_gerado") -> Path:
    """Banco com uma vaga, no formato da versão pedida (7 é o da v0.1.0)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        for script in Database._MIGRATIONS[:version]:
            connection.executescript(script)
        connection.executescript(
            "INSERT INTO job_applications (job_key, company, title, locale, focus, is_unwanted_role, fit_percentage,"
            " matched_terms, missing_terms, resume_path, apply_type, status, created_at, updated_at)"
            " VALUES ('chave', 'Empresa', 'Dev', 'pt', 'dev', 0, 80, '[]', '[]', 'data/cvs/cv.pdf',"
            f" 'candidatura_simplificada', '{status}', '2026-12-28T10:00:00', '2026-12-28T10:00:00');"
            f"PRAGMA user_version = {version};"
        )
    return path


def contents(path: Path) -> tuple[int, list[str]]:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("PRAGMA user_version").fetchone()[0], list(connection.iterdump())


def open_database(path: Path) -> None:
    with Database(path).connect():
        pass


@pytest.fixture
def path(tmp_path) -> Path:
    return tmp_path / "data" / "job_applier.db"


@pytest.fixture
def folder(path) -> Path:
    return path.parent / "copias-do-banco"


@pytest.fixture
def broken_migration(monkeypatch) -> None:
    """A última migração altera dados e depois falha."""
    script = "UPDATE job_applications SET status = 'estragado'; INSERT INTO tabela_que_nao_existe VALUES (1);"
    monkeypatch.setattr(Database, "_MIGRATIONS", (*Database._MIGRATIONS, script))


class TestCopyBeforeMigration:
    @pytest.mark.parametrize("version", [7, 9])
    def test_an_old_database_is_copied_as_it_was(self, path, folder, version):
        create_database(path, version)
        before = contents(path)

        with Database(path, DatabaseBackups(path, now=lambda: MOMENT)).connect():
            pass

        [copy] = folder.iterdir()
        assert copy.name == f"job_applier_versao-{version}_2026-12-29_18-30-05.db"
        assert contents(copy) == before
        assert contents(path)[0] == LATEST

    def test_a_new_database_is_not_copied(self, path, folder):
        open_database(path)

        assert contents(path)[0] == LATEST
        assert not folder.exists()

    def test_an_up_to_date_database_is_not_copied(self, path, folder):
        create_database(path, LATEST)

        open_database(path)

        assert not folder.exists()

    def test_a_restored_copy_works_and_keeps_the_started_submission_out_of_the_queues(self, path, folder):
        create_database(path, 7, status="envio_iniciado")
        open_database(path)
        [copy] = folder.iterdir()

        path.write_bytes(copy.read_bytes())
        applications = SqliteApplicationRepository(Database(path))

        assert [item.status.value for item in applications.list_all()] == ["envio_iniciado"]
        assert applications.list_ready_for_submission(retry_pending=True) == []
        assert applications.list_ready_for_easy_apply(retry_pending=True) == []

    def test_copy_includes_what_another_connection_just_saved(self, path, folder):
        create_database(path, 7)
        with closing(sqlite3.connect(path)) as other:
            other.execute("UPDATE job_applications SET notes = 'recente'")
            other.commit()
            other.execute("SELECT * FROM job_applications").fetchall()
            open_database(path)

        [copy] = folder.iterdir()
        assert "recente" in "".join(contents(copy)[1])


class TestFailures:
    def test_without_a_copy_the_migration_does_not_run(self, path, folder):
        create_database(path, 7)
        before = path.read_bytes()
        folder.write_text("um arquivo no lugar da pasta impede a cópia", encoding="utf-8")

        with pytest.raises(DatabaseBackupError, match="cópia de segurança"):
            open_database(path)

        assert path.read_bytes() == before
        folder.unlink()
        open_database(path)
        assert contents(path)[0] == LATEST

    def test_a_copy_interrupted_halfway_leaves_nothing_behind(self, path, folder, monkeypatch):
        create_database(path, 7)
        before = path.read_bytes()

        def fail(*_):
            raise sqlite3.OperationalError("database or disk is full")

        monkeypatch.setattr(DatabaseBackups, "_check", fail)
        with pytest.raises(DatabaseBackupError, match="disk is full"):
            open_database(path)

        assert path.read_bytes() == before
        assert list(folder.iterdir()) == []

    def test_a_migration_that_fails_halfway_undoes_every_step(self, path, folder, broken_migration):
        create_database(path, 7)
        before = contents(path)

        with pytest.raises(DatabaseUpdateError, match="copias-do-banco"):
            open_database(path)

        [copy] = folder.iterdir()
        assert contents(path) == before
        assert contents(copy) == before

    def test_repeated_failures_do_not_pile_up_copies(self, path, folder, broken_migration):
        """O painel tenta de novo a cada página aberta: as cópias iguais expulsariam as antigas."""
        create_database(path, 7)

        for _ in range(4):
            with pytest.raises(DatabaseUpdateError):
                open_database(path)

        assert len(list(folder.iterdir())) == 1

    def test_a_locked_database_is_not_touched(self, path, folder, monkeypatch):
        create_database(path, 7)
        monkeypatch.setattr(Database, "_UPDATE_WAIT_SECONDS", 0.1)
        with closing(sqlite3.connect(path)) as other:
            other.execute("BEGIN IMMEDIATE")
            with pytest.raises(DatabaseUpdateError, match="Nada foi mudado"):
                open_database(path)

        assert contents(path)[0] == 7
        assert not folder.exists()


class TestSimultaneousPrograms:
    def test_programs_opened_together_migrate_and_copy_only_once(self, path, folder):
        create_database(path, 7)
        before = contents(path)

        programs = [
            subprocess.Popen([sys.executable, "-c", OPEN_DATABASE, str(path)], stdout=subprocess.PIPE, text=True)
            for _ in range(6)
        ]
        versions = [program.communicate(timeout=60)[0].strip() for program in programs]

        assert versions == [str(LATEST)] * 6
        [copy] = folder.iterdir()
        assert contents(copy) == before


class TestCleaning:
    def test_only_the_newest_copies_are_kept(self, path, folder):
        for day in range(7):
            path.unlink(missing_ok=True)
            create_database(path, 7, status=f"estado_{day}")
            moment = MOMENT + timedelta(days=day)
            with Database(path, DatabaseBackups(path, now=lambda moment=moment: moment)).connect():
                pass

        names = sorted(item.name for item in folder.iterdir())
        assert len(names) == DatabaseBackups.KEPT == 5
        assert names[0] == "job_applier_versao-7_2026-12-31_18-30-05.db"

    def test_files_that_are_not_from_this_feature_are_never_deleted(self, path, folder):
        folder.mkdir(parents=True)
        others = [
            path.parent / "job_applier.backup-2026-11-19-regras.db",
            path.parent / "job_applier_versao-6_2020-01-01_00-00-00.db",
            folder / "job_applier.backup-2026-11-19.db",
            folder / "job_applier_versao-7_2020-01-01_00-00-00 - Copia.db",
        ]
        for other in others:
            other.write_bytes(b"backup")
        for day in range(1, 8):
            (folder / f"job_applier_versao-7_2020-01-0{day}_00-00-00.db").write_bytes(b"antiga")
        create_database(path, 7)

        open_database(path)

        assert all(other.read_bytes() == b"backup" for other in others)
        assert len(list(folder.iterdir())) == DatabaseBackups.KEPT + 2

    def test_a_cleaning_failure_does_not_spoil_the_update(self, path, folder, monkeypatch):
        create_database(path, 7)
        folder.mkdir()
        old = folder / "job_applier_versao-7_2020-01-01_00-00-00.db"
        old.write_bytes(b"antiga")

        def fail(*_, **__):
            raise PermissionError("arquivo bloqueado")

        monkeypatch.setattr(DatabaseBackups, "KEPT", 1)
        monkeypatch.setattr(Path, "unlink", fail)
        open_database(path)

        assert contents(path)[0] == LATEST
        assert old.exists()

    def test_copies_made_in_the_same_second_do_not_replace_each_other(self, path, folder):
        for status in ("cv_gerado", "ignorada"):
            path.unlink(missing_ok=True)
            create_database(path, 7, status=status)
            with Database(path, DatabaseBackups(path, now=lambda: MOMENT)).connect():
                pass

        assert len(list(folder.iterdir())) == 2

import sqlite3
from contextlib import closing
from pathlib import Path

from release_checks.database_contents import DatabaseContents
from release_checks.program_under_test import ProgramUnderTest
from release_checks.release_check_error import ReleaseCheckError


class OldDatabaseCheck:
    """Abre um banco da v0.1.0 e confere a atualização, a cópia de segurança e os dados.

    A versão esperada é a de um banco novo, criado pelo mesmo programa. As linhas do exemplo são das que nenhuma
    migração altera de propósito: se uma migração futura precisar mudá-las, esta conferência é revista com ela.
    """

    SAMPLE = Path("release_checks") / "samples" / "banco_versao_7.sql"
    _COMMAND = "planilha"

    def __init__(self, program: ProgramUnderTest, project_root: Path) -> None:
        self._program = program
        self._sample = project_root / self.SAMPLE

    def run(self, workspace: Path) -> str:
        latest = self._open(workspace / "banco novo").version
        folder = workspace / "banco antigo"
        original = self._create_old_database(folder)
        updated = self._open(folder)

        if updated.version != latest:
            raise ReleaseCheckError(
                f"O banco antigo ficou na versão {updated.version}, e um banco novo é criado na {latest}."
            )
        if self._only_copy(folder, original.version) != original:
            raise ReleaseCheckError("A cópia de segurança do banco está diferente do banco original.")
        if changed := original.tables_changed_in(updated):
            raise ReleaseCheckError(f"A atualização do banco mudou os dados de: {', '.join(changed)}.")
        return f"o banco antigo foi da versão {original.version} para a {latest}, com cópia e com os mesmos dados."

    def _open(self, folder: Path) -> DatabaseContents:
        """Abre o banco da pasta pelo programa (que o cria ou atualiza) e lê o resultado."""
        folder.mkdir(parents=True, exist_ok=True)
        self._program.run(folder, self._COMMAND)
        return DatabaseContents.read(self._database(folder))

    def _create_old_database(self, folder: Path) -> DatabaseContents:
        path = self._database(folder)
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript(self._sample.read_text(encoding="utf-8"))
        return DatabaseContents.read(path)

    @staticmethod
    def _only_copy(folder: Path, version: int) -> DatabaseContents:
        copies = list((folder / "data" / "copias-do-banco").glob(f"job_applier_versao-{version}_*.db"))
        if len(copies) != 1:
            raise ReleaseCheckError(
                f"Deveria haver exatamente uma cópia da versão {version} em data/copias-do-banco, mas há {len(copies)}."
            )
        return DatabaseContents.read(copies[0])

    @staticmethod
    def _database(folder: Path) -> Path:
        return folder / "data" / "job_applier.db"

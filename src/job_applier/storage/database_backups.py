import contextlib
import filecmp
import logging
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class DatabaseUpdateError(Exception):
    """O banco não pôde ser atualizado e continua como estava; a mensagem é pensada para a pessoa."""


class DatabaseBackupError(DatabaseUpdateError):
    """Sem a cópia de segurança, a atualização nem começa."""


class DatabaseBackups:
    """Cópias completas do banco, feitas antes de cada atualização do formato e guardadas em data/copias-do-banco.

    Quem chama já reservou a escrita do banco (Database): ninguém grava durante a cópia nem copia ao mesmo tempo.
    A cópia usa o backup do SQLite, é conferida e só então recebe o nome definitivo. A limpeza só enxerga os nomes
    criados aqui, dentro desta pasta.
    """

    FOLDER_NAME = "copias-do-banco"
    KEPT = 5
    _PARTIAL_NAME = "copia-em-andamento.parcial"

    def __init__(self, database: Path, now: Callable[[], datetime] = datetime.now) -> None:
        self._database = database
        self._folder = database.parent / self.FOLDER_NAME
        self._now = now
        self._name_pattern = re.compile(
            rf"{re.escape(database.stem)}_versao-\d+_"
            rf"(?P<moment>\d{{4}}-\d\d-\d\d_\d\d-\d\d-\d\d)(?:_(?P<repeat>\d+))?{re.escape(database.suffix)}"
        )

    def save(self, version: int) -> Path:
        """Copia o banco inteiro; se a última cópia já é igual (uma tentativa que falhou), aproveita-a."""
        partial = self._folder / self._PARTIAL_NAME
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            self._discard(partial)
            try:
                self._copy_to(partial)
                self._check(partial, version)
                return self._keep(partial, version)
            finally:
                self._discard(partial)
        except (OSError, sqlite3.Error) as error:
            raise DatabaseBackupError(
                "Não consegui salvar a cópia de segurança do banco de vagas, então não atualizei nada: os seus dados "
                f"continuam como estavam. Confira se há espaço no disco e se o programa pode gravar em "
                f"{self._folder.resolve()} e tente de novo. (Detalhe: {error})"
            ) from error

    def prune(self) -> None:
        """Apaga as cópias mais antigas. O banco já foi atualizado: se a limpeza falhar, fica para a próxima vez."""
        try:
            for copy in self._copies()[: -self.KEPT]:
                copy.unlink(missing_ok=True)
        except OSError as error:
            logger.warning("Não consegui apagar as cópias antigas do banco: %s", error)

    def _copy_to(self, target: Path) -> None:
        with closing(sqlite3.connect(self._database)) as source, closing(sqlite3.connect(target)) as copy:
            source.backup(copy)

    @staticmethod
    def _check(copy: Path, version: int) -> None:
        with closing(sqlite3.connect(copy)) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
            copied_version = connection.execute("PRAGMA user_version").fetchone()[0]
        if result != "ok" or copied_version != version:
            raise sqlite3.DatabaseError(f"a cópia não passou na conferência: {result}")

    def _keep(self, partial: Path, version: int) -> Path:
        copies = self._copies()
        if copies and filecmp.cmp(copies[-1], partial, shallow=False):
            return copies[-1]
        path = self._available_path(version)
        os.replace(partial, path)
        logger.info("Cópia de segurança do banco salva em %s.", path)
        return path

    def _available_path(self, version: int) -> Path:
        stem = f"{self._database.stem}_versao-{version}_{self._now():%Y-%m-%d_%H-%M-%S}"
        path, repeat = self._folder / f"{stem}{self._database.suffix}", 2
        while path.exists():
            path, repeat = self._folder / f"{stem}_{repeat}{self._database.suffix}", repeat + 1
        return path

    def _copies(self) -> list[Path]:
        """As cópias feitas por esta classe, da mais antiga para a mais nova."""
        found = []
        for path in self._folder.iterdir():
            match = self._name_pattern.fullmatch(path.name)
            if match and path.is_file():
                found.append((match["moment"], int(match["repeat"] or 1), path))
        return [path for *_, path in sorted(found)]

    @staticmethod
    def _discard(partial: Path) -> None:
        for path in (partial, partial.with_name(f"{partial.name}-journal")):
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)

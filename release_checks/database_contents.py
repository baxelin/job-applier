import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from release_checks.release_check_error import ReleaseCheckError


@dataclass(frozen=True)
class DatabaseContents:
    """Versão e linhas de todas as tabelas de um banco, para comparar antes e depois da atualização."""

    version: int
    tables: dict[str, list[dict[str, object]]]

    @classmethod
    def read(cls, path: Path) -> Self:
        try:
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
                connection.row_factory = sqlite3.Row
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                names = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
                return cls(version, {name: cls._rows(connection, name) for (name,) in names})
        except sqlite3.Error as error:
            raise ReleaseCheckError(f"Não consegui ler o banco {path}: {error}") from error

    @staticmethod
    def _rows(connection: sqlite3.Connection, table: str) -> list[dict[str, object]]:
        return [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY 1')]

    def tables_changed_in(self, updated: Self) -> list[str]:
        """Tabelas cujas linhas ou valores mudaram; tabelas e colunas que só existem em `updated` não contam."""
        return [name for name, rows in self.tables.items() if not self._same_rows(rows, updated.tables.get(name))]

    @staticmethod
    def _same_rows(rows: list[dict[str, object]], updated: list[dict[str, object]] | None) -> bool:
        return (
            updated is not None
            and len(rows) == len(updated)
            and all(old.items() <= new.items() for old, new in zip(rows, updated, strict=True))
        )

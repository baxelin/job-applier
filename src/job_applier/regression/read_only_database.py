import sqlite3
from pathlib import Path


class ReadOnlyDatabase:
    """Lê um banco SQLite sem alterá-lo: não passa por Database, então não roda migrações nos backups."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def rows(self, query: str) -> list[tuple]:
        connection = sqlite3.connect(f"{self._path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return connection.execute(query).fetchall()
        finally:
            connection.close()

import os
from pathlib import Path


class TextFile:
    """Arquivo de texto trocado de uma vez, para nunca ficar pela metade."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def replace(self, content: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_name(f"{self._path.name}.tmp")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, self._path)

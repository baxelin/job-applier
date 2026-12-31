import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path


class AnswerBookBackups:
    """Cópias do respostas.json, feitas antes de o painel trocar ou apagar uma resposta. Ficam só as mais novas."""

    KEPT = 10
    _NAME = re.compile(r"respostas_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-\d{6}\.json")

    def __init__(self, folder: Path, now: Callable[[], datetime] = datetime.now) -> None:
        self._folder = folder
        self._now = now

    def save(self, content: str) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"respostas_{self._now():%Y-%m-%d_%H-%M-%S-%f}.json"
        path.write_text(content, encoding="utf-8")
        copies = sorted(item for item in self._folder.iterdir() if self._NAME.fullmatch(item.name))
        for old in copies[: -self.KEPT]:
            old.unlink(missing_ok=True)

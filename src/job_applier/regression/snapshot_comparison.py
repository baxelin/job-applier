import difflib
import json
from pathlib import Path


class SnapshotFile:
    """Foto de regressão em JSON (data/regressao/<nome>.json), com chaves ordenadas para comparar com diff."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def exists(self) -> bool:
        return self.path.exists()

    def save(self, snapshot: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    def load(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))


class SnapshotComparison:
    """Lista o que mudou entre duas fotos, pelo caminho de cada valor (seção > chave > campo).

    Textos de várias linhas (o HTML do CV) mostram só as linhas diferentes, num diff curto.
    """

    _DIFF_LINES = 12
    _VALUE_LENGTH = 200

    def __init__(self, before: dict, after: dict) -> None:
        self._before = before
        self._after = after

    def differences(self) -> list[str]:
        return list(self._compare((), self._before, self._after))

    def _compare(self, path: tuple[str, ...], before: object, after: object):
        if before == after:
            return
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(before.keys() | after.keys()):
                if key not in after:
                    yield f"{self._label(path + (key,))}: removido"
                elif key not in before:
                    yield f"{self._label(path + (key,))}: novo"
                else:
                    yield from self._compare(path + (key,), before[key], after[key])
        elif isinstance(before, str) and isinstance(after, str) and "\n" in before + after:
            yield f"{self._label(path)}:\n{self._text_diff(before, after)}"
        else:
            yield f"{self._label(path)}: {self._short(before)} -> {self._short(after)}"

    def _text_diff(self, before: str, after: str) -> str:
        lines = difflib.unified_diff(before.splitlines(), after.splitlines(), "antes", "depois", n=0, lineterm="")
        changed = [line for line in lines if not line.startswith(("---", "+++", "@@"))]
        shown = changed[: self._DIFF_LINES]
        if len(changed) > len(shown):
            shown.append(f"... e mais {len(changed) - len(shown)} linhas")
        return "\n".join(f"    {line}" for line in shown)

    def _short(self, value: object) -> str:
        text = json.dumps(value, ensure_ascii=False)
        return text if len(text) <= self._VALUE_LENGTH else f"{text[: self._VALUE_LENGTH]}..."

    @staticmethod
    def _label(path: tuple[str, ...]) -> str:
        return " > ".join(path)

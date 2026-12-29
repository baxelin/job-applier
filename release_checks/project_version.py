import tomllib
from pathlib import Path

from release_checks.release_check_error import ReleaseCheckError


class ProjectVersion:
    """Versão escrita no pyproject.toml, a única fonte: a tag publicada é "v" seguido dela."""

    def __init__(self, pyproject: Path) -> None:
        self._pyproject = pyproject

    def read(self) -> str:
        try:
            return tomllib.loads(self._pyproject.read_text(encoding="utf-8"))["project"]["version"]
        except (OSError, tomllib.TOMLDecodeError, KeyError) as error:
            raise ReleaseCheckError(f"Não consegui ler a versão em {self._pyproject}: {error!r}") from error

    def check_tag(self, tag: str) -> str:
        version = self.read()
        if tag != f"v{version}":
            raise ReleaseCheckError(
                f"A tag '{tag}' não bate com a versão do pyproject.toml ({version}): a tag deveria ser 'v{version}'. "
                "Nada foi publicado. Corrija a versão ou apague esta tag e crie a certa."
            )
        return f"a tag {tag} bate com a versão do pyproject.toml."

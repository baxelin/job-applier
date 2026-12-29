import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from release_checks.release_check_error import ReleaseCheckError


class ProgramUnderTest:
    """Roda o programa gerado como no computador de quem o baixa: sem Python, Playwright nem bibliotecas no PATH."""

    _DEVELOPMENT_VARIABLES = ("PLAYWRIGHT_", "PYTHON", "WEASYPRINT_")

    def __init__(self, command: Sequence[str], timeout_seconds: float = 180) -> None:
        self._command = tuple(command)
        self._timeout_seconds = timeout_seconds

    def run(self, folder: Path, *arguments: str) -> str:
        """Executa um comando na pasta da pessoa e devolve o que ele escreveu."""
        name = " ".join(arguments)
        try:
            result = subprocess.run(
                [*self._command, "--pasta", str(folder), *arguments],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                env=self._environment(),
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise ReleaseCheckError(f"O comando '{name}' não terminou em {self._timeout_seconds} s.") from error
        except OSError as error:
            raise ReleaseCheckError(f"Não consegui abrir o programa {self._command[0]}: {error}") from error
        if result.returncode != 0:
            raise ReleaseCheckError(f"O comando '{name}' terminou com o código {result.returncode}:\n{result.stdout}")
        return result.stdout

    def _environment(self) -> dict[str, str]:
        kept = {
            name: value for name, value in os.environ.items() if not name.startswith(self._DEVELOPMENT_VARIABLES)
        }
        return {**kept, "PATH": self._system_path()}

    @staticmethod
    def _system_path() -> str:
        if sys.platform != "win32":
            return os.defpath
        windows = os.environ["SYSTEMROOT"]
        return os.pathsep.join((os.path.join(windows, "System32"), windows))

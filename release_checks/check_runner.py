import os
from collections.abc import Callable

from release_checks.release_check_error import ReleaseCheckError


class CheckRunner:
    """Roda as conferências em ordem e para na primeira que falhar.

    No GitHub Actions, a falha vira uma anotação, visível na página da execução sem abrir o log.
    """

    def run(self, *checks: Callable[[], str]) -> int:
        for check in checks:
            try:
                print(f"OK: {check()}", flush=True)
            except ReleaseCheckError as error:
                print(self._failure(str(error)), flush=True)
                return 1
        return 0

    @staticmethod
    def _failure(message: str) -> str:
        if os.environ.get("GITHUB_ACTIONS") != "true":
            return f"FALHOU: {message}"
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return f"::error::{escaped}"

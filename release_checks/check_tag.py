"""Confere a tag: python -m release_checks.check_tag v0.2.0 (só a biblioteca padrão, para falhar em segundos)."""

import sys
from pathlib import Path

from release_checks.check_runner import CheckRunner
from release_checks.project_version import ProjectVersion


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print("Uso: python -m release_checks.check_tag <tag>")
        return 2
    version = ProjectVersion(Path(__file__).resolve().parents[1] / "pyproject.toml")
    return CheckRunner().run(lambda: version.check_tag(sys.argv[1]))


if __name__ == "__main__":
    raise SystemExit(main())

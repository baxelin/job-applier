"""Confere o programa gerado: python -m release_checks.check_program dist/job-applier/job-applier.exe"""

import sys
import tempfile
from pathlib import Path

from release_checks.check_runner import CheckRunner
from release_checks.old_database_check import OldDatabaseCheck
from release_checks.program_under_test import ProgramUnderTest
from release_checks.resume_check import ResumeCheck
from release_checks.startup_check import StartupCheck

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print("Uso: python -m release_checks.check_program <job-applier.exe>")
        return 2
    program = ProgramUnderTest([str(Path(sys.argv[1]).resolve())])
    checks = [check(program, PROJECT_ROOT) for check in (StartupCheck, ResumeCheck, OldDatabaseCheck)]
    # Espaço e acento no caminho, como em muitas pastas de usuário do Windows
    with tempfile.TemporaryDirectory(prefix="conferência do programa ", ignore_cleanup_errors=True) as folder:
        return CheckRunner().run(*(lambda check=check: check.run(Path(folder)) for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())

import sys

from job_applier.cli import CommandLine
from job_applier.console import Console
from job_applier.installed_program import InstalledProgram


def main() -> None:
    Console.use_utf8((sys.stdout, sys.stderr))
    raise SystemExit(CommandLine().run(InstalledProgram.current().arguments(sys.argv[1:])))


if __name__ == "__main__":
    main()

from pathlib import Path

from release_checks.example_person import ExamplePerson
from release_checks.program_under_test import ProgramUnderTest


class StartupCheck:
    """O programa abre, encontra o Firefox embutido e aceita os dados de exemplo (comando validar)."""

    def __init__(self, program: ProgramUnderTest, project_root: Path) -> None:
        self._program = program
        self._person = ExamplePerson(project_root)

    def run(self, workspace: Path) -> str:
        self._program.run(self._person.create(workspace / "início"), "validar")
        return "o programa abre, com o Firefox embutido e os dados de exemplo."

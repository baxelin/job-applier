from release_checks.startup_check import StartupCheck
from tests.conftest import PROJECT_ROOT
from tests.release_checks.conftest import FakeProgram


class TestStartupCheck:
    def test_validates_the_example_data(self, workspace):
        program = FakeProgram(lambda folder: None)

        StartupCheck(program, PROJECT_ROOT).run(workspace)

        [folder] = workspace.iterdir()
        assert program.commands == [("validar",)]
        assert sorted(path.name for path in folder.rglob("*.json")) == [
            "config.json", "cv_base.json", "respostas.json", "termos.json",
        ]

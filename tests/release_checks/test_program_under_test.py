import sys

import pytest

from release_checks.program_under_test import ProgramUnderTest
from release_checks.release_check_error import ReleaseCheckError


def program(tmp_path, code: str, **options) -> ProgramUnderTest:
    script = tmp_path / "programa.py"
    script.write_text(code, encoding="utf-8")
    return ProgramUnderTest([sys.executable, "-X", "utf8", str(script)], **options)


class TestProgramUnderTest:
    def test_runs_the_command_in_the_given_folder(self, tmp_path):
        output = program(tmp_path, "import sys; print(sys.argv[1:])").run(tmp_path / "é aqui", "cv", "vaga.txt")

        assert output.strip() == str(["--pasta", str(tmp_path / "é aqui"), "cv", "vaga.txt"])

    def test_failure_shows_what_the_program_said(self, tmp_path):
        code = "import sys; print('na saída'); print('Não deu', file=sys.stderr); sys.exit(3)"

        with pytest.raises(ReleaseCheckError) as error:
            program(tmp_path, code).run(tmp_path, "validar")

        assert all(text in str(error.value) for text in ("validar", "código 3", "na saída", "Não deu"))

    def test_a_program_that_never_ends_fails(self, tmp_path):
        with pytest.raises(ReleaseCheckError, match="não terminou"):
            program(tmp_path, "import time; time.sleep(60)", timeout_seconds=0.5).run(tmp_path, "cv")

    def test_a_missing_program_fails(self, tmp_path):
        with pytest.raises(ReleaseCheckError, match="Não consegui abrir"):
            ProgramUnderTest([str(tmp_path / "job-applier.exe")]).run(tmp_path, "validar")

    def test_hides_the_development_tools_of_the_machine(self, tmp_path, monkeypatch):
        """O computador de quem baixa não tem Python, Playwright nem bibliotecas no PATH."""
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "algum-lugar")
        monkeypatch.setenv("PYTHONPATH", "algum-lugar")
        monkeypatch.setenv("PATH", "pasta-com-ferramentas")

        output = program(tmp_path, "import os; print(dict(os.environ))").run(tmp_path, "validar")

        assert "algum-lugar" not in output and "pasta-com-ferramentas" not in output

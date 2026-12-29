import subprocess
import sys

import pytest

from release_checks.project_version import ProjectVersion
from release_checks.release_check_error import ReleaseCheckError
from tests.conftest import PROJECT_ROOT


@pytest.fixture
def pyproject(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "job-applier"\nversion = "0.2.0"\n', encoding="utf-8")
    return path


class TestProjectVersion:
    def test_accepts_the_tag_of_the_project_version(self, pyproject):
        assert "v0.2.0" in ProjectVersion(pyproject).check_tag("v0.2.0")

    @pytest.mark.parametrize("tag", ["v0.3.0", "v0.2", "v0.2.0-rc1", "0.2.0", "V0.2.0", "v0.2.00", ""])
    def test_refuses_any_other_tag_saying_both_versions(self, pyproject, tag):
        with pytest.raises(ReleaseCheckError) as error:
            ProjectVersion(pyproject).check_tag(tag)

        assert f"'{tag}'" in str(error.value)
        assert "0.2.0" in str(error.value) and "Nada foi publicado" in str(error.value)

    @pytest.mark.parametrize("content", ["[project]\nname = 'x'\n", "isto não é toml", None])
    def test_explains_a_pyproject_without_a_readable_version(self, tmp_path, content):
        path = tmp_path / "pyproject.toml"
        if content is not None:
            path.write_text(content, encoding="utf-8")

        with pytest.raises(ReleaseCheckError, match="Não consegui ler a versão"):
            ProjectVersion(path).check_tag("v0.2.0")

    @pytest.mark.parametrize(("suffix", "exit_code"), [("", 0), ("9", 1)])
    def test_the_command_run_by_the_workflow_uses_the_real_version(self, suffix, exit_code):
        """-S e -E tiram as bibliotecas instaladas: o job da versão não instala nada."""
        tag = f"v{ProjectVersion(PROJECT_ROOT / 'pyproject.toml').read()}{suffix}"

        result = subprocess.run(
            [sys.executable, "-S", "-E", "-m", "release_checks.check_tag", tag], cwd=PROJECT_ROOT, capture_output=True
        )

        assert result.returncode == exit_code, result.stderr

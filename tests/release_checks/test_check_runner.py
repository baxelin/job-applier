import pytest

from release_checks.check_runner import CheckRunner
from release_checks.release_check_error import ReleaseCheckError


def failing() -> str:
    raise ReleaseCheckError("100% errado\nsegunda linha")


@pytest.fixture(autouse=True)
def outside_github(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


class TestCheckRunner:
    def test_reports_each_check_that_passes(self, capsys):
        assert CheckRunner().run(lambda: "um", lambda: "dois") == 0
        assert capsys.readouterr().out == "OK: um\nOK: dois\n"

    def test_stops_at_the_first_failure(self, capsys):
        assert CheckRunner().run(lambda: "um", failing, lambda: "nunca") == 1

        output = capsys.readouterr().out
        assert "FALHOU: 100% errado\nsegunda linha" in output
        assert "nunca" not in output

    def test_failure_becomes_an_annotation_on_github(self, capsys, monkeypatch):
        monkeypatch.setenv("GITHUB_ACTIONS", "true")

        CheckRunner().run(failing)

        assert "::error::100%25 errado%0Asegunda linha\n" in capsys.readouterr().out

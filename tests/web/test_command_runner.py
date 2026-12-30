import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from job_applier.web.command_runner import CommandRunner, ProgramLauncher, RunnableAction, RunnerError

ROOT = Path(__file__).resolve().parents[2]

ECHO = """
import sys
for argument in sys.argv[1:]:
    print(argument)
"""

WAIT_FOR_STOP = """
import sys, time
from pathlib import Path
from job_applier.stop_request import StopRequestWatcher
try:
    with StopRequestWatcher(Path(sys.argv[1]), discard_stale=False):
        print("começou", flush=True)
        time.sleep(30)
except KeyboardInterrupt:
    print("parou", flush=True)
    sys.exit(130)
"""


class ScriptLauncher:
    """Roda um script Python no lugar do programa, recebendo os argumentos que o executor montou."""

    def __init__(self, script: str, *leading: str) -> None:
        self._script = script
        self._leading = leading
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, arguments):
        self.calls.append(tuple(arguments))
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT / "src")}
        return subprocess.Popen(
            [sys.executable, "-c", self._script, *self._leading, *arguments],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=env,
        )


def wait_until_finished(runner: CommandRunner, timeout: float = 15):
    deadline = time.monotonic() + timeout
    while runner.progress().running:
        assert time.monotonic() < deadline, "o comando não terminou a tempo"
        time.sleep(0.05)
    return runner.progress()


def wait_for_line(runner: CommandRunner, line: str, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while line not in runner.progress().lines:
        assert time.monotonic() < deadline, f"a linha {line!r} não apareceu"
        time.sleep(0.05)


class TestRunnableAction:
    def test_adds_the_job_limit_only_to_limited_actions(self):
        assert RunnableAction("a", "A", ("buscar",), limited=True).command_line(5) == ("buscar", "--max-vagas", "5")
        assert RunnableAction("b", "B", ("login",)).command_line(5) == ("login",)
        assert RunnableAction("c", "C", ("buscar",), limited=True).command_line(None) == ("buscar",)


class TestInHireActions:
    def test_opens_one_job_at_a_time_unless_the_person_asks_for_more(self):
        actions = {action.id: action for action in CommandRunner.ACTIONS}

        assert actions["inhire"].command_line(1) == ("inhire", "--max-vagas", "1")
        assert actions["inhire-ensaio"].command_line(2) == ("inhire", "--ensaio", "--max-vagas", "2")
        assert actions["inhire"].default_jobs == actions["inhire-ensaio"].default_jobs == 1


class TestCommandRunner:
    def test_runs_the_chosen_action_and_keeps_the_output(self, tmp_path):
        launcher = ScriptLauncher(ECHO)
        runner = CommandRunner(launcher, tmp_path / "parar.pedido")

        runner.start("buscar-e-aplicar", 7)
        progress = wait_until_finished(runner)

        assert launcher.calls == [("buscar-e-aplicar", "--max-vagas", "7")]
        assert progress.lines == ("buscar-e-aplicar", "--max-vagas", "7")
        assert progress.exit_code == 0 and progress.label == "Buscar vagas e se candidatar"

    def test_returns_only_the_lines_after_the_given_position(self, tmp_path):
        runner = CommandRunner(ScriptLauncher(ECHO), tmp_path / "parar.pedido")
        runner.start("repetir-pendentes")
        wait_until_finished(runner)

        later = runner.progress(since=1)

        assert later.lines == ("--repetir-pendentes",) and later.next_line == 2

    def test_refuses_a_second_command_while_one_is_running(self, tmp_path):
        stop_request = tmp_path / "parar.pedido"
        runner = CommandRunner(ScriptLauncher(WAIT_FOR_STOP, str(stop_request)), stop_request)
        runner.start("login")
        try:
            with pytest.raises(RunnerError, match="Já tem um comando rodando"):
                runner.start("buscar")
        finally:
            runner.shutdown(grace_seconds=10)

    def test_a_command_running_outside_the_panel_is_respected(self, tmp_path):
        """A busca aberta no terminal não pode perder o pedido de parada nem ser parada por esta página."""
        stop_request, launcher = tmp_path / "parar.pedido", ScriptLauncher(ECHO)
        stop_request.touch()
        runner = CommandRunner(launcher, stop_request, browser_in_use=lambda: True)

        with pytest.raises(RunnerError, match="Já tem um comando rodando"):
            runner.start("buscar")

        assert launcher.calls == [] and stop_request.exists() and runner.progress().label is None

    def test_stop_interrupts_the_command_through_the_request_file(self, tmp_path):
        stop_request = tmp_path / "parar.pedido"
        runner = CommandRunner(ScriptLauncher(WAIT_FOR_STOP, str(stop_request)), stop_request)
        runner.start("login")
        wait_for_line(runner, "começou")

        runner.stop()
        assert runner.progress().stopping
        progress = wait_until_finished(runner)

        assert progress.lines[-1] == "parou" and progress.exit_code == 130
        assert not progress.stopping and not stop_request.exists()

    def test_a_stop_pressed_while_the_program_loads_is_not_lost(self, tmp_path):
        stop_request = tmp_path / "parar.pedido"
        runner = CommandRunner(ScriptLauncher(WAIT_FOR_STOP, str(stop_request)), stop_request)
        runner.start("login")

        runner.stop()

        assert wait_until_finished(runner).exit_code == 130

    def test_rejects_unknown_actions_and_out_of_range_limits(self, tmp_path):
        runner = CommandRunner(ScriptLauncher(ECHO), tmp_path / "parar.pedido")

        with pytest.raises(RunnerError, match="Comando desconhecido"):
            runner.start("apagar-tudo")
        with pytest.raises(RunnerError, match="entre 1 e 1000"):
            runner.start("buscar", 0)

    def test_stop_without_a_running_command_does_nothing(self, tmp_path):
        stop_request = tmp_path / "parar.pedido"
        runner = CommandRunner(ScriptLauncher(ECHO), stop_request)

        runner.stop()

        assert not stop_request.exists() and runner.progress().label is None

    def test_keeps_only_the_most_recent_lines(self, tmp_path, monkeypatch):
        monkeypatch.setattr(CommandRunner, "MAX_LINES", 3)
        runner = CommandRunner(ScriptLauncher("for n in range(10): print(n)"), tmp_path / "parar.pedido")
        runner.start("login")
        progress = wait_until_finished(runner)

        assert progress.lines == ("7", "8", "9") and progress.next_line == 10
        assert runner.progress(since=8).lines == ("8", "9")


class TestProgramLauncher:
    def test_runs_the_program_in_the_person_folder_with_utf8_output(self, tmp_path):
        process = ProgramLauncher(tmp_path)(["relatorio", "--data", "2026-12-15"])
        output, _ = process.communicate(timeout=60)

        assert process.returncode == 0
        assert "Resumo de 15/12/2026" in output and "Nada esperando por você." in output
        assert (tmp_path / "data" / "job_applier.db").exists()

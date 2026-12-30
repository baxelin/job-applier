import os
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from job_applier.run_activity import BrowserInUseError


@dataclass(frozen=True)
class RunnableAction:
    """Comando que a interface pode rodar, com o texto do botão.

    `limited` = aceita o número máximo de vagas; `default_jobs` é o número que já vem no campo.
    """

    id: str
    label: str
    arguments: tuple[str, ...]
    limited: bool = False
    default_jobs: int = 20

    def command_line(self, max_jobs: int | None) -> tuple[str, ...]:
        if self.limited and max_jobs is not None:
            return (*self.arguments, "--max-vagas", str(max_jobs))
        return self.arguments


class RunnerError(Exception):
    """Pedido que o executor não pode atender (outro comando rodando, ação desconhecida, número inválido)."""


@dataclass(frozen=True)
class RunProgress:
    """Linhas novas desde `since`, onde continuar (`next_line`) e a situação do comando."""

    label: str | None
    lines: tuple[str, ...]
    next_line: int
    running: bool
    exit_code: int | None
    stopping: bool

    def to_json(self) -> dict[str, object]:
        return {
            "label": self.label,
            "lines": list(self.lines),
            "next": self.next_line,
            "running": self.running,
            "exit_code": self.exit_code,
            "stopping": self.stopping,
        }


class RunningProcess(Protocol):
    stdout: IO[str] | None

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def kill(self) -> None: ...


Launcher = Callable[[Sequence[str]], RunningProcess]


class ProgramLauncher:
    """Abre o próprio programa num processo separado, com a pasta da pessoa e a saída em UTF-8 por um pipe."""

    MARKER = "JOB_APPLIER_PELA_INTERFACE"

    @classmethod
    def launched_this_process(cls) -> bool:
        return os.environ.get(cls.MARKER) == "1"

    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root

    def __call__(self, arguments: Sequence[str]) -> RunningProcess:
        return subprocess.Popen(
            [*self._program(), "--pasta", str(self._project_root), *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", self.MARKER: "1"},
        )

    @staticmethod
    def _program() -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable]
        return [sys.executable, "-m", "job_applier"]


class CommandRunner:
    """Roda um comando por vez (o navegador e o perfil do LinkedIn não podem ser usados por dois ao mesmo tempo).

    A saída fica guardada em memória para a página mostrar o andamento. O pedido de parada é um arquivo que o
    comando vigia: ele para como num Ctrl+C, registra a execução como interrompida e fecha o navegador.

    Um comando aberto fora daqui, no terminal, também conta (`browser_in_use`). A conferência vem antes de apagar
    o pedido de parada, que nesse caso é da outra execução.
    """

    ACTIONS = (
        RunnableAction("buscar-e-aplicar", "Buscar vagas e se candidatar", ("buscar-e-aplicar",), limited=True),
        RunnableAction(
            "repetir-pendentes",
            "Tentar de novo as vagas com perguntas já respondidas",
            ("aplicar", "--repetir-pendentes"),
        ),
        RunnableAction("buscar", "Só buscar vagas (sem se candidatar)", ("buscar",), limited=True),
        RunnableAction(
            "inhire", "Preencher vagas da InHire (você confere e envia)", ("inhire",), limited=True, default_jobs=1
        ),
        RunnableAction(
            "inhire-ensaio", "Ensaiar vagas da InHire (sem enviar)", ("inhire", "--ensaio"), limited=True, default_jobs=1
        ),
        RunnableAction("login", "Entrar no LinkedIn", ("login",)),
    )
    MAX_LINES = 5000
    MAX_JOBS_RANGE = range(1, 1001)

    def __init__(
        self, launcher: Launcher, stop_request: Path, browser_in_use: Callable[[], bool] = lambda: False
    ) -> None:
        self._launcher = launcher
        self._browser_in_use = browser_in_use
        self._stop_request = stop_request
        self._lock = threading.Lock()
        self._process: RunningProcess | None = None
        self._label: str | None = None
        self._lines: list[str] = []
        self._dropped = 0
        self._stopping = False
        self._reader: threading.Thread | None = None

    def start(self, action_id: str, max_jobs: int | None = None) -> None:
        action = self._action(action_id)
        self._check_max_jobs(max_jobs)
        with self._lock:
            if self._is_running():
                raise RunnerError(f"Já tem um comando rodando ({self._label}). Espere terminar ou aperte Parar.")
            if self._browser_in_use():
                raise RunnerError(str(BrowserInUseError()))
            self._stop_request.unlink(missing_ok=True)
            self._lines, self._dropped, self._stopping, self._label = [], 0, False, action.label
            self._process = self._launcher(action.command_line(max_jobs))
            self._reader = threading.Thread(target=self._read_output, args=(self._process,), daemon=True)
            self._reader.start()

    def stop(self) -> None:
        with self._lock:
            if not self._is_running():
                return
            self._stopping = True
            self._stop_request.parent.mkdir(parents=True, exist_ok=True)
            self._stop_request.touch()

    def progress(self, since: int = 0) -> RunProgress:
        with self._lock:
            start = max(since - self._dropped, 0)
            running = self._is_running()
            exit_code = None if running or self._process is None else self._process.poll()
            return RunProgress(
                label=self._label,
                lines=tuple(self._lines[start:]),
                next_line=self._dropped + len(self._lines),
                running=running,
                exit_code=exit_code,
                stopping=self._stopping and running,
            )

    def shutdown(self, grace_seconds: float = 30) -> None:
        """Ao fechar a interface: pede para parar e, se o comando não parar a tempo, encerra o processo."""
        self.stop()
        process = self._process
        if process is None:
            return
        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
        if self._reader is not None:
            self._reader.join(timeout=5)

    def _read_output(self, process: RunningProcess) -> None:
        if process.stdout is None:
            return
        for line in process.stdout:
            self._append(line.rstrip("\r\n"))
        process.wait()

    def _append(self, line: str) -> None:
        with self._lock:
            self._lines.append(line)
            excess = len(self._lines) - self.MAX_LINES
            if excess > 0:
                del self._lines[:excess]
                self._dropped += excess

    def _is_running(self) -> bool:
        if self._process is None:
            return False
        reader_alive = self._reader is not None and self._reader.is_alive()
        return reader_alive or self._process.poll() is None

    def _action(self, action_id: str) -> RunnableAction:
        for action in self.ACTIONS:
            if action.id == action_id:
                return action
        raise RunnerError(f'Comando desconhecido: "{action_id}".')

    def _check_max_jobs(self, max_jobs: int | None) -> None:
        if max_jobs is not None and max_jobs not in self.MAX_JOBS_RANGE:
            raise RunnerError(
                f"O número de vagas precisa ficar entre {self.MAX_JOBS_RANGE.start} e {self.MAX_JOBS_RANGE.stop - 1}."
            )

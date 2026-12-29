import contextlib
import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

logger = logging.getLogger(__name__)


class ProcessLock:
    """Trava de arquivo do sistema operacional: some sozinha quando o processo acaba, mesmo encerrado à força.

    O Windows pode levar alguns milissegundos para soltar a trava de um processo morto: `acquire_patiently` insiste
    por esse tempo, para que uma sobra não pareça um programa aberto.
    """

    _PATIENCE_SECONDS = 1.0
    _RETRY_SECONDS = 0.05

    def __init__(self, path: Path) -> None:
        self._path = path
        self._file: IO[bytes] | None = None

    @property
    def is_held(self) -> bool:
        """Se é este objeto que segura a trava (não diz nada sobre outros processos)."""
        return self._file is not None

    def acquire(self) -> bool:
        """Tenta travar sem esperar; falso quando outro processo já segura a trava."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        file = self._path.open("ab")
        try:
            self._lock(file)
        except OSError:
            file.close()
            return False
        self._file = file
        return True

    def acquire_patiently(self) -> bool:
        deadline = time.monotonic() + self._PATIENCE_SECONDS
        while not self.acquire():
            if time.monotonic() >= deadline:
                return False
            time.sleep(self._RETRY_SECONDS)
        return True

    def release(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    @staticmethod
    def _lock(file: IO[bytes]) -> None:
        if os.name == "nt":
            import msvcrt

            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


class BrowserInUseError(Exception):
    """Outro comando já usa o navegador desta pasta."""

    def __init__(self) -> None:
        super().__init__(
            "Já tem um comando rodando nesta pasta (uma busca, um envio ou o login), em outra janela ou no painel. "
            "Espere terminar, ou pare por lá, e tente de novo."
        )


class BrowserUse:
    """Só um comando por vez usa o navegador de uma pasta: o Firefox, o login e a fila de vagas são os mesmos.

    O arquivo da trava fica na pasta depois do uso. Apagá-lo abriria uma brecha no Linux: quem já o tinha aberto
    travaria o arquivo apagado enquanto outro travaria o novo. Sozinho, ele não impede nada: o que vale é a trava,
    que some com o processo. Como em RunActivity, o Docker e o Windows não enxergam a trava um do outro.
    """

    def __init__(self, folder: Path, environment: str) -> None:
        self._path = folder / f"navegador.{environment}.lock"

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        lock = ProcessLock(self._path)
        if not lock.acquire_patiently():
            raise BrowserInUseError
        try:
            yield
        finally:
            lock.release()

    def is_busy(self) -> bool:
        lock = ProcessLock(self._path)
        if not lock.acquire_patiently():
            return True
        lock.release()
        return False


class RunActivity:
    """Diz se uma execução registrada como "em andamento" ainda roda de verdade.

    Cada execução segura a trava de um arquivo só dela (data/execucoes/<id>.<ambiente>.lock). Quem encontra a trava
    livre, ou nenhum arquivo, sabe que o processo acabou sem registrar o fim.

    O Docker e o Windows não enxergam as travas um do outro, por isso o ambiente faz parte do nome: a execução do
    outro ambiente nunca é dada como abandonada aqui, só na próxima vez em que o programa rodar por lá.
    """

    def __init__(self, folder: Path, environment: str) -> None:
        self._folder = folder
        self._environment = environment

    @contextmanager
    def running(self, run_id: int) -> Iterator[None]:
        path = self._path(run_id)
        lock = ProcessLock(path)
        try:
            lock.acquire()
        except OSError as error:
            logger.warning("Não consegui marcar a execução como ativa: %s", error)
        try:
            yield
        finally:
            lock.release()
            self._remove(path)

    def is_abandoned(self, run_id: int) -> bool:
        path = self._path(run_id)
        if not path.exists():
            return not any(self._folder.glob(f"{run_id}.*.lock"))
        lock = ProcessLock(path)
        try:
            if not lock.acquire():
                return False
        except OSError:
            return False
        lock.release()
        self._remove(path)
        return True

    def _path(self, run_id: int) -> Path:
        return self._folder / f"{run_id}.{self._environment}.lock"

    @staticmethod
    def _remove(path: Path) -> None:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)

import signal
import threading
from pathlib import Path
from types import TracebackType
from typing import Self


class StopRequestWatcher:
    """Enquanto ativo, para o programa como um Ctrl+C quando o arquivo de pedido de parada aparece.

    É como a interface no navegador pede para parar uma busca no Windows: um sinal (CTRL_BREAK) derrubaria
    também o driver do Playwright, e o Firefox não fecharia direito. O Ctrl+C já é tratado pela busca e pelo
    envio, que registram a execução como interrompida e fecham o navegador. O SIGINT passa pelo tratador do
    Python como um Ctrl+C de verdade, então acorda também as esperas (time.sleep) entre uma vaga e outra.

    Um pedido que já existia ao começar é sobra de outra execução e é descartado (`discard_stale`), menos quando
    o programa foi aberto pela interface: ela apaga as sobras antes de abrir, e um Parar apertado enquanto o
    programa ainda carrega não pode se perder.
    """

    def __init__(self, flag: Path, poll_seconds: float = 0.3, discard_stale: bool = True) -> None:
        self._flag = flag
        self._discard_stale = discard_stale
        self._poll_seconds = poll_seconds
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="pedido-de-parada", daemon=True)

    def __enter__(self) -> Self:
        if self._discard_stale:
            self._flag.unlink(missing_ok=True)
        self._thread.start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self._done.set()
        self._thread.join()
        self._flag.unlink(missing_ok=True)

    def _watch(self) -> None:
        while not self._done.wait(self._poll_seconds):
            if self._flag.exists():
                self._flag.unlink(missing_ok=True)
                self._interrupt_main_thread()
                return

    @staticmethod
    def _interrupt_main_thread() -> None:
        """No Linux o sinal vai para a thread principal, a única que o Python acorda no meio de uma espera
        (raise_signal entregaria à própria vigia). O Windows não tem pthread_kill, mas lá o raise_signal já
        acorda a thread principal."""
        if hasattr(signal, "pthread_kill"):
            signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
        else:
            signal.raise_signal(signal.SIGINT)

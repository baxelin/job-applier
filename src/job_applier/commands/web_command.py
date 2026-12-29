import sys
import time
import webbrowser
from collections.abc import Callable

from job_applier.web.open_panel import OpenPanel
from job_applier.web.server import LocalWebServer


class WebCommand:
    """Sobe a interface no navegador e a abre; fica no ar até o terminal ser fechado (ou Ctrl+C).

    Se a pasta já tem um painel aberto, só mostra a página dele. Ao encerrar, pede para parar o comando que a
    interface estiver rodando (`on_close`); quem abrir o programa nesse meio-tempo espera a vez.
    """

    _WAIT_SECONDS = 0.25
    _MAX_WAITS = 35

    def __init__(
        self,
        server_factory: Callable[[], LocalWebServer],
        panel: OpenPanel,
        open_browser: Callable[[str], object] = webbrowser.open,
        on_close: Callable[[], None] = lambda: None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._server_factory = server_factory
        self._panel = panel
        self._open_browser = open_browser
        self._on_close = on_close
        self._sleep = sleep

    def run(self) -> int:
        for wait in range(self._MAX_WAITS):
            if self._panel.claim():
                return self._start()
            if wait == 1:
                print("Outro painel desta pasta está abrindo ou fechando. Aguarde alguns segundos...")
            self._sleep(self._WAIT_SECONDS)
            if url := self._panel.address():
                return self._show(url)
        print(
            "Outro painel desta pasta não terminou de abrir ou de fechar. Feche a outra janela e tente de novo.",
            file=sys.stderr,
        )
        return 1

    def _show(self, url: str) -> int:
        print(f"O painel já está aberto em {url}\nMostrando a página dele no navegador.")
        self._open_browser(url)
        return 0

    def _start(self) -> int:
        try:
            server = self._server_factory()
        except OSError as error:
            self._panel.release()
            print(f"Não consegui usar esta porta: {error}\nEscolha outra em --porta.", file=sys.stderr)
            return 1
        return self._serve(server)

    def _serve(self, server: LocalWebServer) -> int:
        self._panel.publish(server.url)
        print(f"Interface no ar em {server.url}\nPara encerrar, feche esta janela ou aperte Ctrl+C.")
        self._open_browser(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Interface encerrada.")
        finally:
            self._panel.withdraw()
            server.shutdown()
            self._on_close()
            self._panel.release()
        return 0

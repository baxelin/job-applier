import webbrowser
from collections.abc import Callable

from job_applier.web.server import LocalWebServer


class WebCommand:
    """Sobe a interface no navegador e a abre; fica no ar até o terminal ser fechado (ou Ctrl+C).

    Ao encerrar, pede para parar o comando que a interface estiver rodando (`on_close`).
    """

    def __init__(
        self,
        server: LocalWebServer,
        open_browser: Callable[[str], object] = webbrowser.open,
        on_close: Callable[[], None] = lambda: None,
    ) -> None:
        self._server = server
        self._open_browser = open_browser
        self._on_close = on_close

    def run(self) -> int:
        print(f"Interface no ar em {self._server.url}\nPara encerrar, feche esta janela ou aperte Ctrl+C.")
        self._open_browser(self._server.url)
        try:
            self._server.serve_forever()
        except KeyboardInterrupt:
            print("Interface encerrada.")
        finally:
            self._server.shutdown()
            self._on_close()
        return 0

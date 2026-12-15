import webbrowser
from collections.abc import Callable

from job_applier.web.server import LocalWebServer


class WebCommand:
    """Sobe a interface no navegador e a abre; fica no ar até o terminal ser fechado (ou Ctrl+C)."""

    def __init__(self, server: LocalWebServer, open_browser: Callable[[str], object] = webbrowser.open) -> None:
        self._server = server
        self._open_browser = open_browser

    def run(self) -> int:
        print(f"Interface no ar em {self._server.url}\nPara encerrar, feche esta janela ou aperte Ctrl+C.")
        self._open_browser(self._server.url)
        try:
            self._server.serve_forever()
        except KeyboardInterrupt:
            print("Interface encerrada.")
        finally:
            self._server.shutdown()
        return 0

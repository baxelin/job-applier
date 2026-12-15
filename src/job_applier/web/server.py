import logging
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from job_applier.web.http import Request, Response

logger = logging.getLogger(__name__)

App = Callable[[Request], Response]


class LocalOriginGuard:
    """Só aceita pedidos feitos à própria máquina, pela própria interface.

    O Host barra páginas de fora que apontam um domínio para 127.0.0.1 (DNS rebinding); o Origin dos formulários
    barra um site aberto em outra aba que tente enviar um formulário para a interface.
    """

    def __init__(self, port: int) -> None:
        self._hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def allows(self, method: str, host: str | None, origin: str | None) -> bool:
        if host not in self._hosts:
            return False
        if method == "POST" and origin is not None:
            return urlsplit(origin).netloc in self._hosts
        return True


class LocalWebServer:
    """Servidor HTTP da interface, só em 127.0.0.1 (nada fica acessível pela rede)."""

    HOST = "127.0.0.1"

    def __init__(self, app: App, port: int) -> None:
        self._server = ThreadingHTTPServer((self.HOST, port), BaseHTTPRequestHandler)
        bound_port = self._server.server_address[1]
        self._server.RequestHandlerClass = self._handler_class(app, LocalOriginGuard(bound_port))

    @property
    def url(self) -> str:
        return f"http://{self.HOST}:{self._server.server_address[1]}/"

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def shutdown(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    @staticmethod
    def _handler_class(app: App, guard: LocalOriginGuard) -> type[BaseHTTPRequestHandler]:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (nome exigido pelo http.server)
                self._respond("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._respond("POST")

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                logger.debug(format, *args)

            def _respond(self, method: str) -> None:
                body = self._body()
                if not guard.allows(method, self.headers.get("Host"), self.headers.get("Origin")):
                    self._send(Response.forbidden())
                    return
                parts = urlsplit(self.path)
                request = Request(
                    method=method,
                    path=parts.path,
                    query=dict(parse_qsl(parts.query)),
                    form=dict(parse_qsl(body)) if method == "POST" else {},
                )
                try:
                    response = app(request)
                except Exception:
                    logger.exception("Erro na interface ao responder %s %s", method, parts.path)
                    response = Response.html("<h1>Erro inesperado</h1><p>Veja o log em data/logs.</p>", status=500)
                self._send(response)

            def _body(self) -> str:
                length = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(length).decode("utf-8")

            def _send(self, response: Response) -> None:
                self.send_response(response.status)
                self.send_header("Content-Type", response.content_type)
                self.send_header("Content-Length", str(len(response.body)))
                self.send_header("Cache-Control", "no-store")
                for name, value in response.headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(response.body)

        return Handler

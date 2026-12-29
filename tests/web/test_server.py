import threading
import urllib.error
import urllib.request
from urllib.parse import urlencode

import pytest

from job_applier.web.http import Request, Response
from job_applier.web.server import LocalOriginGuard, LocalWebServer


def echo(request: Request) -> Response:
    if request.path == "/falha":
        raise RuntimeError("quebrou")
    return Response.html(f"{request.method} {request.path} {dict(request.query)} {dict(request.form)}")


@pytest.fixture
def server():
    server = LocalWebServer(echo, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()


def fetch(url: str, data: dict | None = None, headers: dict | None = None) -> tuple[int, str]:
    body = urlencode(data).encode() if data is not None else None
    request = urllib.request.Request(url, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


class TestLocalWebServer:
    def test_answers_pages_and_forms(self, server):
        assert fetch(f"{server.url}pagina?a=1") == (200, "GET /pagina {'a': '1'} {}")
        assert fetch(f"{server.url}form", {"resposta": "Sim, ç"}) == (200, "POST /form {} {'resposta': 'Sim, ç'}")

    def test_refuses_forms_sent_by_another_site(self, server):
        status, _ = fetch(f"{server.url}form", {"x": "1"}, {"Origin": "https://site-malicioso.example"})

        assert status == 403

    def test_turns_errors_into_a_page(self, server):
        status, body = fetch(f"{server.url}falha")

        assert status == 500 and "Erro inesperado" in body


    def test_never_shares_the_port_with_another_server(self, server):
        """No Windows, SO_REUSEADDR deixava dois servidores na mesma porta."""
        with pytest.raises(OSError):
            LocalWebServer(echo, port=server.port)

    def test_uses_another_port_when_the_default_is_busy(self, server, monkeypatch):
        monkeypatch.setattr(LocalWebServer, "DEFAULT_PORT", server.port)

        other = LocalWebServer.on_available_port(echo)
        other_port = other.port
        other.close()

        assert other_port != server.port and other.HOST == "127.0.0.1"

    def test_a_port_chosen_by_the_user_is_never_changed(self, server):
        with pytest.raises(OSError):
            LocalWebServer.on_available_port(echo, server.port)


class TestLocalOriginGuard:
    def test_accepts_only_the_local_host(self):
        guard = LocalOriginGuard(8765)

        assert guard.allows("GET", "127.0.0.1:8765", None)
        assert guard.allows("GET", "localhost:8765", None)
        assert not guard.allows("GET", "rebinding.example:8765", None)

    def test_checks_the_origin_of_forms(self):
        guard = LocalOriginGuard(8765)

        assert guard.allows("POST", "127.0.0.1:8765", "http://127.0.0.1:8765")
        assert not guard.allows("POST", "127.0.0.1:8765", "https://site.example")

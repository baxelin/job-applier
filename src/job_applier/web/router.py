from collections.abc import Callable

from job_applier.web.http import Request, Response

Handler = Callable[[Request], Response]


class Router:
    """Liga método + caminho a quem responde."""

    def __init__(self) -> None:
        self._routes: dict[tuple[str, str], Handler] = {}

    def get(self, path: str, handler: Handler) -> None:
        self._routes[("GET", path)] = handler

    def post(self, path: str, handler: Handler) -> None:
        self._routes[("POST", path)] = handler

    def dispatch(self, request: Request) -> Response:
        handler = self._routes.get((request.method, request.path))
        return handler(request) if handler else Response.not_found()

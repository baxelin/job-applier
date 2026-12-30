import json
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: Mapping[str, str] = field(default_factory=dict)
    form: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Response:
    status: int = 200
    body: bytes = b""
    content_type: str = "text/html; charset=utf-8"
    headers: tuple[tuple[str, str], ...] = ()

    @classmethod
    def html(cls, text: str, status: int = 200) -> "Response":
        return cls(status=status, body=text.encode("utf-8"))

    @classmethod
    def text(cls, text: str, content_type: str, status: int = 200) -> "Response":
        return cls(status=status, body=text.encode("utf-8"), content_type=content_type)

    @classmethod
    def json(cls, data: object) -> "Response":
        return cls.text(json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    @classmethod
    def pdf(cls, content: bytes, file_name: str, inline: bool = False) -> "Response":
        disposition = f'{"inline" if inline else "attachment"}; filename="{file_name}"'
        return cls(body=content, content_type="application/pdf", headers=(("Content-Disposition", disposition),))

    @classmethod
    def redirect(cls, location: str) -> "Response":
        return cls(status=303, headers=(("Location", location),))

    @classmethod
    def not_found(cls) -> "Response":
        return cls.html("<h1>Página não encontrada</h1>", status=404)

    @classmethod
    def forbidden(cls) -> "Response":
        return cls.html("<h1>Acesso negado</h1>", status=403)

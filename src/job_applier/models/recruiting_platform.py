from enum import StrEnum
from urllib.parse import urlsplit


class RecruitingPlatform(StrEnum):
    """Plataforma de recrutamento preferida do usuário, reconhecida pelo endereço do link de candidatura.

    Cada empresa tem um subdomínio próprio (empresa.gupy.io, empresa.inhire.app), então
    vale o final do domínio.
    """

    GUPY = "Gupy"
    INHIRE = "InHire"

    @property
    def domain(self) -> str:
        return _DOMAINS[self]

    @classmethod
    def of(cls, url: str | None) -> "RecruitingPlatform | None":
        host = (urlsplit(url).hostname or "") if url else ""
        return next(
            (platform for platform in cls if host == platform.domain or host.endswith(f".{platform.domain}")),
            None,
        )


_DOMAINS = {
    RecruitingPlatform.GUPY: "gupy.io",
    RecruitingPlatform.INHIRE: "inhire.app",
}

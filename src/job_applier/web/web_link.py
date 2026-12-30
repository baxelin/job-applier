from urllib.parse import urlsplit


class WebLink:
    """Links que vieram da internet: só http e https podem ser clicados (nunca javascript:, data: ou file:)."""

    _SCHEMES = ("http", "https")

    @classmethod
    def safe(cls, url: str | None) -> str | None:
        try:
            parts = urlsplit(url or "")
            is_web = parts.scheme in cls._SCHEMES and bool(parts.hostname)
        except ValueError:
            return None
        return url if is_web else None

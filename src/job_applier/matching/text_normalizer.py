import unicodedata


class TextNormalizer:
    """Deixa textos comparáveis: minúsculas e sem acentos ("Integração" -> "integracao")."""

    @staticmethod
    def normalize(text: str) -> str:
        decomposed = unicodedata.normalize("NFKD", text.casefold())
        return "".join(character for character in decomposed if not unicodedata.combining(character))

    @classmethod
    def normalize_aligned(cls, text: str) -> str:
        """Como normalize, mas com o mesmo tamanho do original, para uma posição valer nos dois textos."""
        if text.isascii():
            return text.lower()
        return "".join(cls.normalize(character)[:1] or " " for character in text)

from collections.abc import Sequence


class PendingQuestionNotes:
    """A observação da vaga que travou em perguntas: escrita ao registrar a tentativa e lida nas pendências antigas."""

    ATTEMPT_LABEL = "[Última tentativa]"
    _PREFIX = "Sem resposta para: "
    _SEPARATOR = " | "

    @classmethod
    def write(cls, questions: Sequence[str]) -> str:
        return cls._PREFIX + cls._SEPARATOR.join(questions)

    @classmethod
    def read(cls, notes: str | None) -> list[str]:
        """As perguntas, sem a anotação da última tentativa; vazio quando a observação é outra."""
        text = (notes or "").partition(cls.ATTEMPT_LABEL)[0].strip()
        if not text.startswith(cls._PREFIX):
            return []
        return text.removeprefix(cls._PREFIX).split(cls._SEPARATOR)

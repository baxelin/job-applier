from job_applier.matching.text_normalizer import TextNormalizer


class QuestionKey:
    """Forma comparável de uma pergunta inteira: espaços únicos, minúsculas e sem a pontuação do fim.

    A resposta cujo padrão é a pergunta inteira (gravada pela tela de perguntas pendentes) é uma resposta direta
    àquela pergunta.
    """

    _ENDING = " ?:.*!"

    @classmethod
    def readable(cls, question: str) -> str:
        """Com acentos, para gravar como padrão no respostas.json."""
        return " ".join(question.split()).casefold().rstrip(cls._ENDING)

    @staticmethod
    def recorded(question: str) -> str:
        """A chave das perguntas guardadas no banco: sem acentos, mas com a pontuação do fim."""
        return TextNormalizer.normalize(" ".join(question.split()))

    @classmethod
    def of(cls, question: str) -> str:
        """Sem acentos, para comparar."""
        return TextNormalizer.normalize(cls.readable(question))

import re
from collections.abc import Collection, Sequence

from job_applier.answering.question_key import QuestionKey
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.answer_book import Answer
from job_applier.models.base import LocalizedText


class DirectAnswer:
    """Resposta dada pela pessoa a uma pergunta inteira, na tela de perguntas pendentes do painel.

    O único padrão é a própria pergunta e o id é derivado dela. As respostas geradas pela entrevista têm vários
    padrões curtos, então as duas se distinguem sem nenhuma marca no arquivo: vale também para o que já foi gravado.
    """

    _ID_LENGTH = 60
    _DEFAULT_ID = "pergunta"

    @classmethod
    def create(cls, question: str, answer: str, taken_ids: Collection[str]) -> Answer:
        """A resposta já está no idioma da pergunta, então o mesmo texto vale em português e em inglês."""
        return Answer(
            id=cls._unique_id(question, taken_ids),
            patterns=[QuestionKey.readable(question)],
            answer=LocalizedText(pt=answer, en=answer),
        )

    @classmethod
    def is_direct(cls, answer: Answer) -> bool:
        if len(answer.patterns) != 1 or answer.answer is None:
            return False
        return re.fullmatch(rf"{cls._base_id(answer.patterns[0])}(-\d+)?", answer.id) is not None

    @classmethod
    def has_single_text(cls, answer: Answer) -> bool:
        """Um texto só para os dois idiomas. A v0.1.0 gravava apenas o português."""
        return cls.is_direct(answer) and answer.answer.en in (None, answer.answer.pt)

    @staticmethod
    def given_to(question: str, answers: Sequence[Answer]) -> Answer | None:
        """A resposta com um padrão igual à pergunta inteira; vale a última, como no preenchimento dos formulários."""
        key = QuestionKey.of(question)
        return next(
            (answer for answer in reversed(answers) if key in map(QuestionKey.of, answer.patterns)), None
        )

    @classmethod
    def without_question(cls, question: str, answers: Sequence[Answer]) -> list[Answer]:
        """Tira todas as respostas do painel à pergunta, para uma antiga não voltar a valer."""
        key = QuestionKey.of(question)
        return [
            answer for answer in answers
            if not (cls.is_direct(answer) and QuestionKey.of(answer.patterns[0]) == key)
        ]

    @classmethod
    def with_free_id(cls, answer: Answer, taken_ids: Collection[str]) -> Answer:
        """A mesma resposta, com outro id se o dela já estiver em uso."""
        if answer.id not in taken_ids:
            return answer
        return answer.model_copy(update={"id": cls._unique_id(answer.patterns[0], taken_ids)})

    @classmethod
    def _unique_id(cls, question: str, taken_ids: Collection[str]) -> str:
        base = cls._base_id(question)
        candidate, number = base, 2
        while candidate in taken_ids:
            candidate, number = f"{base}-{number}", number + 1
        return candidate

    @classmethod
    def _base_id(cls, question: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", TextNormalizer.normalize(question)).strip("-")
        return slug[: cls._ID_LENGTH].strip("-") or cls._DEFAULT_ID

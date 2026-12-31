from collections.abc import Sequence

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.answer_book import Answer, AnswerBook


class AnswerList:
    """As respostas gravadas que combinam com a busca, separadas pelo que a pessoa pode fazer com elas."""

    def __init__(self, book: AnswerBook, text: str = "") -> None:
        self.text = text
        found = [answer for answer in book.answers if self._matches(answer)]
        self.from_panel = [answer for answer in reversed(found) if self._is_the_one_in_use(answer, book.answers)]
        self.ready = [answer for answer in found if answer.answer and not DirectAnswer.is_direct(answer)]
        self.silent = [answer for answer in found if answer.answer is None]
        self.salary = book.salary
        self.skill_years = book.skill_years

    @property
    def is_empty(self) -> bool:
        return not (self.from_panel or self.ready or self.silent)

    @staticmethod
    def _is_the_one_in_use(answer: Answer, answers: Sequence[Answer]) -> bool:
        """Pergunta respondida duas vezes por uma versão antiga: aparece só a última, que é a que vale."""
        if not DirectAnswer.is_direct(answer):
            return False
        same = [item for item in answers if item not in DirectAnswer.without_question(answer.patterns[0], answers)]
        return same[-1].id == answer.id

    def _matches(self, answer: Answer) -> bool:
        texts = [*answer.patterns]
        if answer.answer:
            texts += [answer.answer.pt, answer.answer.en or ""]
        searched = TextNormalizer.normalize(self.text.strip())
        return any(searched in TextNormalizer.normalize(text) for text in texts)

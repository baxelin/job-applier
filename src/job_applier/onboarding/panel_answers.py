import logging

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_key import QuestionKey
from job_applier.answering.question_probe import QuestionProbe
from job_applier.models.answer_book import Answer, AnswerBook
from job_applier.models.glossary import Glossary
from job_applier.models.resume import Resume

logger = logging.getLogger(__name__)


class PanelAnswerKeeper:
    """Leva para as respostas de uma entrevista nova as que a pessoa deu no painel (DirectAnswer).

    A resposta do painel vence qualquer regra geral, então a que ficou velha esconderia o dado novo: sai a que fala
    de algo que a entrevista responde e cuja resposta mudou ("pretensão salarial", com um salário novo). Se a
    entrevista diz o mesmo que antes, ou não sabe responder, a do painel fica.
    """

    def __init__(self, glossary: Glossary) -> None:
        self._glossary = glossary

    def merge(self, old_book: AnswerBook, old_resume: Resume, new_book: AnswerBook, new_resume: Resume) -> AnswerBook:
        given = self._latest_by_question(old_book)
        if not given:
            return new_book
        from_interview = [answer for answer in old_book.answers if not DirectAnswer.is_direct(answer)]
        before = self._probe(self._with_answers(old_book, from_interview), old_resume)
        now = self._probe(new_book, new_resume)

        answers = list(new_book.answers)
        for answer in given:
            question = answer.patterns[0]
            if self._changed(before.ask(question), now.ask(question)):
                logger.info('A entrevista nova substitui a resposta do painel para "%s".', question)
                continue
            answers.append(DirectAnswer.with_free_id(answer, {item.id for item in answers}))
        return self._with_answers(new_book, answers)

    def _probe(self, book: AnswerBook, resume: Resume) -> QuestionProbe:
        return QuestionProbe(FormAnswerer(book, resume, self._glossary))

    @staticmethod
    def _latest_by_question(book: AnswerBook) -> list[Answer]:
        """Pergunta respondida mais de uma vez: vale a última, como no preenchimento dos formulários."""
        return list(
            {QuestionKey.of(answer.patterns[0]): answer for answer in book.answers if DirectAnswer.is_direct(answer)}
            .values()
        )

    @staticmethod
    def _changed(before: tuple[str | None, ...], now: tuple[str | None, ...]) -> bool:
        return any(new is not None and new != old for old, new in zip(before, now, strict=True))

    @staticmethod
    def _with_answers(book: AnswerBook, answers: list[Answer]) -> AnswerBook:
        """Cria de novo, em vez de copiar, para o modelo conferir os ids."""
        return AnswerBook(**{**dict(book), "answers": answers})

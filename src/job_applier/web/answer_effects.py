from collections.abc import Callable
from dataclasses import dataclass

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_probe import QuestionProbe
from job_applier.config.json_model_loader import DataFileError
from job_applier.matching.language_detector import LanguageDetector
from job_applier.models.answer_book import AnswerBook
from job_applier.models.blocking_question import BlockingQuestion
from job_applier.models.job_application import JobApplication, UnknownQuestion
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.pending_jobs import PendingJobs


@dataclass(frozen=True)
class AnswerEffect:
    """waiting_again = vagas que tinham resposta e voltam a esperar; replies = o que o robô passa a responder."""

    waiting_again: tuple[JobApplication, ...]
    replies: tuple[str, ...]


class AnswerEffects:
    """O que uma mudança nas respostas causa, calculado pelas regras que preenchem os formulários. Só lê."""

    def __init__(
        self,
        applications: ApplicationRepository,
        pending_jobs: PendingJobs,
        answerer_for: Callable[[AnswerBook], FormAnswerer],
    ) -> None:
        self._applications = applications
        self._pending_jobs = pending_jobs
        self._answerer_for = answerer_for
        self._languages = LanguageDetector()

    def waiting_again(self, before: AnswerBook, after: AnswerBook) -> tuple[JobApplication, ...]:
        """Vazio também quando os dados base estão inválidos: aí nenhuma vaga está pronta para ser repetida."""
        jobs = self._applications.list_all()
        try:
            ready, still_ready = (
                {job.id for job in self._pending_jobs.using(self._answerer_for(book)).with_answers_checked(jobs)
                 if job.can_be_retried}
                for book in (before, after)
            )
        except DataFileError:
            return ()
        return tuple(job for job in jobs if job.id in ready - still_ready)

    def of(
        self, before: AnswerBook, after: AnswerBook, question: str, field: UnknownQuestion | None
    ) -> AnswerEffect:
        return AnswerEffect(self.waiting_again(before, after), self._replies(after, question, field))

    def _replies(self, book: AnswerBook, question: str, field: UnknownQuestion | None) -> tuple[str, ...]:
        try:
            probe = QuestionProbe(self._answerer_for(book))
        except DataFileError:
            return ()
        locale = self._languages.detect(question)
        if field is None or field.field_kind is None:
            return tuple(dict.fromkeys(filter(None, probe.ask(question, locale))))
        seen = BlockingQuestion(
            question=field.question, field_kind=field.field_kind, options=field.options, max_length=field.max_length
        )
        reply = probe.reply(seen.to_field(), locale)
        return (reply,) if reply else ()

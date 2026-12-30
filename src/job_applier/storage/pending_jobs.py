import logging
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_key import QuestionKey
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.blocking_question import BlockingQuestion
from job_applier.models.job_application import ApplicationStatus, JobApplication, UnknownQuestion
from job_applier.storage.blocking_question_repository import BlockingQuestionRepository

logger = logging.getLogger(__name__)


class RetryScope(StrEnum):
    """Quais vagas pendentes de pergunta voltam para a fila."""

    NONE = "nenhuma"
    ANSWERED = "respondidas"
    ALL = "todas"


class PendingJobs:
    """Quais vagas pendentes de pergunta já podem ser tentadas de novo: as que têm resposta para todas as perguntas
    da última tentativa, pelas mesmas regras que preenchem o formulário.

    Quando não dá para saber, a vaga espera. Nas pendências antigas, a que faltam detalhes do campo, só conta a
    resposta dada à pergunta inteira: se ela não servir, a nova tentativa grava o campo completo. O formulário pode
    ter outra pergunta numa tela seguinte, então a nova tentativa ainda pode travar.
    """

    def __init__(self, questions: BlockingQuestionRepository, load_answerer: Callable[[], FormAnswerer]) -> None:
        self._questions = questions
        self._load_answerer = load_answerer

    def with_answers_checked(self, jobs: Sequence[JobApplication]) -> list[JobApplication]:
        """As mesmas vagas, com can_be_retried preenchido."""
        answered = self._answered_ids(jobs)
        return [
            job.model_copy(update={"can_be_retried": True}) if job.id in answered and self._has_queue(job) else job
            for job in jobs
        ]

    def without_unanswered(self, jobs: Sequence[JobApplication]) -> list[JobApplication]:
        """A fila sem as vagas que travariam de novo na mesma pergunta."""
        answered = self._answered_ids(jobs)
        kept = [
            job for job in jobs
            if job.status is not ApplicationStatus.UNKNOWN_QUESTION_PENDING or job.id in answered
        ]
        if left_out := len(jobs) - len(kept):
            logger.info("Vagas que ainda esperam a sua resposta e ficaram de fora: %d.", left_out)
        return kept

    def open_questions(
        self, questions: Sequence[UnknownQuestion], jobs: Sequence[JobApplication]
    ) -> tuple[UnknownQuestion, ...]:
        """As perguntas que ainda travam alguma vaga, com o menor limite de caracteres entre elas."""
        limits: dict[str, list[int]] = {}
        for blocking in self._questions.of_pending(jobs).values():
            for item in blocking:
                lengths = limits.setdefault(QuestionKey.recorded(item.question), [])
                if item.max_length is not None:
                    lengths.append(item.max_length)
        return tuple(
            question.model_copy(update={"max_length": min(limits.get(key) or [None])})
            for question in questions
            if (key := QuestionKey.recorded(question.question)) in limits or question.blocks_a_job
        )

    def _answered_ids(self, jobs: Sequence[JobApplication]) -> frozenset[int]:
        blocking = self._questions.of_pending(jobs)
        if not blocking:
            return frozenset()
        try:
            answerer = self._load_answerer()
        except DataFileError:
            return frozenset()
        return frozenset(job.id for job in jobs if self._is_answered(job, blocking, answerer))

    @classmethod
    def _is_answered(
        cls, job: JobApplication, blocking: Mapping[int, tuple[BlockingQuestion, ...]], answerer: FormAnswerer
    ) -> bool:
        questions = blocking.get(job.id, ())
        return bool(questions) and all(cls._has_answer(question, job, answerer) for question in questions)

    @staticmethod
    def _has_answer(question: BlockingQuestion, job: JobApplication, answerer: FormAnswerer) -> bool:
        if question.is_missing_details:
            return answerer.has_direct_answer(question.question)
        return answerer.answer(question.to_field(), job) is not None

    @staticmethod
    def _has_queue(job: JobApplication) -> bool:
        return job.may_be_sent_by_the_robot or (job.is_on_inhire and job.resume_path is not None)

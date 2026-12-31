import logging
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_key import QuestionKey
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.base import Locale
from job_applier.models.blocking_question import BlockingQuestion
from job_applier.models.job_application import ApplicationStatus, JobApplication, UnknownQuestion
from job_applier.storage.blocking_question_repository import BlockingQuestionRepository

logger = logging.getLogger(__name__)

BlockedJob = tuple[JobApplication, BlockingQuestion]


class RetryScope(StrEnum):
    """Quais vagas pendentes de pergunta voltam para a fila."""

    NONE = "nenhuma"
    ANSWERED = "respondidas"
    ALL = "todas"


@dataclass(frozen=True)
class QuestionProgress:
    """waiting = esperam a resposta da pessoa; answered = já têm resposta e esperam a vaga ser tentada de novo."""

    waiting: tuple[UnknownQuestion, ...]
    answered: tuple[UnknownQuestion, ...]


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

    def question_progress(
        self, questions: Sequence[UnknownQuestion], jobs: Sequence[JobApplication]
    ) -> QuestionProgress:
        """As perguntas que travam alguma vaga, separadas pelo que falta.

        A pergunta só deixa de esperar a pessoa quando a resposta serve para todas as vagas que ela trava: assim,
        toda vaga à espera de resposta tem uma pergunta na lista.
        """
        blocked = self._jobs_by_question(jobs)
        answerer = self._available_answerer()
        waiting, answered = [], []
        for question in questions:
            found = blocked.get(QuestionKey.recorded(question.question), [])
            if not found and not question.blocks_a_job:
                continue
            replies = [self._reply(item, job, answerer) if answerer else None for job, item in found]
            is_answered = bool(replies) and None not in replies
            detailed = self._detailed(question, found, replies, answerer)
            (answered if is_answered else waiting).append(detailed)
        return QuestionProgress(tuple(waiting), tuple(answered))

    def using(self, answerer: FormAnswerer) -> "PendingJobs":
        """As mesmas vagas com outras respostas, para saber o efeito de uma mudança."""
        return PendingJobs(self._questions, lambda: answerer)

    def _jobs_by_question(self, jobs: Sequence[JobApplication]) -> Mapping[str, list[BlockedJob]]:
        by_id = {job.id: job for job in jobs}
        blocked: dict[str, list[BlockedJob]] = defaultdict(list)
        for job_id, items in self._questions.of_pending(jobs).items():
            for item in items:
                blocked[QuestionKey.recorded(item.question)].append((by_id[job_id], item))
        return blocked

    @classmethod
    def _detailed(
        cls, question: UnknownQuestion, found: Sequence[BlockedJob], replies: Sequence[str | None],
        answerer: FormAnswerer | None,
    ) -> UnknownQuestion:
        limits = [item.max_length for _, item in found if item.max_length is not None]
        direct = answerer.direct_answer(question.question) if answerer else None
        saved = direct.answer.pt if direct and direct.answer else None
        return question.model_copy(
            update={
                "max_length": min(limits, default=None),
                "reply": saved or next(filter(None, replies), None),
                "answer_id": direct.id if direct else None,
                "answer_version": direct.version if direct else "",
                "misfits": cls._misfits(question, found, replies, answerer) if saved else (),
            }
        )

    @staticmethod
    def _misfits(
        question: UnknownQuestion, found: Sequence[BlockedJob], replies: Sequence[str | None], answerer: FormAnswerer
    ) -> tuple[str, ...]:
        if not found:
            return (f"{question.last_company}: o registro da vaga é antigo, e não dá para conferir a resposta",)
        return tuple(
            f"{job.company}: {item.why_unfit(answerer.direct_text(item.question, Locale(job.locale)))}"
            for (job, item), reply in zip(found, replies, strict=True)
            if reply is None
        )

    def _available_answerer(self) -> FormAnswerer | None:
        try:
            return self._load_answerer()
        except DataFileError:
            return None

    def _answered_ids(self, jobs: Sequence[JobApplication]) -> frozenset[int]:
        blocking = self._questions.of_pending(jobs)
        if not blocking:
            return frozenset()
        answerer = self._available_answerer()
        if answerer is None:
            return frozenset()
        return frozenset(job.id for job in jobs if self._is_answered(job, blocking, answerer))

    @classmethod
    def _is_answered(
        cls, job: JobApplication, blocking: Mapping[int, tuple[BlockingQuestion, ...]], answerer: FormAnswerer
    ) -> bool:
        questions = blocking.get(job.id, ())
        return bool(questions) and all(cls._reply(question, job, answerer) is not None for question in questions)

    @staticmethod
    def _reply(question: BlockingQuestion, job: JobApplication, answerer: FormAnswerer) -> str | None:
        if question.is_missing_details:
            return answerer.direct_text(question.question, Locale(job.locale))
        answer = answerer.answer(question.to_field(), job)
        return answer.text if answer else None

    @staticmethod
    def _has_queue(job: JobApplication) -> bool:
        return job.may_be_sent_by_the_robot or (job.is_on_inhire and job.resume_path is not None)

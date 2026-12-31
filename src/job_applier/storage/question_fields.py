from job_applier.answering.question_key import QuestionKey
from job_applier.models.job_application import UnknownQuestion
from job_applier.storage.blocking_question_repository import BlockingQuestionRepository
from job_applier.storage.unknown_question_repository import UnknownQuestionRepository


class QuestionFields:
    """O campo de formulário em que uma pergunta já apareceu, mesmo que ela não trave mais nenhuma vaga."""

    def __init__(self, questions: UnknownQuestionRepository, blocking: BlockingQuestionRepository) -> None:
        self._questions = questions
        self._blocking = blocking

    def of(self, question: str) -> UnknownQuestion | None:
        """O da última vez em que apareceu, com o menor limite de caracteres; None quando nunca foi registrada."""
        key = QuestionKey.of(question)
        seen = [item for item in self._questions.list_all() if QuestionKey.of(item.question) == key]
        if not seen:
            return None
        latest = max(seen, key=lambda item: item.last_seen_at)
        return latest.model_copy(update={"max_length": self._blocking.max_lengths().get(key)})

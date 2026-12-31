from datetime import datetime

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.models.base import Locale
from job_applier.models.form_field import FieldKind, FieldOption, FormField
from job_applier.models.job_application import JobApplication


class QuestionProbe:
    """O que o robô responderia a uma pergunta fora de uma vaga de verdade."""

    _YES_OR_NO = (FieldOption(label="Sim", control="sim"), FieldOption(label="Não", control="nao"))
    _ANY_JOB = JobApplication(
        job_key="pergunta",
        company="Nenhuma empresa",
        title="Nenhuma vaga",
        locale=Locale.PT,
        focus="nenhum",
        is_unwanted_role=False,
        fit_percentage=0,
        created_at=datetime.min,
        updated_at=datetime.min,
    )

    def __init__(self, answerer: FormAnswerer) -> None:
        self._answerer = answerer

    def ask(self, question: str, locale: Locale = Locale.PT) -> tuple[str | None, ...]:
        """Sem saber o tipo do campo, a pergunta é feita dos dois jeitos: como texto livre e como sim ou não."""
        fields = (
            FormField(kind=FieldKind.TEXT, question=question),
            FormField(kind=FieldKind.RADIO, question=question, options=self._YES_OR_NO),
        )
        return tuple(self.reply(field, locale) for field in fields)

    def reply(self, field: FormField, locale: Locale) -> str | None:
        answer = self._answerer.answer(field, self._ANY_JOB.model_copy(update={"locale": locale}))
        return answer.text if answer else None

from job_applier.models.base import NonEmptyText, StrictModel
from job_applier.models.form_field import FieldKind, FieldOption, FormField


class BlockingQuestion(StrictModel):
    """Pergunta que travou uma vaga na última tentativa, com o que se sabe do campo.

    is_complete = o campo foi guardado inteiro. As pendências antigas não têm o limite de caracteres, e as mais
    antigas não têm nem o tipo.
    """

    question: NonEmptyText
    field_kind: FieldKind | None = None
    options: tuple[str, ...] = ()
    max_length: int | None = None
    is_complete: bool = True

    @property
    def is_missing_details(self) -> bool:
        """Falta algo que decide se a resposta serve: o tipo ou, num campo de texto, o limite de caracteres."""
        return not self.is_complete and self.field_kind in (None, FieldKind.TEXT, FieldKind.LONG_TEXT)

    def why_unfit(self, text: str) -> str:
        """Por que o campo não aceita uma resposta gravada, para a pessoa saber o que mudar."""
        kind = self.field_kind or FieldKind.TEXT
        if not kind.is_answerable:
            return "o robô não preenche este tipo de campo"
        if not kind.accepts_text(text):
            return "o campo só aceita número"
        if kind in FieldKind.choices():
            return f"nenhuma das opções corresponde à resposta: {', '.join(self.options)}"
        if self.max_length is not None and len(text) > self.max_length:
            return f"o campo aceita até {self.max_length} caracteres, e a resposta tem {len(text)}"
        return "a resposta não serve para o campo"

    def to_field(self) -> FormField:
        """O campo como estava no formulário; sem o tipo, vale como texto."""
        return FormField(
            kind=self.field_kind or FieldKind.TEXT,
            question=self.question,
            options=tuple(FieldOption(label=label, control=label) for label in self.options),
            max_length=self.max_length,
        )

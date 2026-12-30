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

    def to_field(self) -> FormField:
        """O campo como estava no formulário; sem o tipo, vale como texto."""
        return FormField(
            kind=self.field_kind or FieldKind.TEXT,
            question=self.question,
            options=tuple(FieldOption(label=label, control=label) for label in self.options),
            max_length=self.max_length,
        )

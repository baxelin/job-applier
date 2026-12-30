import re
from dataclasses import dataclass
from enum import Enum, auto

from bs4 import BeautifulSoup, NavigableString, Tag

from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.form_field import FieldKind, FieldOption, FormField


class FieldOwner(Enum):
    """Quem preenche o campo: os dados de contato do CV, as respostas de respostas.json ou a pessoa, na janela."""

    PROFILE = auto()
    ANSWERS = auto()
    PERSON = auto()


@dataclass(frozen=True)
class InHireField:
    """Um campo do formulário; name é o atributo do HTML, usado para achar o controle na página."""

    name: str
    field: FormField
    owner: FieldOwner


class InHireFormParser:
    """Lê o formulário de candidatura da página de uma vaga da InHire (layout de dez/2026).

    Nem todo rótulo está ligado ao campo pelo HTML (celular, CPF e opções não estão): nesses casos, a pergunta é o
    texto que vem logo antes do campo. O valor atual e o que está visível não aparecem no HTML comum, então
    InHireBrowser os grava em data-live-* numa cópia do formulário.

    Ficam para a pessoa: CPF, endereço, listas próprias do site (país, cidade) e diversidade. Caixas de seleção
    (consentimentos) e o arquivo do currículo nem entram na leitura.
    """

    _PROFILE_NAMES = frozenset({"name", "email", "phone", "linkedinUsername"})
    _PERSON_NAMES = frozenset({"country", "district", "cep", "address-display"})
    _PERSON_PREFIXES = ("document", "questionsDiversity")
    _PRESET_NAMES = frozenset({"phoneCountry"})
    _SKIPPED_TYPES = frozenset({"hidden", "file", "checkbox", "submit", "button"})
    _SALARY = "salaryExpectation"
    _CONTRACT_IN_SALARY = re.compile(r"\bcomo (.+)$")
    _KNOWN_CONTRACTS = frozenset({"clt", "pj"})
    _DROPDOWN_LABEL = "Dropdown select"

    def parse(self, html: str) -> tuple[InHireField, ...]:
        form = BeautifulSoup(html, "html.parser").find("form")
        if form is None:
            return ()
        fields: dict[str, InHireField] = {}
        for control in form.find_all(("input", "select", "textarea")):
            name = str(control.get("name") or control.get("id") or "")
            if name and name not in fields and self._is_readable(control, name):
                field = self._field(form, control, name)
                fields[name] = InHireField(name, field, self._owner(control, name, field))
        return tuple(fields.values())

    def _is_readable(self, control: Tag, name: str) -> bool:
        hidden = control.get("type") in self._SKIPPED_TYPES or control.get("data-live-visible") == "false"
        return not hidden and name not in self._PRESET_NAMES

    def _owner(self, control: Tag, name: str, field: FormField) -> FieldOwner:
        if name in self._PROFILE_NAMES:
            return FieldOwner.PROFILE
        if name in self._PERSON_NAMES or name.startswith(self._PERSON_PREFIXES) or control.has_attr("disabled"):
            return FieldOwner.PERSON
        if field.kind is FieldKind.TYPEAHEAD or self._is_salary_of_another_contract(name, field.question):
            return FieldOwner.PERSON
        return FieldOwner.ANSWERS

    def _is_salary_of_another_contract(self, name: str, question: str) -> bool:
        """A regra de pretensão só conhece CLT e PJ; "como cooperado" não pode receber o valor de CLT."""
        contract = self._CONTRACT_IN_SALARY.search(TextNormalizer.normalize(question)) if name == self._SALARY else None
        return contract is not None and contract.group(1) not in self._KNOWN_CONTRACTS

    def _field(self, form: Tag, control: Tag, name: str) -> FormField:
        is_radio = control.get("type") == "radio"
        question = self._question(form, control, is_radio)
        return FormField(
            kind=self._kind(control),
            question=question.rstrip("* ") or name,
            control=name,
            required=question.endswith("*"),
            value="" if is_radio or control.name == "select" else self._value(control),
            options=self._radio_options(form, name) if is_radio else self._select_options(control),
        )

    def _kind(self, control: Tag) -> FieldKind:
        if control.get("type") == "radio":
            return FieldKind.RADIO
        if control.name == "select":
            return FieldKind.SELECT
        if control.name == "textarea":
            return FieldKind.LONG_TEXT
        if self._dropdown_around(control):
            return FieldKind.TYPEAHEAD
        return FieldKind.NUMBER if control.get("type") == "number" else FieldKind.TEXT

    def _question(self, form: Tag, control: Tag, is_radio: bool) -> str:
        if is_radio:
            return self._text_before(form, control.find_parent(attrs={"role": "radiogroup"}) or control)
        label = form.find("label", attrs={"for": [control.get("id") or control.get("name")]})
        return self._text_of(label) if label else self._text_before(form, self._dropdown_around(control) or control)

    def _dropdown_around(self, control: Tag) -> Tag | None:
        """A lista própria do site mostra um texto de exemplo ("Selecione o país") que não é a pergunta."""
        return control.find_parent(attrs={"aria-label": self._DROPDOWN_LABEL})

    def _text_before(self, form: Tag, control: Tag) -> str:
        """Sobe a partir do campo até achar algum texto antes dele, sem sair do formulário."""
        current = control
        while current is not form and current.parent is not None:
            texts = [self._text_of(sibling) for sibling in reversed(list(current.previous_siblings))]
            if text := " ".join(filter(None, texts)):
                return text
            current = current.parent
        return ""

    def _radio_options(self, form: Tag, name: str) -> tuple[FieldOption, ...]:
        return tuple(
            FieldOption(
                label=self._text_of(radio.find_parent("label")) or str(radio.get("value")),
                control=str(radio.get("value")),
                selected=self._is_checked(radio),
            )
            for radio in form.find_all("input", attrs={"type": "radio", "name": name})
        )

    def _select_options(self, control: Tag) -> tuple[FieldOption, ...]:
        if control.name != "select":
            return ()
        current = self._value(control)
        return tuple(
            FieldOption(label=self._text_of(option), control=str(option["value"]), selected=option["value"] == current)
            for option in control.find_all("option")
            if option.get("value") and self._text_of(option)
        )

    @staticmethod
    def _is_checked(radio: Tag) -> bool:
        live = radio.get("data-live-checked")
        return radio.has_attr("checked") if live is None else live == "true"

    @staticmethod
    def _value(control: Tag) -> str:
        return str(control.get("data-live-value", control.get("value", "")))

    @staticmethod
    def _text_of(element: Tag | NavigableString | None) -> str:
        return " ".join(element.get_text(" ").split()) if element else ""

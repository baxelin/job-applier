from job_applier.inhire.form_parser import FieldOwner, InHireFormParser
from job_applier.models.form_field import FieldKind
from tests.inhire import pages

QUESTION = "Você tem disponibilidade para trabalhar no modelo presencial em São Paulo, São Paulo, Brasil?"


def parsed(*parts: str):
    return {item.name: item for item in InHireFormParser().parse(pages.job_page(*parts))}


class TestInHireFormParser:
    def test_reads_the_question_of_every_field_even_without_a_linked_label(self):
        fields = parsed(pages.BASIC, pages.CPF, pages.work_model(QUESTION), pages.CONTRACT_TYPE, pages.REFERRAL)

        questions = {name: item.field.question for name, item in fields.items()}
        assert questions == {
            "name": "Nome completo",
            "email": "Seu melhor email",
            "phone": "Celular com DDD",
            "linkedinUsername": "Linkedin",
            "document.value": "CPF",
            "workModel": QUESTION,
            "contractType": "Tipo de contrato",
            "isIndication": "Você foi indicado por alguém da empresa?",
        }

    def test_required_fields_are_the_ones_marked_with_an_asterisk(self):
        fields = parsed(pages.NAME, pages.REFERRAL)

        assert fields["name"].field.required
        assert not fields["isIndication"].field.required

    def test_site_lists_use_the_label_and_not_the_placeholder(self):
        unlinked = pages.COUNTRY_AND_CITY.replace('<label for="country">', "<label>")

        for part in (pages.COUNTRY_AND_CITY, unlinked):
            field = parsed(part)["country"].field
            assert (field.question, field.required) == ("País de origem", True)

    def test_a_company_question_in_a_site_list_is_left_to_the_person(self):
        """O robô não sabe escolher nessas listas, então nem procura resposta."""
        fields = parsed(pages.PHONE, pages.COUNTRY_AND_CITY.replace("country", "custom-question"))

        assert fields["custom-question"].owner is FieldOwner.PERSON
        assert fields["phone"].field.kind is FieldKind.TEXT

    def test_radio_options_keep_their_labels_and_values(self):
        field = parsed(pages.CONTRACT_TYPE)["contractType"].field

        assert field.kind is FieldKind.RADIO
        assert [(option.label, option.control) for option in field.options] == [("CLT", "CLT"), ("PJ", "PJ")]

    def test_separates_what_comes_from_the_profile_the_answers_and_the_person(self):
        fields = parsed(pages.BASIC, pages.CPF, pages.COUNTRY_AND_CITY, pages.salary(), pages.CONTRACT_TYPE)

        def names(owner: FieldOwner) -> list[str]:
            return [name for name, item in fields.items() if item.owner is owner]

        assert names(FieldOwner.PROFILE) == ["name", "email", "phone", "linkedinUsername"]
        assert names(FieldOwner.PERSON) == ["document.value", "country", "district"]
        assert names(FieldOwner.ANSWERS) == ["salaryExpectation", "contractType"]

    def test_salary_for_a_contract_other_than_clt_or_pj_is_left_to_the_person(self):
        """A regra de pretensão só conhece CLT e PJ: "cooperado" não pode receber o valor de CLT."""
        for contract, owner in (("cooperado", FieldOwner.PERSON), ("PJ", FieldOwner.ANSWERS), ("CLT", FieldOwner.ANSWERS)):
            field = parsed(pages.salary(f"Pretensão salarial como {contract}"))["salaryExpectation"]
            assert field.owner is owner, contract

    def test_ignores_what_the_live_page_marked_as_hidden(self):
        html = pages.job_page(pages.NAME, pages.DIVERSITY_TAB).replace(
            '<input id="questionsDiversity.genderIdentity"',
            '<input data-live-visible="false" id="questionsDiversity.genderIdentity"',
        )

        assert [item.name for item in InHireFormParser().parse(html)] == ["name"]

    def test_diversity_questions_are_always_left_to_the_person(self):
        field = parsed(pages.DIVERSITY_TAB)["questionsDiversity.genderIdentity"]

        assert field.owner is FieldOwner.PERSON

    def test_page_without_a_form_has_no_fields(self):
        assert InHireFormParser().parse(pages.CLOSED_PAGE) == ()

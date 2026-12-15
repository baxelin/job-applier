import pytest
from pydantic import ValidationError

from job_applier.onboarding.candidate_profile import CandidateProfile
from job_applier.onboarding.profile_error_translator import ProfileErrorTranslator


def problems(data: dict) -> list[str]:
    with pytest.raises(ValidationError) as error:
        CandidateProfile.model_validate(data)
    return ProfileErrorTranslator().translate(error.value, data)


class TestProfileErrorTranslator:
    def test_names_the_experience_by_its_company(self, profile_data):
        profile_data["experiences"][0]["start"] = "03/2022"

        assert problems(profile_data) == [
            "Experiência 1 (Empresa Fictícia), data de início: use o formato AAAA-MM (ex.: 2023-08)."
        ]

    def test_reports_missing_and_unknown_fields(self, profile_data):
        del profile_data["contact"]["phone"]
        profile_data["contact"]["instagram"] = "@ana"

        assert problems(profile_data) == [
            "Contato, telefone: falta preencher.",
            "Contato, instagram: campo desconhecido; confira o nome (o programa não usa este campo).",
        ]

    def test_explains_number_and_yes_or_no_answers(self, profile_data):
        profile_data["preferences"]["salary_minimum"] = "R$ 6.000"
        profile_data["preferences"]["accepts_contractor"] = "talvez"

        assert problems(profile_data) == [
            "Preferências, piso salarial: use um número inteiro, sem pontos nem R$ (ex.: 6500).",
            "Preferências, aceita PJ: responda true (sim) ou false (não).",
        ]

    def test_keeps_the_message_of_the_profile_rules(self, profile_data):
        profile_data["preferences"]["salary_expected"] = 5000
        profile_data["education"][0]["end"] = "2016-01"

        assert problems(profile_data) == [
            "Formação 1: a data de fim (2016-01) é anterior à de início (2017-02)",
            "Preferências: a pretensão salarial (5000) não pode ser menor que o piso (6000)",
        ]

    def test_counts_list_limits(self, profile_data):
        profile_data["summaries"] = profile_data["summaries"][:1]

        assert problems(profile_data) == ["Resumo: precisa de pelo menos 2 item(ns)."]

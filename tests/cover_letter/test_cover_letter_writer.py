from datetime import date

import pytest

from job_applier.cover_letter.cover_letter_writer import CoverLetterWriter, UnsupportedLanguageError
from job_applier.cover_letter.letter_presentations import LetterPresentations
from job_applier.models.base import Locale
from job_applier.models.resume import Resume
from tests.cover_letter.conftest import ENGLISH_JOB, letter_request, only_portuguese

TODAY = date(2026, 12, 30)
SPANISH_JOB = (
    "Buscamos una persona con experiencia en el desarrollo de aplicaciones para nuestro equipo. Ofrecemos trabajo"
    " remoto y un buen ambiente. Los requisitos son conocimientos de Python y ganas de aprender con nosotros."
)


def writer(base_data, presentations: dict | None = None) -> CoverLetterWriter:
    return CoverLetterWriter(base_data, LetterPresentations(presentations=presentations or {}), TODAY)


def with_resume(base_data, **changes):
    data = base_data.resume.model_dump(mode="json")
    data.update(changes)
    return base_data.model_copy(update={"resume": Resume.model_validate(data)})


class TestPortugueseLetter:
    def test_the_whole_letter_comes_from_the_job_and_the_resume(self, example_base_data):
        letter = writer(example_base_data).write(letter_request())

        assert letter.locale is Locale.PT
        assert letter.text == """São Paulo, 30 de dezembro de 2026

Nuvem Fictícia – Desenvolvedor(a) Python Júnior

Prezada equipe de recrutamento,

Escrevo para me candidatar à vaga de Desenvolvedor(a) Python Júnior na empresa Nuvem Fictícia.

Desenvolvedora júnior com foco em Python, React e Docker, buscando a primeira oportunidade na área.

Entre os conhecimentos citados na vaga, tenho experiência com Python, React e Docker.

Destaques do meu trabalho:
• Empresa Exemplo (Analista de Sistemas Júnior): Desenvolvimento de scripts em Python para automatizar relatórios.
• projeto-exemplo (projeto): API REST em Python com testes automatizados.
• Empresa Exemplo (Analista de Sistemas Júnior): Publicação de aplicações em contêineres Docker.

Formação: Tecnólogo em Análise e Desenvolvimento de Sistemas, Faculdade Exemplo (conclusão em 12/2025).

Fico à disposição para uma conversa.

Atenciosamente,
Maria Exemplo"""

    def test_greets_the_person_and_keeps_the_reason_as_typed(self, example_base_data):
        text = writer(example_base_data).write(letter_request(recipient="Carla", reason="Uso o app de vocês.")).text

        assert "Olá, Carla," in text and "Prezada equipe" not in text
        assert "\n\nUso o app de vocês.\n\n" in text

    def test_leaves_out_the_skills_sentence_when_nothing_matches(self, example_base_data):
        text = writer(example_base_data).write(letter_request(title="Analista", text="Vaga para uma pessoa curiosa.")).text

        assert "Entre os conhecimentos" not in text and "None" not in text

    def test_only_mentions_skills_of_the_resume(self, example_base_data):
        text = writer(example_base_data).write(letter_request(text="Vaga com Java, Kotlin e Python.")).text

        assert "tenho experiência com Python." in text
        assert "Java" not in text and "Kotlin" not in text

    @pytest.mark.parametrize(
        ("end", "expected"),
        [("2028-07", "(conclusão prevista para 07/2028)"), (None, "(em andamento)"), ("2025-12", "(conclusão em 12/2025)")],
    )
    def test_says_when_the_course_ends(self, example_base_data, end, expected):
        course = {"degree": {"pt": "Curso", "en": "Course"}, "institution": "Escola", "period": {"start": "2025-01", "end": end}}

        text = writer(with_resume(example_base_data, education=[course])).write(letter_request()).text

        assert f"Formação: Curso, Escola {expected}." in text

    def test_without_education_the_line_is_left_out(self, example_base_data):
        assert "Formação" not in writer(with_resume(example_base_data, education=[])).write(letter_request()).text


class TestHighlights:
    def test_never_highlights_work_of_a_refused_area(self, example_base_data):
        support = {
            "role": {"pt": "Suporte", "en": "Support"}, "company": "Outra", "period": {"start": "2020-01"},
            "tags": ["suporte"], "bullets": [{"text": {"pt": "Atendimento.", "en": "Support."}, "tags": ["suporte"]}],
        }

        text = writer(with_resume(example_base_data, experiences=[support], projects=[])).write(letter_request()).text

        assert "Atendimento" not in text and "Destaques" not in text

    def test_shows_at_most_two_items_of_the_same_place(self, example_base_data):
        job = example_base_data.resume.experiences[0].model_dump(mode="json")
        job["bullets"] = [
            {"text": {"pt": f"Item {number}.", "en": f"Item {number}."}, "tags": ["dev", "python"]} for number in range(5)
        ]

        text = writer(with_resume(example_base_data, experiences=[job], projects=[])).write(letter_request()).text

        assert text.count("• ") == 2


class TestPresentation:
    def test_the_text_of_the_area_replaces_the_resume_summary(self, example_base_data):
        text = writer(example_base_data, {"dev": {"pt": "Gosto de código simples."}}).write(letter_request()).text

        assert "Gosto de código simples." in text and "Desenvolvedora júnior com foco" not in text

    def test_a_portuguese_text_is_not_used_in_an_english_letter(self, example_base_data):
        letter = writer(example_base_data, {"dev": {"pt": "Gosto de código simples."}}).write(letter_request(text=ENGLISH_JOB))

        assert "Gosto" not in letter.text and "Junior developer focused on" in letter.text


class TestLanguage:
    def test_an_english_job_gets_an_english_letter(self, example_base_data):
        letter = writer(example_base_data).write(letter_request(text=ENGLISH_JOB, title="Junior Developer"))

        assert letter.locale is Locale.EN
        assert letter.text.startswith("December 30, 2026\n\nNuvem Fictícia – Junior Developer\n\nDear Hiring Team,")
        assert "I have experience with Python and Docker." in letter.text
        assert "English level: Intermediate." in letter.text
        assert letter.text.endswith("Sincerely,\nMaria Exemplo")

    def test_the_chosen_language_wins(self, example_base_data):
        assert writer(example_base_data).write(letter_request(locale=Locale.EN)).locale is Locale.EN

    @pytest.mark.parametrize("locale", [None, Locale.EN])
    def test_a_portuguese_only_profile_always_gets_portuguese(self, example_base_data, locale):
        letter = writer(only_portuguese(example_base_data)).write(letter_request(text=ENGLISH_JOB, locale=locale))

        assert letter.locale is Locale.PT

    def test_asks_for_the_language_of_a_job_in_another_one(self, example_base_data):
        with pytest.raises(UnsupportedLanguageError, match="espanhol"):
            writer(example_base_data).write(letter_request(text=SPANISH_JOB))

        assert writer(example_base_data).write(letter_request(text=SPANISH_JOB, locale=Locale.PT)).locale is Locale.PT


class TestOtherCareers:
    def test_writes_for_human_resources(self, example_base_data, hr_glossary):
        resume = with_resume(
            example_base_data,
            summaries=[
                {"id": "a", "tags": ["dho"], "text": {"pt": "Profissional de RH com foco em {stack}."}},
                {"id": "b", "tags": ["rs"], "text": {"pt": "Recrutadora."}},
            ],
            experiences=[{
                "role": {"pt": "Analista de RH"}, "company": "Companhia Modelo", "period": {"start": "2023-03"},
                "tags": ["dho"], "bullets": [{"text": {"pt": "Criação de trilhas."}, "tags": ["dho", "treinamento"]}],
            }],
            projects=[], skills=[{"term": "treinamento", "years": 4, "tags": ["dho"]}],
        ).resume
        base_data = only_portuguese(example_base_data).model_copy(update={"resume": resume, "glossary": hr_glossary})

        letter = writer(base_data).write(letter_request(title="Analista de DHO", text="Vaga de Treinamento e Desenvolvimento."))

        assert "Profissional de RH com foco em Treinamento e Desenvolvimento." in letter.text
        assert "• Companhia Modelo (Analista de RH): Criação de trilhas." in letter.text
        assert letter.unwanted_area is None

    def test_tells_when_the_job_is_of_a_refused_area(self, example_base_data):
        letter = writer(example_base_data).write(letter_request(title="Analista de Suporte", text="Vaga de suporte técnico."))

        assert letter.unwanted_area == "suporte"

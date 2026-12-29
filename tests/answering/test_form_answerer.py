import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_key import QuestionKey
from job_applier.matching.location_policy import LocationPolicy
from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind, FieldOption, FormField
from job_applier.models.glossary import Glossary
from job_applier.models.resume import Resume
from tests.storage.conftest import application


def text_field(question: str, kind: FieldKind = FieldKind.TEXT, max_length: int | None = None) -> FormField:
    return FormField(kind=kind, question=question, control="_r_1_", required=True, max_length=max_length)


def choice_field(question: str, *labels: str, kind: FieldKind = FieldKind.RADIO) -> FormField:
    field_options = tuple(FieldOption(label=label, control=f"_r_{index}_") for index, label in enumerate(labels))
    return FormField(kind=kind, question=question, required=True, options=field_options)


@pytest.fixture
def answer_book(answer_book_data) -> AnswerBook:
    answer_book_data["answers"] = [
        {
            "id": "nivel-ingles",
            "patterns": ["nível de inglês", "inglês", "english"],
            "answer": {"pt": "Avançado (B2)", "en": "Upper-intermediate (B2)"},
        },
        {"id": "curso", "patterns": ["curso"], "answer": {"pt": "ADS", "en": "Systems Analysis"}},
        {
            "id": "formatura",
            "patterns": ["data de conclusão"],
            "answer": {"pt": "Julho de 2028", "en": "July 2028"},
        },
        {"id": "cidade", "patterns": ["city"], "answer": {"pt": "São Paulo", "en": "São Paulo, Brazil"}},
        {"id": "pcd", "patterns": ["pcd", "disability"], "answer": {"pt": "Não", "en": "No"}},
        {"id": "visto", "patterns": ["visa sponsorship"], "answer": None},
        {"id": "aws-nao-responder", "patterns": ["experience with aws in production"], "answer": None},
        {"id": "idiomas", "patterns": ["languages"], "answer": {"pt": "Português, Inglês", "en": "Portuguese, English"}},
    ]
    answer_book_data["skill_years"] = {
        "patterns": ["anos de experiência com", "years of experience", "quantos anos", "how many years"],
        "default_years": 0,
        "related_years": 1,
        "areas": [
            {"patterns": ["desenvolvimento", "software development"], "years": 2},
            {"patterns": ["desenvolvimento de back-end"], "years": 1.5},
        ],
    }
    answer_book_data["experience"] = {"patterns": ["experiência com", "experience with", "experience working with"]}
    answer_book_data["workplace"] = {
        "on_site_patterns": ["presencial", "híbrido", "on-site", "hybrid"],
        "remote_patterns": ["remoto", "remote"],
    }
    return AnswerBook.model_validate(answer_book_data)


@pytest.fixture
def answerer(answer_book, resume_data, glossary_data) -> FormAnswerer:
    resume_data["skills"].append({"term": "docker", "years": 1.5, "tags": ["devops"]})
    glossary_data["terms"].append({"id": "kubernetes", "name": "Kubernetes", "category": "devops", "synonyms": []})
    glossary_data["terms"].append({"id": "django", "name": "Django", "category": "backend", "related_to": ["python"]})
    return FormAnswerer(
        answer_book,
        Resume.model_validate(resume_data),
        Glossary.model_validate(glossary_data),
        location_policy=LocationPolicy(["São Paulo"]),
    )


class TestAnswers:
    def test_uses_the_language_of_the_job(self, answerer):
        field = text_field("Qual seu nível de inglês?")

        assert answerer.answer(field, application(locale="pt")).text == "Avançado (B2)"
        assert answerer.answer(field, application(locale="en")).text == "Upper-intermediate (B2)"

    def test_the_most_specific_pattern_wins(self, answerer):
        answer = answerer.answer(text_field("Qual a data de conclusão do curso?"), application())

        assert answer.text == "Julho de 2028"

    def test_patterns_match_whole_words_only(self, answerer):
        assert answerer.answer(text_field("What is your velocity on capacity planning?"), application()) is None

    def test_unknown_question_has_no_answer(self, answerer):
        assert answerer.answer(text_field("Por que você quer trabalhar aqui?"), application()) is None

    def test_null_answer_is_not_answered(self, answerer):
        assert answerer.answer(text_field("Do you need visa sponsorship?"), application(locale="en")) is None

    def test_answer_over_the_character_limit_is_not_used(self, answerer):
        field = text_field("Qual seu nível de inglês?", max_length=5)

        assert answerer.answer(field, application()) is None

    def test_number_field_does_not_take_text(self, answerer):
        field = text_field("Qual seu nível de inglês?", kind=FieldKind.NUMBER)

        assert answerer.answer(field, application()) is None

    def test_typeahead_is_left_for_a_person(self, answerer):
        field = text_field("City", kind=FieldKind.TYPEAHEAD)

        assert answerer.answer(field, application()) is None


class TestChoices:
    def test_picks_the_option_of_a_radio(self, answerer):
        field = choice_field("Você é PcD?", "Yes", "No")

        answer = answerer.answer(field, application())

        assert answer.text == "No"
        assert [option.control for option in answer.options] == ["_r_1_"]

    def test_picks_the_option_of_a_select(self, answerer):
        field = choice_field("Nível de inglês", "Básico", "Avançado", kind=FieldKind.SELECT)

        assert answerer.answer(field, application()).text == "Avançado"

    def test_options_can_be_in_the_other_language(self, answerer):
        field = choice_field("Nível de inglês", "Basic", "Upper-intermediate", kind=FieldKind.SELECT)

        assert answerer.answer(field, application(locale="pt")).text == "Upper-intermediate"

    def test_answer_outside_the_options_stays_unanswered(self, answerer):
        field = choice_field("Você tem inglês avançado?", "Yes", "No")

        assert answerer.answer(field, application()) is None

    def test_checkbox_marks_every_option_in_the_answer(self, answerer):
        field = choice_field("Which languages do you speak?", "English", "French", "Portuguese", kind=FieldKind.CHECKBOX)

        answer = answerer.answer(field, application(locale="en"))

        assert [option.label for option in answer.options] == ["English", "Portuguese"]
        assert answer.text == "English, Portuguese"

    def test_checkbox_without_matching_options_stays_unanswered(self, answerer):
        field = choice_field("Which languages do you speak?", "French", "German", kind=FieldKind.CHECKBOX)

        assert answerer.answer(field, application(locale="en")) is None


class TestSkillYears:
    def test_reads_years_from_the_resume(self, answerer):
        answer = answerer.answer(text_field("Quantos anos de experiência com Python?"), application())

        assert answer.text == "1"

    def test_keeps_fractions_of_a_year(self, answerer):
        answer = answerer.answer(text_field("How many years of experience with Docker?"), application())

        assert answer.text == "1.5"

    def test_skill_outside_the_resume_uses_the_default(self, answerer):
        answer = answerer.answer(text_field("Quantos anos de experiência com Kubernetes?"), application())

        assert answer.text == "0"

    def test_several_skills_use_the_lowest_value(self, answerer):
        question = "Anos de experiência com Docker e Kubernetes"

        assert answerer.answer(text_field(question), application()).text == "0"

    def test_skill_derived_from_the_resume_uses_the_related_years(self, answerer):
        answer = answerer.answer(text_field("How many years of experience with Django?"), application())

        assert answer.text == "1"

    def test_fills_number_fields(self, answerer):
        field = text_field("Years of experience with Docker", kind=FieldKind.NUMBER)

        assert answerer.answer(field, application()).text == "1.5"

    def test_question_without_a_known_skill_stays_unanswered(self, answerer):
        field = text_field("How many years of experience in the financial sector?")

        assert answerer.answer(field, application()) is None


class TestYearsByArea:
    def test_question_about_an_area_uses_the_declared_years(self, answerer):
        field = text_field("How many years of professional software development experience do you have?")

        assert answerer.answer(field, application(locale="en")).text == "2"

    def test_the_most_specific_area_wins(self, answerer):
        field = text_field("Há quantos anos você já usa Desenvolvimento de back-end no trabalho?")

        assert answerer.answer(field, application()).text == "1.5"

    def test_technology_of_the_glossary_wins_over_the_area(self, answerer):
        field = text_field("Quantos anos de desenvolvimento com Docker?")

        assert answerer.answer(field, application()).text == "1.5"

    def test_question_without_technology_or_area_stays_unanswered(self, answerer):
        field = text_field("How many years have you lived abroad?")

        assert answerer.answer(field, application(locale="en")) is None


class TestExperienceFromTheResume:
    def test_yes_when_every_technology_is_in_the_resume(self, answerer):
        field = choice_field("Do you have experience with Python and Docker?", "Yes", "No")

        assert answerer.answer(field, application(locale="en")).text == "Yes"

    def test_no_when_none_of_the_technologies_is_in_the_resume(self, answerer):
        field = choice_field("Você tem experiência com Kubernetes?", "Sim", "Não")

        assert answerer.answer(field, application()).text == "Não"

    def test_skill_derived_from_the_resume_counts_as_experience(self, answerer):
        field = choice_field("Do you have experience with Django?", "Yes", "No")

        assert answerer.answer(field, application(locale="en")).text == "Yes"

    def test_mixed_technologies_stay_unanswered(self, answerer):
        field = choice_field("Do you have experience with Python and Kubernetes?", "Yes", "No")

        assert answerer.answer(field, application(locale="en")) is None

    def test_question_about_a_declared_area_is_yes(self, answerer):
        field = choice_field("Você já teve experiência com desenvolvimento de software?", "Yes", "No")

        assert answerer.answer(field, application()).text == "Yes"

    def test_question_without_known_technology_stays_unanswered(self, answerer):
        field = choice_field("Do you have experience working with startups?", "Yes", "No")

        assert answerer.answer(field, application(locale="en")) is None

    def test_free_text_field_is_never_answered_with_yes_or_no(self, answerer):
        field = text_field("Describe your experience with Python.", kind=FieldKind.LONG_TEXT)

        assert answerer.answer(field, application(locale="en")) is None

    def test_a_ready_answer_wins_even_when_it_is_null(self, answerer):
        field = choice_field("Do you have experience with AWS in production?", "Yes", "No")

        assert answerer.answer(field, application(locale="en")) is None


class TestExperienceWithRequiredYears:
    """No CV de teste: Python com 1 ano, Docker com 1,5; Django deriva de Python e vale 1; desenvolvimento, 2."""

    @staticmethod
    def answer_to(answerer, question: str, *labels: str) -> str | None:
        answer = answerer.answer(choice_field(question, *(labels or ("Yes", "No"))), application(locale="en"))
        return answer.text if answer else None

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("Do you have experience with Python (5+ years)?", "No"),
            ("Do you have experience with Python (1+ years)?", "Yes"),
            ("Do you have at least 2 years of experience with Python?", "No"),
            ("Do you have at least one year of experience with Python?", "Yes"),
            ("Você tem no mínimo de 3 anos de experiência com Python?", "No"),
            ("Possui experiência mínima de 3 anos com Python?", "No"),
            ("Você tem pelo menos 1 ano de experiência com Python?", "Yes"),
            ("Você tem de 3 a 5 anos de experiência com Python?", "No"),
            ("Você tem de 1 a 3 anos de experiência com Python?", "Yes"),
            ("Você tem experiência com Python há mais de 1 ano?", "No"),
            ("Você tem experiência com Python há pelo menos 6 meses?", "Yes"),
            ("Do you have experience with Django (2+ years)?", "No"),
            ("Do you have experience with Kubernetes (1+ years)?", "No"),
        ],
    )
    def test_compares_with_the_years_of_the_resume(self, answerer, question, expected):
        assert self.answer_to(answerer, question) == expected

    @pytest.mark.parametrize(("years", "expected"), [(2, "Yes"), (3, "No")])
    def test_compares_with_the_years_of_a_declared_area(self, answerer, years, expected):
        question = f"Você tem pelo menos {years} anos de experiência com desenvolvimento de software?"

        assert self.answer_to(answerer, question) == expected

    def test_answers_when_every_technology_agrees(self, answerer):
        assert self.answer_to(answerer, "Do you have experience with Python and Docker (1+ years)?") == "Yes"
        assert self.answer_to(answerer, "Do you have experience with Python and Docker (3+ years)?") == "No"
        assert self.answer_to(answerer, "Do you have experience with Python and Kubernetes (3+ years)?") == "No"

    @pytest.mark.parametrize(
        "question",
        [
            "Do you have experience with Python and Docker (1.5+ years)?",
            "Do you have experience with Python (1+ years) and Docker (5+ years)?",
            "Do you have experience with Python in the last 3 years?",
            "Do you have several years of hands-on experience with Python?",
            "Você tem até 3 anos de experiência com Python?",
            "Do you have experience with Python and are you over 18 years old?",
            "Do you have experience with remote work and Python for many years?",
        ],
    )
    def test_requirement_that_is_not_clear_stays_unanswered(self, answerer, question):
        assert self.answer_to(answerer, question) is None

    @pytest.mark.parametrize(
        "question",
        ["Do you have experience with Python 3?", "Você tem experiência com Python 3.13 e Docker 27?"],
    )
    def test_version_number_is_not_a_requirement(self, answerer, question):
        assert self.answer_to(answerer, question) == "Yes"

    def test_workplace_words_do_not_hide_the_requirement(self, answerer):
        assert self.answer_to(answerer, "Do you have remote experience with Python (5+ years)?") == "No"

    def test_options_with_numbers_still_receive_the_years(self, answerer):
        question = "How many years of experience with Python do you have (at least 1 year is required)?"

        assert self.answer_to(answerer, question, "0", "1", "2") == "1"

    def test_a_ready_answer_still_wins(self, answerer):
        assert self.answer_to(answerer, "Do you have experience with AWS in production (5+ years)?") is None


class TestWorkplace:
    def test_remote_is_always_yes(self, answerer):
        field = choice_field("Você tem disponibilidade para trabalho remoto?", "Sim", "Não")

        assert answerer.answer(field, application(location="Recife, PE")).text == "Sim"

    def test_on_site_in_an_accepted_city_named_in_the_question_is_yes(self, answerer):
        field = choice_field("Disponibilidade para atuar 100% presencial na Vila Olimpia em São Paulo/SP?", "Yes", "No")

        assert answerer.answer(field, application(location="Brasil")).text == "Yes"

    def test_on_site_for_a_job_in_an_accepted_city_is_yes(self, answerer):
        field = choice_field("Você aceita o modelo híbrido?", "Sim", "Não")

        assert answerer.answer(field, application(location="São Paulo, SP")).text == "Sim"

    def test_on_site_for_a_job_in_another_city_is_no(self, answerer):
        field = choice_field("Você aceita o modelo presencial?", "Sim", "Não")

        assert answerer.answer(field, application(location="Curitiba, PR")).text == "Não"

    def test_on_site_without_knowing_where_stays_unanswered(self, answerer):
        field = choice_field("Você aceita o modelo presencial?", "Sim", "Não")

        assert answerer.answer(field, application(location="Brasil")) is None

    def test_free_text_about_workplace_is_not_answered_with_yes_or_no(self, answerer):
        field = text_field("Descreva sua experiência com trabalho remoto")

        assert answerer.answer(field, application()) is None


class TestSalary:
    def test_answers_with_the_salary_rule(self, answerer):
        answer = answerer.answer(text_field("Pretensão salarial (CLT bruto por mês)"), application())

        assert answer.text == "2400"

    def test_uses_the_description_of_the_job(self, answerer):
        job = application(description="Salário: R$ 3.200,00")

        assert answerer.answer(text_field("Pretensão salarial"), job).text == "3200"

    def test_job_abroad_stays_unanswered_because_the_currency_is_undefined(self, answerer):
        job = application(locale="en", location="Austin, Texas, United States")

        assert answerer.answer(text_field("Pretensão salarial"), job) is None

    def test_job_in_english_located_in_brazil_answers_in_reais(self, answerer):
        job = application(locale="en", location="Belo Horizonte, Minas Gerais, Brazil")

        assert answerer.answer(text_field("Pretensão salarial"), job).text == "2400"


class TestDirectAnswers:
    """Resposta cujo padrão é a pergunta inteira (gravada pela tela de perguntas pendentes) vence as regras gerais."""

    @pytest.fixture
    def direct_answerer(self, answer_book, resume_data, glossary_data) -> FormAnswerer:
        answers = [
            *answer_book.answers,
            {"id": "anos-fde", "patterns": ["quantos anos de experiencia possui como forward deployed engineer"],
             "answer": {"pt": "0"}},
            {"id": "salario-usd", "patterns": ["qual sua pretensão salarial em dólares por mês"], "answer": {"pt": "1500"}},
            {"id": "cnh", "patterns": [QuestionKey.readable("Você possui CNH categoria B?")], "answer": {"pt": "Yes"}},
            {"id": "ats", "patterns": [QuestionKey.readable("Quais ferramentas de ATS você já usou?")],
             "answer": {"pt": "Gupy, Workday"}},
        ]
        book = AnswerBook.model_validate({**answer_book.model_dump(), "answers": answers})
        return FormAnswerer(book, Resume.model_validate(resume_data), Glossary.model_validate(glossary_data))

    def test_wins_the_years_rule_that_has_no_answer(self, direct_answerer):
        field = text_field("Quantos anos de experiência possui como Forward Deployed Engineer?")

        assert direct_answerer.answer(field, application()).text == "0"

    def test_wins_the_salary_rule(self, direct_answerer):
        field = text_field("Qual sua pretensão salarial em dólares por mês?", kind=FieldKind.NUMBER)

        assert direct_answerer.answer(field, application()).text == "1500"

    def test_the_option_clicked_on_the_questions_page_is_chosen(self, direct_answerer):
        field = choice_field("Você possui CNH categoria B?", "Yes", "No")

        assert [option.label for option in direct_answerer.answer(field, application()).options] == ["Yes"]

    def test_the_options_checked_on_the_questions_page_are_all_chosen(self, direct_answerer):
        field = choice_field("Quais ferramentas de ATS você já usou?", "Gupy", "Kenoby", "Workday", kind=FieldKind.CHECKBOX)

        answer = direct_answerer.answer(field, application())

        assert [option.label for option in answer.options] == ["Gupy", "Workday"]

    def test_only_when_the_pattern_is_the_whole_question(self, direct_answerer):
        field = text_field("Quantos anos de experiência com Python?")

        assert direct_answerer.answer(field, application()).text == "1"


class TestReadyYesWithRequiredYears:
    """O "Sim" pronto não sabe de anos: a pergunta que exige anos fica para a pessoa. Usa os padrões do onboarding."""

    _CONSENT = {"pt": "Li e concordo, Concordo, Autorizo, Sim", "en": "I agree, I consent, Yes"}
    _ANSWERS = [
        {"id": "banco-relacional", "patterns": ["banco de dados relacional", "relational database"],
         "answer": {"pt": "Sim", "en": "Yes"}},
        {"id": "banco-nosql", "patterns": ["banco de dados nosql", "nosql database"], "answer": {"pt": "Sim"}},
        {"id": "poo", "patterns": ["aplicou os conceitos de poo em algum projeto", "object-oriented programming"],
         "answer": {"pt": "Sim", "en": "Yes"}},
        {"id": "ia", "patterns": ["experience developing ai solutions"], "answer": {"pt": "Sim", "en": "Yes"}},
        {"id": "poc", "patterns": ["provas de conceito", "proof of concept"], "answer": {"pt": "Sim", "en": "Yes"}},
        {"id": "contador", "patterns": ["experiência como contador"], "answer": {"pt": "Não", "en": "No"}},
        {"id": "autorizacao-brasil", "patterns": ["work in brazil", "trabalhar no brasil"], "answer": {"pt": "Sim"}},
        {"id": "privacidade", "patterns": ["política de privacidade"], "answer": _CONSENT},
        {"id": "veracidade", "patterns": ["declaro que as informações"], "answer": {"pt": "Sim"}},
        {"id": "pcd", "patterns": ["pcd", "pessoa com deficiência"], "answer": {"pt": "Sim"}},
        {"id": "pergunta-inteira", "patterns": ["você tem experiência com banco de dados relacional (3+ anos)"],
         "answer": {"pt": "Sim"}},
    ]

    @pytest.fixture
    def ready_answerer(self, answer_book, resume_data, glossary_data) -> FormAnswerer:
        book = AnswerBook.model_validate({**answer_book.model_dump(), "answers": self._ANSWERS})
        return FormAnswerer(book, Resume.model_validate(resume_data), Glossary.model_validate(glossary_data))

    @staticmethod
    def answer_to(answerer, question: str, kind: FieldKind = FieldKind.RADIO) -> str | None:
        answer = answerer.answer(choice_field(question, "Sim", "Não", kind=kind), application())
        return answer.text if answer else None

    @pytest.mark.parametrize("kind", [FieldKind.RADIO, FieldKind.SELECT])
    @pytest.mark.parametrize(
        "question",
        [
            "Você tem experiência com banco de dados relacional (5+ anos)?",
            "Possui experiência mínima de 3 anos com banco de dados NoSQL?",
            "Do you have experience with object-oriented programming (4+ years)?",
            "Você aplicou os conceitos de POO em algum projeto por pelo menos 3 anos?",
            "Do you have experience developing AI solutions for at least 3 years?",
            "Você já desenvolveu provas de conceito por mais de 3 anos?",
            "Você teve experiência com banco de dados relacional nos últimos 5 anos?",
        ],
    )
    def test_yes_is_left_for_the_person(self, ready_answerer, question, kind):
        assert self.answer_to(ready_answerer, question, kind) is None

    def test_yes_stays_without_required_years(self, ready_answerer):
        assert self.answer_to(ready_answerer, "Você tem experiência com banco de dados relacional?") == "Sim"
        assert self.answer_to(ready_answerer, "Você já desenvolveu provas de conceito com Python 3?") == "Sim"

    def test_answer_to_the_whole_question_still_wins(self, ready_answerer):
        assert self.answer_to(ready_answerer, "Você tem experiência com banco de dados relacional (3+ anos)?") == "Sim"

    def test_no_stays(self, ready_answerer):
        assert self.answer_to(ready_answerer, "Você tem experiência como contador (3+ anos)?") == "Não"

    @pytest.mark.parametrize(
        "question",
        [
            "Você pode trabalhar no Brasil por pelo menos 2 anos?",
            "Você pode trabalhar no Brasil e tem experiência (2+ anos)?",
            "Aceita a política de privacidade e guardar sua experiência por mais de 2 anos?",
            "Declaro que as informações sobre minha experiência (3+ anos) são verdadeiras",
            "Você é pessoa com deficiência com experiência (1+ anos)?",
        ],
    )
    def test_consent_authorization_and_disability_do_not_change(self, ready_answerer, question):
        assert self.answer_to(ready_answerer, question) == "Sim"

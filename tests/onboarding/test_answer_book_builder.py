from job_applier.models.automation_settings import JobFilters
from job_applier.onboarding.answer_book_builder import AnswerBookBuilder
from job_applier.onboarding.candidate_profile import CandidateProfile


def build(profile_data, cities=("São Paulo",)):
    filters = JobFilters(workplace_types=["remote"], on_site_cities=list(cities))
    return AnswerBookBuilder(filters).build(CandidateProfile.model_validate(profile_data))


def answers(answer_book) -> dict[str, str | None]:
    return {answer.id: answer.answer.pt if answer.answer else None for answer in answer_book.answers}


class TestAnswerBookBuilder:
    def test_answers_the_common_questions_from_the_preferences(self, profile_data):
        result = answers(build(profile_data))

        assert result["tipo-contratacao"] == "CLT"
        assert result["empresa-atual"] == "Não estou trabalhando no momento"
        assert result["nivel-ingles"] == "Não falo inglês"
        assert result["pcd"] == "Não"
        assert result["localizacao"] == "São Paulo, SP"
        assert result["perfil-linkedin"] == "https://www.linkedin.com/in/ana-exemplo"
        assert result["modalidade"] == "Remoto, ou presencial e híbrido em São Paulo"
        assert result["idiomas-fluentes"] == "Português (Nativo)"

    def test_leaves_unknown_preferences_for_the_person(self, profile_data):
        assert answers(build(profile_data))["noturno-sabados"] is None

    def test_uses_the_most_recent_course(self, profile_data):
        assert answers(build(profile_data))["curso"] == "MBA em Gestão de Pessoas (Universidade Fictícia)"

    def test_accepts_contractor_and_current_company_when_informed(self, profile_data):
        profile_data["preferences"] |= {"accepts_contractor": True, "current_company": "Empresa Fictícia"}

        result = answers(build(profile_data))

        assert result["tipo-contratacao"] == "CLT ou PJ"
        assert result["empresa-atual"] == "Empresa Fictícia"

    def test_portfolio_only_with_a_website(self, profile_data):
        assert "portfolio" not in answers(build(profile_data))

        profile_data["contact"]["website_url"] = "https://ana.example.com"

        assert answers(build(profile_data))["portfolio"] == "https://ana.example.com/"

    def test_remote_only_without_on_site_cities(self, profile_data):
        assert answers(build(profile_data, cities=()))["modalidade"] == "Remoto"

    def test_salary_and_career_years(self, profile_data):
        answer_book = build(profile_data)

        assert (answer_book.salary.minimum, answer_book.salary.default) == (6000, 7000)
        assert answer_book.skill_years.areas[0].patterns == ["recursos humanos", "rh"]
        assert answer_book.skill_years.areas[0].years == 6
        assert answer_book.experience is not None and answer_book.workplace is not None

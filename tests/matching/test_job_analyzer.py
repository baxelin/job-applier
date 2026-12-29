import pytest

from job_applier.matching.job_analyzer import JobAnalyzer
from job_applier.models.base import Locale
from job_applier.models.glossary import Glossary
from job_applier.models.job_description import JobDescription
from tests.matching.foreign_jobs import GERMAN, PORTUGUESE


@pytest.fixture
def analyzer(example_base_data) -> JobAnalyzer:
    return JobAnalyzer(example_base_data.glossary, keyword_occurrence_cap=3)


def job(title: str, text: str) -> JobDescription:
    return JobDescription(company="Empresa", title=title, text=text)


class TestJobAnalyzer:
    def test_caps_repeated_terms(self, analyzer):
        analysis = analyzer.analyze(job("Vaga", "Python " * 10))

        assert analysis.weight_of("python") == 3

    def test_counts_terms_from_title(self, analyzer):
        analysis = analyzer.analyze(job("Desenvolvedor React", "Venha trabalhar conosco."))

        assert analysis.weight_of("react") == 1

    def test_focus_on_dev_for_development_job(self, analyzer):
        analysis = analyzer.analyze(job("Desenvolvedor Júnior", "Python, React, SQL e testes com pytest."))

        assert analysis.focus == {"dev"}

    def test_focus_on_devops_for_infrastructure_job(self, analyzer):
        analysis = analyzer.analyze(job("DevOps Júnior", "AWS, Terraform, Kubernetes, Docker e CI/CD."))

        assert analysis.focus == {"devops"}

    def test_shared_focus_when_both_areas_weigh_similarly(self, analyzer):
        analysis = analyzer.analyze(job("Desenvolvedor", "Python, SQL, AWS, Docker, Terraform e Kubernetes."))

        assert analysis.focus == {"dev", "devops"}

    def test_title_words_match_by_prefix(self, analyzer):
        analysis = analyzer.analyze(job("Analista de Infraestrutura", "Venha trabalhar conosco."))

        assert analysis.focus == {"devops"}

    def test_development_in_title_counts_as_dev(self, analyzer):
        analysis = analyzer.analyze(job("Profissional de Desenvolvimento", "React, Java e CI/CD."))

        assert analysis.focus == {"dev"}

    def test_flags_support_role_disguised_as_infrastructure(self, analyzer):
        analysis = analyzer.analyze(
            job("Assistente de TI Infraestrutura", "Prestar suporte aos usuários via ITSM, hardware e redes.")
        )

        assert analysis.unwanted_area == "suporte"

    def test_development_job_mentioning_user_support_is_not_a_support_role(self, analyzer):
        analysis = analyzer.analyze(
            job("Analista de Sistemas", "Python, Java, C#, SQL Server e MySQL. Prestar suporte técnico aos usuários.")
        )

        assert not analysis.is_unwanted_role

    def test_defaults_to_dev_when_nothing_is_recognized(self, analyzer):
        assert analyzer.analyze(job("Analista", "Vaga genérica.")).focus == {"dev"}

    def test_detects_language_from_description(self, analyzer):
        analysis = analyzer.analyze(job("Junior Developer", "We are looking for you to join our team."))

        assert analysis.locale is Locale.EN


@pytest.fixture
def career_analyzer() -> JobAnalyzer:
    """Carreira fora da tecnologia: três áreas desejadas e uma recusada, com palavras de título acentuadas."""
    glossary = Glossary.model_validate(
        {
            "categories": [{"id": "selecao"}, {"id": "desenvolvimento"}, {"id": "parceria"}, {"id": "folha"}],
            "areas": [
                {"id": "rs", "categories": ["selecao"], "title_words": ["recrutamento", "talent acquisition"]},
                {"id": "dho", "categories": ["desenvolvimento"], "title_words": ["desenvolvimento humano"]},
                {"id": "bp", "categories": ["parceria"], "title_words": ["business partner"]},
                {"id": "dp", "categories": ["folha"], "title_words": ["departamento pessoal"], "unwanted": True},
            ],
            "terms": [
                {"id": "hunting", "name": "Hunting", "category": "selecao"},
                {"id": "trilhas", "name": "Trilhas de Aprendizagem", "category": "desenvolvimento"},
                {"id": "nine-box", "name": "Nine Box", "category": "desenvolvimento"},
                {"id": "consultoria-interna", "name": "Consultoria Interna", "category": "parceria"},
                {"id": "folha", "name": "Folha de Pagamento", "category": "folha"},
                {"id": "esocial", "name": "eSocial", "category": "folha"},
            ],
        }
    )
    return JobAnalyzer(glossary, keyword_occurrence_cap=3)


class TestJobAnalyzerWithAnotherCareer:
    def test_focus_follows_the_areas_of_the_glossary(self, career_analyzer):
        analysis = career_analyzer.analyze(job("Analista de DHO", "Trilhas de aprendizagem e Nine Box."))

        assert analysis.focus == {"dho"}

    def test_close_scores_share_the_focus_among_several_areas(self, career_analyzer):
        analysis = career_analyzer.analyze(job("Analista de RH", "Hunting, trilhas de aprendizagem e consultoria interna."))

        assert analysis.focus == {"rs", "dho", "bp"}

    def test_title_words_with_accents_match(self, career_analyzer):
        analysis = career_analyzer.analyze(job("Analista de Desenvolvimento Humano", "Venha para o nosso time."))

        assert analysis.focus == {"dho"}

    def test_without_any_signal_the_focus_is_the_first_wanted_area(self, career_analyzer):
        assert career_analyzer.analyze(job("Analista", "Vaga genérica.")).focus == {"rs"}

    def test_flags_the_unwanted_area_when_it_outweighs_the_others(self, career_analyzer):
        analysis = career_analyzer.analyze(job("Analista de Departamento Pessoal", "Folha de pagamento e eSocial."))

        assert analysis.unwanted_area == "dp"

    def test_unwanted_area_mentioned_in_passing_does_not_flag_the_job(self, career_analyzer):
        analysis = career_analyzer.analyze(
            job("Analista de Recrutamento", "Hunting e interface com folha de pagamento.")
        )

        assert not analysis.is_unwanted_role

    def test_names_the_foreign_language_of_the_job(self, analyzer):
        assert analyzer.analyze(job("Junior Developer", GERMAN)).foreign_language == "alemão"
        assert analyzer.analyze(job("Junior Developer", PORTUGUESE)).foreign_language is None

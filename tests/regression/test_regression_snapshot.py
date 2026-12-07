import pytest

from job_applier.models.form_field import FieldKind, FormField
from job_applier.models.job_description import JobDescription
from job_applier.regression.question_corpus import QuestionCase
from job_applier.regression.regression_snapshot import AnswerContexts, RegressionSnapshot
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator

JOB = JobDescription(
    company="Empresa X",
    title="Desenvolvedor Python Júnior",
    text="Buscamos pessoa desenvolvedora com Python, Docker e Kubernetes.",
    url="https://www.linkedin.com/jobs/view/1/",
)
SALARY = QuestionCase("tela", FormField(kind=FieldKind.TEXT, question="Qual a sua pretensão salarial?"))


@pytest.fixture
def snapshot(example_base_data, tmp_path) -> dict:
    generator = ResumeGenerator(example_base_data, ResumeArchive(tmp_path))
    return RegressionSnapshot(example_base_data, generator).build([JOB], [SALARY])


class TestRegressionSnapshot:
    def test_records_analysis_fit_and_resume_html_of_each_job(self, snapshot):
        entry = snapshot["vagas"][JOB.key()]

        assert entry["idioma"] == "pt"
        assert entry["foco"] == ["dev"]
        assert "Kubernetes" in entry["falta"]
        assert "MARIA EXEMPLO" in entry["html"]
        assert list(entry["termos"]) == sorted(entry["termos"])

    def test_answers_each_question_in_every_context(self, snapshot):
        answers = snapshot["respostas"][SALARY.id]

        assert set(answers) == set(AnswerContexts.all())
        assert answers["pt-sao-paulo"] == "3500"
        assert answers["en-exterior"] is None

    def test_records_the_loaded_base_data(self, snapshot, example_base_data):
        assert snapshot["dados_base"]["cv"]["contact"]["full_name"] == example_base_data.resume.contact.full_name
        assert set(snapshot["dados_base"]) == {"cv", "respostas", "glossario", "config"}

    def test_same_input_gives_the_same_snapshot(self, snapshot, example_base_data, tmp_path):
        generator = ResumeGenerator(example_base_data, ResumeArchive(tmp_path))

        assert RegressionSnapshot(example_base_data, generator).build([JOB], [SALARY]) == snapshot

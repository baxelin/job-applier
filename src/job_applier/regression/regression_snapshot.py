from collections.abc import Sequence
from datetime import datetime

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.matching.location_policy import LocationPolicy
from job_applier.models.base_data import BaseData
from job_applier.models.job_application import JobApplication
from job_applier.models.job_description import JobDescription
from job_applier.regression.question_corpus import QuestionCase
from job_applier.resume.resume_generator import ResumeGenerator


class AnswerContexts:
    """Vagas fictícias em que cada pergunta é respondida: idioma, local e faixa salarial mudam as respostas."""

    _MOMENT = datetime(2026, 1, 1)
    _CONTEXTS = {
        "pt-sao-paulo": ("pt", "São Paulo, SP", ""),
        "pt-outra-cidade": ("pt", "Rio de Janeiro, RJ", ""),
        "pt-com-faixa-salarial": ("pt", "São Paulo, SP", "Salário: R$ 3.500,00 a R$ 4.500,00. Contratação PJ."),
        "en-brasil": ("en", "Brasil", ""),
        "en-exterior": ("en", "Lisbon, Portugal", ""),
    }

    @classmethod
    def all(cls) -> dict[str, JobApplication]:
        return {name: cls._application(*context) for name, context in cls._CONTEXTS.items()}

    @classmethod
    def _application(cls, locale: str, location: str, description: str) -> JobApplication:
        return JobApplication(
            job_key=f"regressao|{locale}|{location}",
            company="Empresa Fictícia",
            title="Vaga Fictícia",
            location=location,
            description=description,
            locale=locale,
            focus="-",
            is_unwanted_role=False,
            fit_percentage=0,
            created_at=cls._MOMENT,
            updated_at=cls._MOMENT,
        )


class RegressionSnapshot:
    """Foto do que o programa produz com os dados de uma pessoa: dados base carregados, análise, aderência e
    HTML do CV de cada vaga, e a resposta de cada pergunta em cada contexto.

    Gravada antes de uma refatoração e comparada depois (SnapshotComparison): o que não deveria mudar, não muda.
    Só usa HTML (sem PDF), então roda também no Windows.
    """

    def __init__(self, base_data: BaseData, generator: ResumeGenerator) -> None:
        self._base_data = base_data
        self._generator = generator
        self._answerer = FormAnswerer(
            base_data.answer_book,
            base_data.resume,
            base_data.glossary,
            location_policy=LocationPolicy(base_data.settings.filters.on_site_cities),
        )

    def build(self, jobs: Sequence[JobDescription], questions: Sequence[QuestionCase]) -> dict:
        return {
            "dados_base": self._base_data_dump(),
            "vagas": {job.key(): self._job_entry(job) for job in jobs},
            "respostas": self._answers(questions),
        }

    def _base_data_dump(self) -> dict:
        base_data = self._base_data
        return {
            "cv": base_data.resume.model_dump(mode="json"),
            "respostas": base_data.answer_book.model_dump(mode="json"),
            "glossario": base_data.glossary.model_dump(mode="json"),
            "config": base_data.settings.model_dump(mode="json"),
        }

    def _job_entry(self, job: JobDescription) -> dict:
        evaluation = self._generator.evaluate(job)
        analysis, fit = evaluation.analysis, evaluation.fit
        return {
            "empresa": job.company,
            "titulo": job.title,
            "idioma": str(analysis.locale),
            "foco": sorted(str(area) for area in analysis.focus),
            "suporte": analysis.is_unwanted_role,
            "termos": dict(sorted(analysis.term_weights.items())),
            "aderencia": fit.percentage,
            "tem": list(fit.matched_terms),
            "falta": list(fit.missing_terms),
            "html": self._generator.render(evaluation),
        }

    def _answers(self, questions: Sequence[QuestionCase]) -> dict:
        contexts = AnswerContexts.all()
        answers = {}
        for case in questions:
            answers[case.id] = {name: self._answer(case, context) for name, context in contexts.items()}
        return answers

    def _answer(self, case: QuestionCase, context: JobApplication) -> str | None:
        answer = self._answerer.answer(case.field, context)
        return answer.text if answer else None

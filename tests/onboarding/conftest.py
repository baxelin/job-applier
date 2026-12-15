import json

import pytest

from job_applier.config.base_data_loader import BaseDataPaths


@pytest.fixture
def profile_data() -> dict:
    """Perfil fictício, como a IA da entrevista entregaria."""
    return {
        "contact": {
            "full_name": "Ana Exemplo",
            "email": "ana@example.com",
            "phone": "+55 11 90000-0000",
            "location": "São Paulo, SP",
            "linkedin_url": "https://www.linkedin.com/in/ana-exemplo",
        },
        "summaries": [
            {"areas": ["dho"], "text": "Profissional de DHO com {stack}."},
            {"areas": ["rs"], "text": "Recrutadora com {stack}."},
        ],
        "experiences": [
            {
                "role": "Analista de RH Sênior",
                "company": "Empresa Fictícia",
                "start": "2022-03",
                "end": None,
                "bullets": [
                    {"text": "Condução de 30 processos seletivos.", "areas": ["rs"],
                     "terms": ["recrutamento-e-selecao"]},
                    {"text": "Criação de trilhas de treinamento.", "areas": ["dho"], "terms": ["treinamento"]},
                    {"text": "Apoio às lideranças."},
                ],
            }
        ],
        "education": [
            {"degree": "Gestão de RH", "institution": "Faculdade Fictícia", "start": "2017-02", "end": "2019-12"},
            {"degree": "MBA em Gestão de Pessoas", "institution": "Universidade Fictícia", "start": "2021-03",
             "end": None},
        ],
        "skills": [{"term": "recrutamento-e-selecao", "years": 5}, {"term": "excel", "years": 6}],
        "languages": [{"name": "Português", "level": "Nativo"}],
        "certifications": [{"name": "Coaching", "completed": False}],
        "preferences": {
            "salary_minimum": 6000,
            "salary_expected": 7000,
            "accepts_contractor": False,
            "start_availability": "Imediata",
            "current_company": None,
            "willing_to_relocate": False,
            "person_with_disability": False,
            "works_nights_or_weekends": None,
            "education_level": "Pós-graduação em andamento",
            "english_level": "Não falo inglês",
            "career": {"names": ["recursos humanos", "rh"], "years": 6},
        },
    }


@pytest.fixture
def paths(tmp_path, hr_glossary, example_base_data) -> BaseDataPaths:
    paths = BaseDataPaths.from_project_root(tmp_path)
    paths.glossary.parent.mkdir()
    paths.glossary.write_text(hr_glossary.model_dump_json(), encoding="utf-8")
    settings = example_base_data.settings.model_dump(mode="json")
    settings["filters"]["job_languages"] = ["pt"]
    paths.settings.write_text(json.dumps(settings), encoding="utf-8")
    return paths

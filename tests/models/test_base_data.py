import pytest
from pydantic import ValidationError

from job_applier.models.automation_settings import AutomationSettings
from job_applier.models.base import Locale
from job_applier.models.base_data import BaseData


def base_data(resume_data, glossary_data, answer_book_data, settings_data) -> BaseData:
    return BaseData.model_validate(
        {"resume": resume_data, "glossary": glossary_data, "answer_book": answer_book_data, "settings": settings_data}
    )


class TestBaseData:
    def test_accepts_skills_present_in_glossary(self, resume_data, glossary_data, answer_book_data, settings_data):
        base_data = BaseData.model_validate(
            {
                "resume": resume_data,
                "glossary": glossary_data,
                "answer_book": answer_book_data,
                "settings": settings_data,
            }
        )

        assert "1 skills" in base_data.describe()

    def test_rejects_skill_missing_from_glossary(self, resume_data, glossary_data, answer_book_data, settings_data):
        resume_data["skills"].append({"term": "cobol", "years": 1, "tags": ["dev"]})

        with pytest.raises(ValidationError, match="sem termo correspondente no glossário: cobol"):
            BaseData.model_validate(
                {
                    "resume": resume_data,
                    "glossary": glossary_data,
                    "answer_book": answer_book_data,
                    "settings": settings_data,
                }
            )

    def test_accepting_english_jobs_requires_every_text_in_english(
        self, resume_data, glossary_data, answer_book_data, settings_data
    ):
        resume_data["experiences"][0]["role"] = {"pt": "Analista"}
        answer_book_data["answers"][0]["answer"] = {"pt": "Imediata"}

        with pytest.raises(ValidationError, match=r"cv_base\.experiences\[0\]\.role, respostas\.answers\[0\]\.answer"):
            base_data(resume_data, glossary_data, answer_book_data, settings_data)

    def test_portuguese_only_person_needs_no_english(self, resume_data, glossary_data, answer_book_data, settings_data):
        resume_data["experiences"][0]["role"] = {"pt": "Analista"}
        settings_data["filters"]["job_languages"] = ["pt"]

        data = base_data(resume_data, glossary_data, answer_book_data, settings_data)

        assert data.resume.experiences[0].role.in_locale(Locale.EN) == "Analista"

    def test_english_jobs_are_accepted_by_default(self, settings_data):
        assert AutomationSettings.model_validate(settings_data).filters.job_languages == [Locale.PT, Locale.EN]

import json

import pytest

from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.onboarding.onboarding import Onboarding
from job_applier.onboarding.profile_importer import ProfileImporter


class TestOnboarding:
    def test_the_interview_lists_the_areas_of_the_person_glossary(self, paths):
        text = Onboarding(paths.glossary, ProfileImporter(paths)).interview_text()

        assert "perguntas por vez" in text
        assert "dho" in text and "rs" in text

    def test_imports_the_pasted_profile(self, paths, profile_data):
        base_data = Onboarding(paths.glossary, ProfileImporter(paths)).import_profile(json.dumps(profile_data))

        assert base_data.resume.contact.full_name == "Ana Exemplo" and paths.answer_book.exists()

    def test_the_interview_needs_the_glossary(self, tmp_path, paths):
        with pytest.raises(DataFileNotFoundError):
            Onboarding(tmp_path / "sem-termos.json", ProfileImporter(paths)).interview_text()

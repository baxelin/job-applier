import json
from datetime import datetime
from pathlib import Path

import pytest

from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.onboarding.profile_importer import ProfileImporter
from job_applier.onboarding.resume_builder import ProfileError

MOMENT = datetime(2026, 12, 15, 16, 40, 5)


def write_profile(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "perfil.json"
    path.write_text(content, encoding="utf-8")
    return path


def importer(paths: BaseDataPaths) -> ProfileImporter:
    return ProfileImporter(paths, now=lambda: MOMENT)


class TestProfileImporter:
    def test_writes_resume_and_answers_that_the_program_loads(self, tmp_path, paths, profile_data):
        importer(paths).import_file(write_profile(tmp_path, json.dumps(profile_data)))

        base_data = BaseDataLoader(paths).load()
        assert base_data.resume.contact.full_name == "Ana Exemplo"
        assert base_data.answer_book.salary.default == 7000

    def test_keeps_a_copy_of_the_previous_files(self, tmp_path, paths, profile_data):
        paths.resume.parent.mkdir()
        paths.resume.write_text("cv antigo", encoding="utf-8")

        importer(paths).import_file(write_profile(tmp_path, json.dumps(profile_data)))

        backup = paths.resume.with_name("cv_base.antes-de-importar-2026-12-15_16-40-05.json")
        assert backup.read_text(encoding="utf-8") == "cv antigo"

    def test_writes_nothing_when_the_profile_has_problems(self, tmp_path, paths, profile_data):
        profile_data["skills"][0]["term"] = "inexistente"

        with pytest.raises(ProfileError):
            importer(paths).import_file(write_profile(tmp_path, json.dumps(profile_data)))

        assert not paths.resume.exists() and not paths.answer_book.exists()

    def test_explains_broken_json(self, tmp_path, paths):
        with pytest.raises(ProfileError) as error:
            importer(paths).import_file(write_profile(tmp_path, '{"contact": {'))

        assert "não está no formato JSON (linha 1" in error.value.problems[0]

    def test_imports_the_text_pasted_from_the_chat_with_the_code_fence(self, paths, profile_data):
        pasted = f"Aqui está o seu perfil:\n```json\n{json.dumps(profile_data, ensure_ascii=False)}\n```\nBoa sorte!"

        base_data = importer(paths).import_text(pasted)

        assert base_data.resume.contact.full_name == "Ana Exemplo" and paths.resume.exists()

    def test_explains_a_text_without_the_profile(self, paths):
        with pytest.raises(ProfileError, match="Não encontrei o perfil no texto"):
            importer(paths).import_text("Desculpe, não consegui montar o perfil.")

    def test_explains_a_missing_file(self, tmp_path, paths):
        with pytest.raises(ProfileError, match="Arquivo não encontrado"):
            importer(paths).import_file(tmp_path / "nao-existe.json")

    def test_accepts_the_byte_order_mark_of_windows_notepad(self, tmp_path, paths, profile_data):
        path = tmp_path / "perfil.json"
        path.write_text(json.dumps(profile_data), encoding="utf-8-sig")

        importer(paths).import_file(path)

        assert paths.resume.exists()

    def test_requires_english_texts_when_english_jobs_are_accepted(self, tmp_path, paths, profile_data):
        settings = json.loads(paths.settings.read_text(encoding="utf-8"))
        settings["filters"]["job_languages"] = ["pt", "en"]
        paths.settings.write_text(json.dumps(settings), encoding="utf-8")

        with pytest.raises(ProfileError) as error:
            importer(paths).import_file(write_profile(tmp_path, json.dumps(profile_data)))

        assert error.value.problems[0].startswith("Textos sem inglês")

    def test_reports_missing_file(self, tmp_path, paths):
        with pytest.raises(ProfileError) as error:
            importer(paths).import_file(tmp_path / "nao-existe.json")

        assert error.value.problems[0].startswith("Arquivo não encontrado")

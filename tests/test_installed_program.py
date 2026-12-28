import sys
from pathlib import Path

import pytest

from job_applier.installed_program import DocumentsFolder, InstalledProgram


class TestInstalledProgram:
    def test_running_from_python_keeps_the_arguments(self, tmp_path):
        program = InstalledProgram(frozen=False, documents=tmp_path)

        assert program.arguments(["buscar", "--max-vagas", "5"]) == ["buscar", "--max-vagas", "5"]
        assert not (tmp_path / "job-applier").exists()

    def test_double_click_opens_the_panel_with_the_data_outside_the_program(self, tmp_path):
        program = InstalledProgram(frozen=True, documents=tmp_path)

        assert program.arguments([]) == ["--pasta", str(tmp_path / "job-applier"), "painel"]
        assert (tmp_path / "job-applier").is_dir()

    def test_commands_run_in_the_data_folder(self, tmp_path):
        program = InstalledProgram(frozen=True, documents=tmp_path)

        assert program.arguments(["login"]) == ["--pasta", str(tmp_path / "job-applier"), "login"]

    def test_keeps_the_folder_chosen_by_the_panel(self, tmp_path):
        program = InstalledProgram(frozen=True, documents=tmp_path)

        assert program.arguments(["--pasta", "D:/outra", "buscar"]) == ["--pasta", "D:/outra", "buscar"]


class TestDocumentsFolder:
    @pytest.mark.skipif(sys.platform != "win32", reason="pasta conhecida do Windows")
    def test_finds_the_documents_folder_on_windows(self):
        folder = DocumentsFolder.locate()

        assert folder.is_absolute() and folder.is_dir()

    def test_falls_back_to_the_home_folder_elsewhere(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        assert DocumentsFolder.locate() == Path.home() / "Documents"

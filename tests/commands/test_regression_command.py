import pytest

from job_applier.commands.regression_command import RegressionCommand
from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator
from tests.conftest import PROJECT_ROOT
from tests.factories import LegacyDatabaseFile, job_row

EXAMPLE_PATHS = BaseDataPaths(
    resume=PROJECT_ROOT / "personal" / "cv_base.example.json",
    answer_book=PROJECT_ROOT / "personal" / "respostas.example.json",
    glossary=PROJECT_ROOT / "config" / "termos.json",
    settings=PROJECT_ROOT / "config" / "config.json",
)


@pytest.fixture
def command(legacy_database, tmp_path) -> RegressionCommand:
    legacy_database.add_jobs(job_row("Empresa X", "Dev Python", "Python e Docker", "https://www.linkedin.com/jobs/view/1/"))
    return RegressionCommand(
        BaseDataLoader(EXAMPLE_PATHS),
        lambda base_data: ResumeGenerator(base_data, ResumeArchive(tmp_path / "cvs")),
        legacy_database.path.parent,
    )


class TestRegressionCommand:
    def test_record_then_compare_finds_nothing_changed(self, command, capsys):
        assert command.run(RegressionCommand.RECORD, "base") == 0
        assert command.run(RegressionCommand.COMPARE, "base") == 0

        output = capsys.readouterr().out
        assert "Foto gravada" in output
        assert "Nada mudou: 1 vagas" in output

    def test_the_copies_made_before_updates_stay_out_of_the_snapshot(self, command, legacy_database, capsys):
        command.run(RegressionCommand.RECORD, "base")
        copy = LegacyDatabaseFile(legacy_database.path.parent / "copias-do-banco" / "job_applier_versao-7.db")
        copy.add_jobs(job_row("Empresa Y", "Dev Java", "Java", "https://www.linkedin.com/jobs/view/2/"))
        copy.add_questions("Você tem experiência com Java?")

        assert command.run(RegressionCommand.COMPARE, "base") == 0

    def test_compare_fails_and_lists_what_changed(self, command, legacy_database, capsys):
        command.run(RegressionCommand.RECORD, "base")
        legacy_database.add_jobs(job_row("Empresa Y", "Dev Java", "Java", "https://www.linkedin.com/jobs/view/2/"))

        assert command.run(RegressionCommand.COMPARE, "base") == 1

        output = capsys.readouterr().out
        assert "vagas > https://www.linkedin.com/jobs/view/2/: novo" in output
        assert "1 diferenças" in output

    def test_compare_without_a_recorded_snapshot_fails(self, command, capsys):
        assert command.run(RegressionCommand.COMPARE, "inexistente") == 1
        assert "regressao gravar inexistente" in capsys.readouterr().err

    def test_record_reports_invalid_base_data(self, legacy_database, tmp_path, capsys):
        broken = BaseDataLoader(BaseDataPaths.from_project_root(tmp_path / "sem-dados"))
        command = RegressionCommand(broken, lambda base_data: None, legacy_database.path.parent)

        assert command.run(RegressionCommand.RECORD, "base") == 1
        assert "Erro nos dados base" in capsys.readouterr().err

import json
import shutil

import pytest

from job_applier.cli import CommandLine
from job_applier.inhire.inhire_run import InHireAssistance, InHireRehearsal
from job_applier.linkedin.easy_apply_rehearsal import EasyApplyRehearsal
from job_applier.linkedin.easy_apply_submission import EasyApplySubmission
from job_applier.linkedin.job_scanner import JobScanner
from job_applier.linkedin.search_and_apply import SearchAndApply
from job_applier.run_activity import BrowserUse
from job_applier.runtime_environment import RuntimeEnvironment
from job_applier.storage.database import Database
from job_applier.storage.job_discovery_repository import SqliteJobDiscoveryRepository
from job_applier.storage.pending_jobs import RetryScope
from job_applier.storage.scan_run_repository import SqliteScanRunRepository
from job_applier.stop_request import StopRequestWatcher
from tests.conftest import PROJECT_ROOT


class TestCommandLine:
    def test_an_interrupted_command_says_so_and_returns_130(self, tmp_path, monkeypatch, capsys):
        def interrupt(self, parsed):
            raise KeyboardInterrupt

        monkeypatch.setattr(CommandLine, "_run_command", interrupt)

        assert CommandLine(project_root=tmp_path).run(["planilha"]) == CommandLine.INTERRUPTED
        assert "Execução interrompida." in capsys.readouterr().out

    def test_only_browser_commands_answer_the_stop_button(self, tmp_path):
        command_line = CommandLine(project_root=tmp_path)

        assert isinstance(command_line._stop_watcher("buscar-e-aplicar"), StopRequestWatcher)
        assert not isinstance(command_line._stop_watcher("painel"), StopRequestWatcher)

    @pytest.mark.parametrize("command", sorted(CommandLine.STOPPABLE_COMMANDS))
    def test_a_browser_command_is_refused_while_another_runs_in_the_folder(
        self, tmp_path, monkeypatch, capsys, command
    ):
        monkeypatch.setattr(CommandLine, "_run_command", lambda self, parsed: pytest.fail("não podia começar"))
        stop_request = CommandLine.stop_request_path(tmp_path)

        with self._browser_use(tmp_path).exclusive():
            stop_request.touch()
            exit_code = CommandLine(project_root=tmp_path).run([command])

        assert exit_code == 1
        assert "Já tem um comando rodando" in capsys.readouterr().err
        assert stop_request.exists(), "o pedido de parada é da outra execução"
        assert SqliteScanRunRepository(Database(tmp_path / "data" / "job_applier.db")).list_running() == []

    def test_a_database_that_cannot_be_copied_gives_a_simple_message(self, tmp_path, capsys, legacy_database):
        (tmp_path / "data" / "copias-do-banco").write_text("no lugar da pasta", encoding="utf-8")

        exit_code = CommandLine(project_root=tmp_path).run(["relatorio"])

        assert exit_code == 1
        error = capsys.readouterr().err
        assert "Não consegui salvar a cópia de segurança" in error and "Traceback" not in error
        assert legacy_database.user_version() == 0

    def test_other_commands_and_other_folders_are_not_blocked(self, tmp_path, monkeypatch):
        monkeypatch.setattr(CommandLine, "_run_command", lambda self, parsed: 0)
        other = tmp_path / "outra"
        other.mkdir()

        with self._browser_use(tmp_path).exclusive():
            assert CommandLine(project_root=tmp_path).run(["planilha"]) == 0
            assert CommandLine(project_root=tmp_path).run(["painel"]) == 0
            assert CommandLine(project_root=other).run(["buscar"]) == 0

    @pytest.mark.parametrize(
        "line", ["19/11 12:00:05 Pulada na lista, sem abrir: vaga 7 (empresa bloqueada: X)", "31/02 12:00:05 Pulada na lista, sem abrir: vaga 7 (x)"]
    )
    def test_the_panel_reads_the_old_logs_and_opens_even_when_they_are_broken(self, tmp_path, monkeypatch, line):
        monkeypatch.setattr("job_applier.cli.LocalWebServer.on_available_port", lambda app, port: "servidor")
        monkeypatch.setattr("job_applier.cli.WebCommand.run", lambda self: self._server_factory() != "servidor")
        logs = tmp_path / "data" / "logs"
        logs.mkdir(parents=True)
        (logs / "2026-11-19.log").write_text(line, encoding="utf-8")

        assert CommandLine(project_root=tmp_path).run(["painel"]) == 0

        skipped = SqliteJobDiscoveryRepository(Database(tmp_path / "data" / "job_applier.db")).list_skipped()
        assert len(skipped) == line.startswith("19/11")

    @staticmethod
    def _browser_use(root) -> BrowserUse:
        return BrowserUse(root / "data" / "execucoes", RuntimeEnvironment().name)

    def test_cv_command_requires_at_least_one_job(self):
        with pytest.raises(SystemExit):
            CommandLine().run(["cv"])

    def test_planilha_command_creates_spreadsheet_from_empty_database(self, tmp_path, capsys):
        exit_code = CommandLine(project_root=tmp_path).run(["planilha"])

        assert exit_code == 0
        assert (tmp_path / "data" / "candidaturas.xlsx").exists()
        assert (tmp_path / "data" / "job_applier.db").exists()

    def test_cv_command_reports_missing_base_data(self, tmp_path, capsys):
        job = tmp_path / "vaga.txt"
        job.write_text("Empresa: X\nVaga: Y\n---\nPython", encoding="utf-8")

        exit_code = CommandLine(project_root=tmp_path).run(["cv", str(job)])

        assert exit_code == 1
        assert "cv_base.json" in capsys.readouterr().err

    def test_relatorio_command_shows_the_summary_of_the_chosen_day(self, tmp_path, capsys):
        exit_code = CommandLine(project_root=tmp_path).run(["relatorio", "--data", "2026-11-18"])

        assert exit_code == 0
        output = capsys.readouterr().out
        assert "Resumo de 18/11/2026" in output
        assert "Nada esperando por você." in output

    def test_folder_option_keeps_the_data_of_another_person_in_that_folder(self, tmp_path, capsys):
        person = tmp_path / "perfis" / "pessoa"
        person.mkdir(parents=True)

        exit_code = CommandLine(project_root=tmp_path).run(["--pasta", str(person), "planilha"])

        assert exit_code == 0
        assert (person / "data" / "candidaturas.xlsx").exists()
        assert (person / "data" / "job_applier.db").exists()
        assert not (tmp_path / "data").exists()

    def test_folder_option_reads_the_base_data_of_that_folder(self, tmp_path, capsys):
        person = tmp_path / "pessoa"
        for source, target in (
            ("personal/cv_base.example.json", "personal/cv_base.json"),
            ("personal/respostas.example.json", "personal/respostas.json"),
            ("config/termos.json", "config/termos.json"),
            ("config/config.json", "config/config.json"),
        ):
            (person / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROJECT_ROOT / source, person / target)

        exit_code = CommandLine(project_root=tmp_path).run(["--pasta", str(person), "regressao", "gravar"])

        assert exit_code == 0
        snapshot = json.loads((person / "data" / "regressao" / "base.json").read_text(encoding="utf-8"))
        assert snapshot["dados_base"]["cv"]["contact"]["full_name"] == "Maria Exemplo"

    def test_folder_option_rejects_a_folder_that_does_not_exist(self, tmp_path, capsys):
        exit_code = CommandLine(project_root=tmp_path).run(["--pasta", str(tmp_path / "nada"), "planilha"])

        assert exit_code == 1
        assert "não existe" in capsys.readouterr().err
        assert not (tmp_path / "nada").exists()

    def test_regressao_command_requires_record_or_compare(self):
        with pytest.raises(SystemExit):
            CommandLine().run(["regressao", "apagar"])

    def test_regressao_command_reports_missing_base_data(self, tmp_path, capsys):
        exit_code = CommandLine(project_root=tmp_path).run(["regressao", "gravar"])

        assert exit_code == 1
        assert "cv_base.json" in capsys.readouterr().err

    def test_rehearsal_command_validates_the_data_before_opening_the_browser(self, tmp_path, capsys):
        exit_code = CommandLine(project_root=tmp_path).run(["ensaiar", "--max-vagas", "1"])

        assert exit_code == 1
        assert "cv_base.json" in capsys.readouterr().err


class TestCommandFactories:
    """Montam o scanner e o ensaio sem abrir o navegador: pegam erros de ligação entre os argumentos."""

    def test_scan_command_builds_the_scanner(self, tmp_path, example_base_data):
        command = CommandLine(project_root=tmp_path)._scan_command(max_jobs=3)

        assert isinstance(command._scanner_factory(example_base_data, object()), JobScanner)

    @pytest.mark.parametrize("retry", list(RetryScope))
    def test_rehearsal_command_builds_the_rehearsal(self, tmp_path, example_base_data, retry):
        command = CommandLine(project_root=tmp_path)._rehearsal_command(max_jobs=3, retry=retry)

        rehearsal = command._scanner_factory(example_base_data, object())

        assert isinstance(rehearsal, EasyApplyRehearsal)
        assert rehearsal._retry_pending is (retry is not RetryScope.NONE)

    @pytest.mark.parametrize("retry", list(RetryScope))
    def test_submission_command_builds_the_submission(self, tmp_path, example_base_data, retry):
        command = CommandLine(project_root=tmp_path)._submission_command(max_jobs=3, retry=retry)

        submission = command._scanner_factory(example_base_data, object())

        assert isinstance(submission, EasyApplySubmission)
        assert submission._retry_pending is (retry is not RetryScope.NONE)

    @pytest.mark.parametrize(("rehearsal", "kind"), [(True, InHireRehearsal), (False, InHireAssistance)])
    def test_inhire_command_hides_the_window_only_in_the_rehearsal(self, tmp_path, example_base_data, rehearsal, kind):
        command = CommandLine(project_root=tmp_path)._inhire_command(max_jobs=1, rehearsal=rehearsal, retry=RetryScope.ANSWERED)

        assert isinstance(command._scanner_factory(example_base_data, object()), kind)
        assert command._browser_factory()._headless is rehearsal

    def test_inhire_command_opens_one_job_by_default_and_answers_the_stop_button(self):
        assert CommandLine._parser().parse_args(["inhire"]).max_jobs == 1
        assert "inhire" in CommandLine.STOPPABLE_COMMANDS

    def test_search_and_apply_command_links_the_scanner_to_the_submission(self, tmp_path, example_base_data):
        command = CommandLine(project_root=tmp_path)._search_and_apply_command(max_jobs=3)

        run = command._scanner_factory(example_base_data, object())

        assert isinstance(run, SearchAndApply)
        assert run._scanner._on_easy_apply_resume == run._submission.apply_to
        assert run._scanner._max_jobs == 3

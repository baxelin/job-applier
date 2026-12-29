from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from job_applier.commands.scan_command import ScanCommand
from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.linkedin.job_scanner import ScanResult
from job_applier.models.job_application import ScanRun, ScanStatus
from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.run_activity import RunActivity
from job_applier.storage.scan_run_repository import SqliteScanRunRepository
from job_applier.termination import TerminationRequested
from tests.factories import database_for, tracker_for


class FakeBaseDataLoader:
    def __init__(self, base_data) -> None:
        self._base_data = base_data

    def load(self):
        return self._base_data


COMPLETED = ScanResult(ScanStatus.COMPLETED, "Fim.", jobs_seen=1, jobs_recorded=1)


class MissingBaseDataLoader:
    def load(self):
        raise DataFileNotFoundError(Path("personal/cv_base.json"))


class FakeScanner:
    def __init__(self, outcome) -> None:
        self._outcome = outcome

    def run(self) -> ScanResult:
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        return self._outcome

    def stopped(self, reason: str) -> ScanResult:
        return ScanResult(ScanStatus.STOPPED, f"{reason} Até ali: 7.", jobs_seen=7, jobs_recorded=5)


class FakeBrowserSession:
    def __init__(self) -> None:
        self.closed = False

    @contextmanager
    def open(self):
        try:
            yield "navegador"
        finally:
            self.closed = True


def command(tmp_path: Path, outcome, browser: FakeBrowserSession, base_data_loader) -> ScanCommand:
    return ScanCommand(
        base_data_loader,
        browser.open,
        lambda base_data, opened_browser: FakeScanner(outcome),
        SqliteScanRunRepository(database_for(tmp_path)),
        tracker_for(tmp_path),
        activity_for(tmp_path),
        now=lambda: datetime(2026, 10, 29, 9, 0, 0, 999),
    )


def activity_for(tmp_path: Path, environment: str = "windows") -> RunActivity:
    return RunActivity(tmp_path / "data" / "execucoes", environment)


def recorded_runs(tmp_path: Path):
    return SqliteScanRunRepository(database_for(tmp_path)).list_recent(10)


class TestScanCommand:
    def test_records_completed_run_and_updates_spreadsheet(self, example_base_data, tmp_path, capsys):
        browser = FakeBrowserSession()
        outcome = ScanResult(ScanStatus.COMPLETED, "Todas as buscas foram percorridas.", jobs_seen=3, jobs_recorded=3)

        exit_code = command(tmp_path, outcome, browser, FakeBaseDataLoader(example_base_data)).run()

        assert exit_code == 0
        assert browser.closed
        [run] = recorded_runs(tmp_path)
        assert (run.status, run.jobs_recorded, run.finished_at) == (ScanStatus.COMPLETED, 3, datetime(2026, 10, 29, 9))
        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Execuções"]
        assert sheet["C2"].value == "Concluída"
        assert "3 vagas vistas" in capsys.readouterr().out

    def test_stopped_run_returns_error_code_with_reason(self, example_base_data, tmp_path):
        outcome = ScanResult(ScanStatus.STOPPED, "Captcha", jobs_seen=1, jobs_recorded=1)

        exit_code = command(tmp_path, outcome, FakeBrowserSession(), FakeBaseDataLoader(example_base_data)).run()

        assert exit_code == 1
        assert recorded_runs(tmp_path)[0].reason == "Captcha"

    def test_ctrl_c_is_recorded_as_interrupted_by_the_user(self, example_base_data, tmp_path):
        browser = FakeBrowserSession()

        exit_code = command(tmp_path, KeyboardInterrupt(), browser, FakeBaseDataLoader(example_base_data)).run()

        assert exit_code == 1
        assert browser.closed
        assert recorded_runs(tmp_path)[0].reason == "Interrompida pelo usuário (Ctrl+C). Até ali: 7."

    def test_docker_stop_is_recorded_as_interrupted_by_the_system(self, example_base_data, tmp_path):
        browser = FakeBrowserSession()

        exit_code = command(tmp_path, TerminationRequested(), browser, FakeBaseDataLoader(example_base_data)).run()

        assert exit_code == 1
        assert browser.closed
        [run] = recorded_runs(tmp_path)
        assert (run.status, run.reason) == (ScanStatus.STOPPED, "Interrompida pelo sistema (docker stop). Até ali: 7.")

    def test_unexpected_error_is_recorded_and_raised(self, example_base_data, tmp_path):
        with pytest.raises(RuntimeError):
            command(tmp_path, RuntimeError("timeout"), FakeBrowserSession(), FakeBaseDataLoader(example_base_data)).run()

        assert recorded_runs(tmp_path)[0].reason == "Erro inesperado: RuntimeError('timeout') Até ali: 7."

    @pytest.mark.parametrize(
        "interruption", [KeyboardInterrupt(), TerminationRequested(), PdfExportError("Sem navegador.")], ids=repr
    )
    def test_interrupted_run_keeps_the_real_counts(self, example_base_data, tmp_path, interruption, capsys):
        command(tmp_path, interruption, FakeBrowserSession(), FakeBaseDataLoader(example_base_data)).run()

        [run] = recorded_runs(tmp_path)
        assert (run.status, run.jobs_seen, run.jobs_recorded) == (ScanStatus.STOPPED, 7, 5)
        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Execuções"]
        assert {7, 5} <= {cell.value for cell in sheet[2]}
        assert "7 vagas vistas, 5 registradas" in capsys.readouterr().out

    def test_interruption_before_the_work_starts_counts_nothing(self, example_base_data, tmp_path):
        @contextmanager
        def browser_that_never_opens():
            raise KeyboardInterrupt
            yield

        session = FakeBrowserSession()
        session.open = browser_that_never_opens

        command(tmp_path, None, session, FakeBaseDataLoader(example_base_data)).run()

        [run] = recorded_runs(tmp_path)
        assert (run.reason, run.jobs_seen) == ("Interrompida pelo usuário (Ctrl+C).", 0)

    def test_closes_old_runs_left_in_progress(self, example_base_data, tmp_path):
        runs = SqliteScanRunRepository(database_for(tmp_path))
        old = runs.save(ScanRun(started_at=datetime(2026, 10, 28, 9, 0)))

        command(tmp_path, COMPLETED, FakeBrowserSession(), FakeBaseDataLoader(example_base_data)).run()

        current, closed = recorded_runs(tmp_path)
        assert current.status is ScanStatus.COMPLETED
        assert (closed.id, closed.status, closed.finished_at) == (old.id, ScanStatus.STOPPED, None)
        assert "fechou sem registrar o fim" in closed.reason

    def test_does_not_close_a_run_that_is_still_going_in_another_window(self, example_base_data, tmp_path):
        runs = SqliteScanRunRepository(database_for(tmp_path))
        other = runs.save(ScanRun(started_at=datetime(2026, 10, 29, 8, 0)))

        with activity_for(tmp_path).running(other.id):
            command(tmp_path, COMPLETED, FakeBrowserSession(), FakeBaseDataLoader(example_base_data)).run()

        assert recorded_runs(tmp_path)[1].status is ScanStatus.RUNNING

    def test_missing_base_data_does_not_open_the_browser(self, tmp_path, capsys):
        browser = FakeBrowserSession()

        exit_code = command(tmp_path, None, browser, MissingBaseDataLoader()).run()

        assert exit_code == 1
        assert not browser.closed
        assert recorded_runs(tmp_path) == []

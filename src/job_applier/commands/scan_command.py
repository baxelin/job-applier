import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from job_applier.commands.refresh_report_command import RefreshReportCommand
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.linkedin.job_scanner import ScanResult
from job_applier.linkedin.linkedin_browser import JobPageBrowser
from job_applier.models.base_data import BaseData
from job_applier.models.job_application import ScanRun, ScanStatus
from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.run_activity import RunActivity
from job_applier.storage.application_tracker import ApplicationTracker
from job_applier.storage.scan_run_repository import ScanRunRepository
from job_applier.termination import TerminationRequested


class BrowserRun(Protocol):
    """Trabalho feito no navegador do início ao fim: a varredura, o ensaio ou o envio."""

    def run(self) -> ScanResult: ...

    def stopped(self, reason: str) -> ScanResult:
        """O resultado de quem foi interrompido no meio de run: o motivo e a contagem do que já foi feito."""
        ...


class ScanCommand[BrowserT: JobPageBrowser]:
    """Executa um trabalho no navegador (varredura, ensaio ou envio) e registra a execução com o motivo de término.

    A interrupção (Ctrl+C, botão Parar, docker stop) mantém a contagem do que já foi feito. Antes de começar, encerra
    as execuções antigas que ficaram "em andamento" porque o programa fechou sem registrar o fim, menos as que ainda
    rodam em outra janela (RunActivity).
    """

    _ABANDONED_REASON = (
        "O programa fechou sem registrar o fim (encerrado à força ou computador desligado); "
        "a contagem de vagas não foi salva."
    )

    def __init__(
        self,
        base_data_loader: BaseDataLoader,
        browser_factory: Callable[[], AbstractContextManager[BrowserT]],
        scanner_factory: Callable[[BaseData, BrowserT], BrowserRun],
        runs: ScanRunRepository,
        tracker: ApplicationTracker,
        activity: RunActivity,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._base_data_loader = base_data_loader
        self._browser_factory = browser_factory
        self._scanner_factory = scanner_factory
        self._runs = runs
        self._tracker = tracker
        self._activity = activity
        self._now = now

    def run(self) -> int:
        try:
            base_data = self._base_data_loader.load()
        except DataFileError as error:
            print(f"Erro nos dados base. {error}", file=sys.stderr)
            return 1

        self._close_abandoned_runs()
        run = self._runs.save(ScanRun(started_at=self._timestamp()))
        with self._activity.running(run.id):
            result = self._execute(run, base_data)
        return 0 if result.status is ScanStatus.COMPLETED else 1

    def _execute(self, run: ScanRun, base_data: BaseData) -> ScanResult:
        work: BrowserRun | None = None
        try:
            with self._browser_factory() as browser:
                work = self._scanner_factory(base_data, browser)
                result = work.run()
        except PdfExportError as error:
            result = self._stopped(work, str(error))
        except KeyboardInterrupt:
            result = self._stopped(work, "Interrompida pelo usuário (Ctrl+C).")
        except TerminationRequested:
            result = self._stopped(work, "Interrompida pelo sistema (docker stop).")
        except Exception as error:
            result = self._stopped(work, f"Erro inesperado: {error!r}")
            raise
        finally:
            self._finish(run, result)
        return result

    @staticmethod
    def _stopped(work: BrowserRun | None, reason: str) -> ScanResult:
        """Sem trabalho começado (o navegador nem abriu), não há o que contar."""
        return work.stopped(reason) if work else ScanResult(ScanStatus.STOPPED, reason, jobs_seen=0, jobs_recorded=0)

    def _close_abandoned_runs(self) -> None:
        """A hora do fim continua vazia, porque ninguém sabe qual foi."""
        for run in self._runs.list_running():
            if self._activity.is_abandoned(run.id):
                self._runs.save(
                    run.model_copy(update={"status": ScanStatus.STOPPED, "reason": self._ABANDONED_REASON})
                )

    def _finish(self, run: ScanRun, result: ScanResult) -> None:
        self._runs.save(
            run.model_copy(
                update={
                    "finished_at": self._timestamp(),
                    "status": result.status,
                    "reason": result.reason,
                    "jobs_seen": result.jobs_seen,
                    "jobs_recorded": result.jobs_recorded,
                }
            )
        )
        print(
            f"Execução {result.status}: {result.reason} "
            f"({result.jobs_seen} vagas vistas, {result.jobs_recorded} registradas)."
        )
        RefreshReportCommand(self._tracker).run()

    def _timestamp(self) -> datetime:
        return self._now().replace(microsecond=0)

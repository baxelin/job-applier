import argparse
import logging
import sqlite3
import sys
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from datetime import date
from pathlib import Path

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.app import Application
from job_applier.commands.daily_report_command import DailyReportCommand
from job_applier.commands.generate_resumes_command import GenerateResumesCommand
from job_applier.commands.import_profile_command import ImportProfileCommand
from job_applier.commands.interview_command import InterviewCommand
from job_applier.commands.login_command import LoginCommand
from job_applier.commands.refresh_report_command import RefreshReportCommand
from job_applier.commands.regression_command import RegressionCommand
from job_applier.commands.scan_command import BrowserRun, ScanCommand
from job_applier.commands.web_command import WebCommand
from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.cover_letter.cover_letter_store import CoverLetterStore
from job_applier.cover_letter.cover_letters import CoverLetters
from job_applier.cover_letter.letter_presentations import PresentationFile
from job_applier.execution_log import ExecutionLog
from job_applier.inhire.inhire_browser import InHireBrowser
from job_applier.inhire.inhire_run import InHireAssistance, InHireRehearsal, InHireRun
from job_applier.linkedin.browser_window import BrowserWindow
from job_applier.linkedin.easy_apply_filler import EasyApplyFiller
from job_applier.linkedin.easy_apply_rehearsal import EasyApplyRehearsal
from job_applier.linkedin.easy_apply_run import EasyApplyRun
from job_applier.linkedin.easy_apply_submission import EasyApplySubmission
from job_applier.linkedin.job_scanner import JobScanner
from job_applier.linkedin.linkedin_browser import JobBrowser, LinkedInBrowser
from job_applier.linkedin.pacer import Pacer
from job_applier.linkedin.search_and_apply import SearchAndApply
from job_applier.linkedin.search_log_recovery import SearchLogRecovery
from job_applier.matching.location_policy import LocationPolicy
from job_applier.models.automation_settings import AutomationSettings
from job_applier.models.base_data import BaseData
from job_applier.models.job_application import JobApplication
from job_applier.onboarding.onboarding import Onboarding
from job_applier.onboarding.profile_importer import ProfileImporter
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.reporting.statistics import StatisticsBuilder
from job_applier.reporting.study_guide import StudyGuideBuilder
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator
from job_applier.resume.resume_upload_file import ResumeUploadFileLoader
from job_applier.resume.saved_resumes import SavedResumes
from job_applier.run_activity import BrowserInUseError, BrowserUse, RunActivity
from job_applier.runtime_environment import RuntimeEnvironment
from job_applier.storage.application_repository import ApplicationRepository, SqliteApplicationRepository
from job_applier.storage.application_tracker import ApplicationTracker
from job_applier.storage.database import Database
from job_applier.storage.database_backups import DatabaseUpdateError
from job_applier.storage.excel_report_writer import ExcelReportWriter
from job_applier.storage.blocking_question_repository import SqliteBlockingQuestionRepository
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.company_responses import CompanyResponses
from job_applier.storage.job_discovery_repository import SqliteJobDiscoveryRepository
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.saved_job_search import SavedJobSearch
from job_applier.storage.pending_jobs import PendingJobs, RetryScope
from job_applier.storage.question_fields import QuestionFields
from job_applier.storage.report_refresher import ReportRefresher
from job_applier.storage.scan_run_repository import SqliteScanRunRepository
from job_applier.storage.search_progress_repository import SqliteSearchProgressRepository
from job_applier.storage.unknown_question_repository import SqliteUnknownQuestionRepository
from job_applier.storage.unreadable_job_repository import SqliteUnreadableJobRepository
from job_applier.stop_request import StopRequestWatcher
from job_applier.termination import TerminationRequested, TerminationSignal
from job_applier.web.answer_book_editor import AnswerBookEditor
from job_applier.web.answer_effects import AnswerEffects
from job_applier.web.command_runner import CommandRunner, ProgramLauncher
from job_applier.web.open_panel import OpenPanel
from job_applier.web.server import LocalWebServer
from job_applier.web.web_app import WebApp

logger = logging.getLogger(__name__)


class CommandLine:
    """Interpreta os argumentos e executa o comando escolhido (padrão: validar o ambiente e os dados).

    Tudo o que é de uma pessoa (personal/, config/, data/ e profile/) fica numa mesma pasta, a raiz do projeto
    por padrão. Com --pasta, outra pessoa usa o mesmo programa com os próprios dados, regras e login.
    """

    INTERRUPTED = 130
    STOPPABLE_COMMANDS = frozenset({"login", "buscar", "ensaiar", "aplicar", "buscar-e-aplicar", "inhire"})

    def __init__(self, project_root: Path | None = None) -> None:
        self._project_root = project_root or Path.cwd()
        self._data_dir = self._project_root / "data"
        self._activity_dir = self._data_dir / "execucoes"
        self._database = Database(self._data_dir / "job_applier.db")
        self._log = ExecutionLog(self._data_dir / "logs")

    def run(self, arguments: Sequence[str]) -> int:
        parsed = self._parser().parse_args(arguments)
        if parsed.folder is None:
            return self._execute(parsed)
        if not parsed.folder.is_dir():
            print(f"A pasta {parsed.folder} não existe.", file=sys.stderr)
            return 1
        return CommandLine(parsed.folder)._execute(parsed)

    def _execute(self, parsed: argparse.Namespace) -> int:
        self._log.configure()
        try:
            with TerminationSignal(), self._browser_use(parsed.command), self._stop_watcher(parsed.command):
                return self._run_command(parsed)
        except (BrowserInUseError, DatabaseUpdateError) as error:
            print(error, file=sys.stderr)
            return 1
        except (KeyboardInterrupt, TerminationRequested):
            print("Execução interrompida.")
            return self.INTERRUPTED
        finally:
            self._log.close()

    def _browser_use(self, command: str | None) -> AbstractContextManager[object]:
        """Vem antes do vigia da parada: o comando recusado não pode apagar o pedido feito para o outro."""
        return self._browser_lock().exclusive() if command in self.STOPPABLE_COMMANDS else nullcontext()

    def _browser_lock(self) -> BrowserUse:
        return BrowserUse(self._activity_dir, RuntimeEnvironment().name)

    def _stop_watcher(self, command: str | None) -> AbstractContextManager[object]:
        """Só os comandos que abrem o navegador atendem ao botão Parar da interface (o painel não pode se parar)."""
        if command not in self.STOPPABLE_COMMANDS:
            return nullcontext()
        return StopRequestWatcher(
            self.stop_request_path(self._project_root), discard_stale=not ProgramLauncher.launched_this_process()
        )

    @staticmethod
    def stop_request_path(project_root: Path) -> Path:
        """Arquivo que a interface cria para pedir que a execução em andamento pare."""
        return project_root / "data" / "parar.pedido"

    def _run_command(self, parsed: argparse.Namespace) -> int:
        match parsed.command:
            case "cv":
                return self._generate_resumes_command().run(parsed.paths)
            case "planilha":
                return RefreshReportCommand(self._tracker()).run()
            case "login":
                return self._login_command().run()
            case "relatorio":
                return self._daily_report_command().run(parsed.day)
            case "buscar":
                return self._then_report(self._scan_command(parsed.max_jobs).run())
            case "ensaiar":
                return self._then_report(self._rehearsal_command(parsed.max_jobs, parsed.retry).run())
            case "aplicar":
                return self._then_report(self._submission_command(parsed.max_jobs, parsed.retry).run())
            case "buscar-e-aplicar":
                return self._then_report(self._search_and_apply_command(parsed.max_jobs).run())
            case "inhire":
                return self._then_report(self._inhire_command(parsed.max_jobs, parsed.rehearsal, parsed.retry).run())
            case "regressao":
                return self._regression_command().run(parsed.action, parsed.name)
            case "entrevista":
                return InterviewCommand(self._paths().glossary, self._project_root / "entrevista.txt").run()
            case "importar":
                return ImportProfileCommand(ProfileImporter(self._paths())).run(parsed.profile)
            case "painel":
                return self._web_command(parsed.port).run()
            case _:
                return Application(base_data_loader=self._base_data_loader()).run()

    @staticmethod
    def _parser() -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog="job_applier", description="Candidatura automatizada a vagas.")
        parser.add_argument(
            "--pasta",
            dest="folder",
            type=Path,
            help="Pasta da pessoa, com personal/, config/, data/ e profile/ (padrão: a pasta atual).",
        )
        commands = parser.add_subparsers(dest="command")
        commands.add_parser("validar", help="Verifica o navegador e valida os dados base (padrão).")
        resume = commands.add_parser("cv", help="Gera CVs adaptados, registra no banco e atualiza a planilha.")
        resume.add_argument("paths", nargs="+", type=Path, metavar="vaga", help="Arquivo .txt ou pasta com vagas.")
        commands.add_parser("planilha", help="Recria data/candidaturas.xlsx a partir do banco.")
        commands.add_parser("login", help="Abre o LinkedIn para login manual (perfil persistente).")
        report = commands.add_parser("relatorio", help="Resumo do dia: enviadas, pendências e perguntas novas.")
        report.add_argument(
            "--data", dest="day", type=date.fromisoformat, metavar="AAAA-MM-DD", help="Outro dia (padrão: hoje)."
        )
        scan = commands.add_parser("buscar", help="Percorre as buscas do config.json e registra as vagas (sem aplicar).")
        scan.add_argument("--max-vagas", dest="max_jobs", type=int, help="Para depois de abrir N vagas.")
        rehearsal = commands.add_parser(
            "ensaiar", help="Preenche os formulários de Candidatura Simplificada e para antes de enviar."
        )
        rehearsal.add_argument(
            "--max-vagas", dest="max_jobs", type=int, default=20, help="Quantas vagas ensaiar (padrão: 20)."
        )
        CommandLine._add_retry_options(
            rehearsal, "Depois das vagas novas, tenta de novo as com erro e as que já têm resposta para as perguntas."
        )
        submission = commands.add_parser(
            "aplicar", help="Envia as candidaturas simplificadas, até o limite diário de envios do config.json."
        )
        submission.add_argument("--max-vagas", dest="max_jobs", type=int, help="Abre no máximo N vagas.")
        CommandLine._add_retry_options(
            submission,
            "Depois das vagas novas, tenta de novo as que já têm resposta para as perguntas (nunca as com erro).",
        )
        search_and_apply = commands.add_parser(
            "buscar-e-aplicar",
            help="Percorre as buscas e se candidata a cada vaga simplificada logo depois de gerar o CV.",
        )
        search_and_apply.add_argument("--max-vagas", dest="max_jobs", type=int, help="Para depois de abrir N vagas.")
        inhire = commands.add_parser(
            "inhire", help="Preenche vagas da InHire na janela do Firefox; você confere, anexa o CV e envia."
        )
        inhire.add_argument(
            "--max-vagas", dest="max_jobs", type=int, default=1, help="Quantas vagas abrir (padrão: 1)."
        )
        inhire.add_argument(
            "--ensaio", dest="rehearsal", action="store_true", help="Só preenche e guarda o print, sem janela e sem envio."
        )
        inhire.add_argument(
            "--repetir-todas", dest="retry", action="store_const", const=RetryScope.ALL, default=RetryScope.ANSWERED,
            help="Inclui também as vagas com pergunta ainda sem resposta.",
        )
        regression = commands.add_parser(
            "regressao", help="Grava ou compara a foto dos CVs e respostas gerados com as vagas salvas em data/."
        )
        regression.add_argument("action", choices=[RegressionCommand.RECORD, RegressionCommand.COMPARE])
        regression.add_argument("name", nargs="?", default="base", help="Nome da foto (padrão: base).")
        commands.add_parser("entrevista", help="Grava entrevista.txt, o roteiro para montar o perfil com uma IA de chat.")
        profile_import = commands.add_parser(
            "importar", help="Importa o perfil.json da entrevista: gera personal/cv_base.json e respostas.json."
        )
        profile_import.add_argument("profile", type=Path, metavar="perfil.json", help="Arquivo entregue pela IA.")
        web = commands.add_parser("painel", help="Abre a interface no navegador (painel e perguntas pendentes).")
        web.add_argument(
            "--porta",
            dest="port",
            type=int,
            help=f"Porta local (padrão: {LocalWebServer.DEFAULT_PORT} ou, se estiver ocupada, uma livre).",
        )
        return parser

    @staticmethod
    def _add_retry_options(command: argparse.ArgumentParser, answered_help: str) -> None:
        options = command.add_mutually_exclusive_group()
        options.add_argument(
            "--repetir-pendentes", dest="retry", action="store_const", const=RetryScope.ANSWERED, help=answered_help
        )
        options.add_argument(
            "--repetir-todas", dest="retry", action="store_const", const=RetryScope.ALL,
            help="O mesmo, com todas as pendentes de pergunta, inclusive as que ainda não têm resposta.",
        )
        command.set_defaults(retry=RetryScope.NONE)

    def _then_report(self, exit_code: int) -> int:
        """Depois de cada execução no navegador, o resumo do dia aparece no terminal."""
        print()
        self._daily_report_command().run()
        return exit_code

    def _web_command(self, port: int | None) -> WebCommand:
        runner = CommandRunner(
            ProgramLauncher(self._project_root),
            self.stop_request_path(self._project_root),
            browser_in_use=self._browser_lock().is_busy,
        )
        answers = AnswerBookEditor(self._paths().answer_book, self._base_data_loader())
        onboarding = Onboarding(self._paths().glossary, ProfileImporter(self._paths()))
        applications = SqliteApplicationRepository(self._database)
        report = ReportRefresher(self._tracker().refresh_report, is_busy=self._browser_lock().is_busy)
        app = WebApp(
            self._base_data_loader(),
            self._summary_builder(),
            answers,
            runner,
            onboarding,
            self._project_root,
            self._cover_letters(),
            SavedJobSearch(applications),
            applications,
            SavedResumes(self._project_root),
            JobMarker(
                SqliteJobMarkingRepository(self._database), applications, report, is_busy=self._browser_lock().is_busy
            ),
            CompanyResponses(self._company_responses(), applications, report),
            StatisticsBuilder(applications, self._discoveries()),
            StudyGuideBuilder(applications, self._base_data_loader()),
            self._pending_jobs(),
            QuestionFields(
                SqliteUnknownQuestionRepository(self._database), SqliteBlockingQuestionRepository(self._database)
            ),
            AnswerEffects(
                applications,
                self._pending_jobs(),
                lambda book: self._form_answerer(self._base_data_loader().load_with(book)),
            ),
            is_busy=self._browser_lock().is_busy,
        )

        def open_server() -> LocalWebServer:
            self._recover_old_searches()
            return LocalWebServer.on_available_port(app, port)

        return WebCommand(
            open_server,
            OpenPanel(self._activity_dir, RuntimeEnvironment().name),
            on_close=runner.shutdown,
        )

    def _recover_old_searches(self) -> None:
        """Só as estatísticas dependem disto: um log ilegível ou o banco ocupado não impede o painel de abrir."""
        try:
            SearchLogRecovery(self._data_dir / "logs", self._discoveries()).run()
        except (DatabaseUpdateError, sqlite3.Error, OSError, ValueError) as error:
            logger.warning("Não li as buscas antigas nos logs desta vez: %s", error)

    def _discoveries(self) -> SqliteJobDiscoveryRepository:
        return SqliteJobDiscoveryRepository(self._database)

    def _company_responses(self) -> SqliteCompanyResponseRepository:
        return SqliteCompanyResponseRepository(self._database)

    def _cover_letters(self) -> CoverLetters:
        return CoverLetters(
            self._base_data_loader(),
            PresentationFile(self._project_root / "personal" / "cartas.json"),
            CoverLetterStore(self._data_dir / "cartas"),
        )

    def _daily_report_command(self) -> DailyReportCommand:
        return DailyReportCommand(self._summary_builder())

    def _summary_builder(self) -> DailySummaryBuilder:
        return DailySummaryBuilder(
            SqliteApplicationRepository(self._database),
            SqliteUnknownQuestionRepository(self._database),
            self._company_responses(),
            self._pending_jobs(),
        )

    def _pending_jobs(self) -> PendingJobs:
        return PendingJobs(
            SqliteBlockingQuestionRepository(self._database),
            lambda: self._form_answerer(self._base_data_loader().load()),
        )

    def _retry_filter(self, scope: RetryScope) -> Callable[[list[JobApplication]], list[JobApplication]]:
        return list if scope is RetryScope.ALL else self._pending_jobs().without_unanswered

    def _generate_resumes_command(self) -> GenerateResumesCommand:
        return GenerateResumesCommand(self._base_data_loader(), self._resume_generator, self._tracker())

    def _regression_command(self) -> RegressionCommand:
        return RegressionCommand(self._base_data_loader(), self._resume_generator, self._data_dir)

    def _login_command(self) -> LoginCommand:
        timeout = self._base_data_loader().load().settings.scan.login_timeout_minutes
        return LoginCommand(self._browser, timeout, in_container=RuntimeEnvironment().in_container())

    def _scan_command(self, max_jobs: int | None) -> ScanCommand:
        tracker = self._tracker()

        def scanner_factory(base_data: BaseData, browser: JobBrowser) -> JobScanner:
            return self._scanner(base_data, browser, tracker, max_jobs)

        return self._browser_command(scanner_factory, tracker)

    def _search_and_apply_command(self, max_jobs: int | None) -> ScanCommand[LinkedInBrowser]:
        """A busca abre a vaga e gera o CV; o envio usa o mesmo navegador logo em seguida."""
        tracker = self._tracker()

        def factory(base_data: BaseData, browser: LinkedInBrowser) -> SearchAndApply:
            submission = EasyApplySubmission(
                *self._easy_apply_parts(base_data, browser, tracker, "envios"),
                daily_limit=base_data.settings.daily_submission_limit,
                location_policy=self._location_policy(base_data.settings),
            )
            scanner = self._scanner(base_data, browser, tracker, max_jobs, on_easy_apply_resume=submission.apply_to)
            return SearchAndApply(scanner, submission)

        return self._browser_command(factory, tracker)

    def _scanner(
        self,
        base_data: BaseData,
        browser: JobBrowser,
        tracker: ApplicationTracker,
        max_jobs: int | None,
        on_easy_apply_resume: Callable[[JobApplication], None] | None = None,
    ) -> JobScanner:
        return JobScanner(
            browser,
            base_data.settings,
            self._resume_generator(base_data),
            tracker,
            SqliteApplicationRepository(self._database),
            Pacer(base_data.settings),
            max_jobs=max_jobs,
            on_easy_apply_resume=on_easy_apply_resume,
            progress=SqliteSearchProgressRepository(self._database),
            unreadable=SqliteUnreadableJobRepository(self._database),
            discoveries=self._discoveries(),
        )

    def _rehearsal_command(self, max_jobs: int, retry: RetryScope) -> ScanCommand[LinkedInBrowser]:
        return self._easy_apply_command(
            "ensaios",
            lambda parts, settings: EasyApplyRehearsal(
                *parts,
                max_jobs=max_jobs,
                retry_pending=retry is not RetryScope.NONE,
                only_retryable=self._retry_filter(retry),
                location_policy=self._location_policy(settings),
            ),
        )

    def _submission_command(self, max_jobs: int | None, retry: RetryScope) -> ScanCommand[LinkedInBrowser]:
        return self._easy_apply_command(
            "envios",
            lambda parts, settings: EasyApplySubmission(
                *parts,
                max_jobs=max_jobs,
                daily_limit=settings.daily_submission_limit,
                retry_pending=retry is not RetryScope.NONE,
                only_retryable=self._retry_filter(retry),
                location_policy=self._location_policy(settings),
            ),
        )

    def _easy_apply_command(
        self, evidence_folder: str, build: Callable[[tuple, AutomationSettings], EasyApplyRun]
    ) -> ScanCommand[LinkedInBrowser]:
        """Ensaio e envio usam as mesmas peças; muda só o que acontece na tela final."""
        tracker = self._tracker()

        def factory(base_data: BaseData, browser: LinkedInBrowser) -> EasyApplyRun:
            return build(self._easy_apply_parts(base_data, browser, tracker, evidence_folder), base_data.settings)

        return self._browser_command(factory, tracker)

    def _easy_apply_parts(
        self, base_data: BaseData, browser: LinkedInBrowser, tracker: ApplicationTracker, evidence_folder: str
    ) -> tuple:
        pacer = Pacer(base_data.settings)
        return (
            browser,
            EasyApplyFiller(self._form_answerer(base_data), pacer),
            self._resume_files(base_data),
            tracker,
            SqliteApplicationRepository(self._database),
            pacer,
            self._data_dir / evidence_folder,
            base_data.settings.scan.max_consecutive_extraction_errors,
        )

    def _inhire_command(self, max_jobs: int, rehearsal: bool, retry: RetryScope) -> ScanCommand[InHireBrowser]:
        """No ensaio o Firefox roda sem janela, para ninguém enviar sem querer."""
        tracker = self._tracker()
        kind = InHireRehearsal if rehearsal else InHireAssistance
        in_docker = {"window": f"no Firefox que aparece em {LoginCommand.NOVNC_URL}"}
        options = in_docker if RuntimeEnvironment().in_container() and not rehearsal else {}

        def factory(base_data: BaseData, browser: InHireBrowser) -> InHireRun:
            return kind(
                browser=browser,
                answerer=self._form_answerer(base_data),
                contact=base_data.resume.contact,
                resumes=self._resume_files(base_data),
                tracker=tracker,
                applications=SqliteApplicationRepository(self._database),
                pacer=Pacer(base_data.settings),
                evidence_dir=self._data_dir / ("ensaios" if rehearsal else "envios"),
                max_consecutive_failures=base_data.settings.scan.max_consecutive_extraction_errors,
                max_jobs=max_jobs,
                only_retryable=self._retry_filter(retry),
                **options,
            )

        return self._browser_command(
            factory, tracker, lambda: InHireBrowser(self._data_dir / "debug", headless=rehearsal)
        )

    def _form_answerer(self, base_data: BaseData) -> FormAnswerer:
        return FormAnswerer(
            base_data.answer_book,
            base_data.resume,
            base_data.glossary,
            location_policy=self._location_policy(base_data.settings),
        )

    def _resume_files(self, base_data: BaseData) -> ResumeUploadFileLoader:
        return ResumeUploadFileLoader(self._project_root, base_data.resume.contact, self._resume_generator(base_data))

    @staticmethod
    def _location_policy(settings: AutomationSettings) -> LocationPolicy:
        return LocationPolicy(settings.filters.on_site_cities)

    def _browser_command[BrowserT: BrowserWindow](
        self,
        factory: Callable[[BaseData, BrowserT], BrowserRun],
        tracker: ApplicationTracker,
        browser_factory: Callable[[], BrowserT] | None = None,
    ) -> ScanCommand[BrowserT]:
        return ScanCommand(
            self._base_data_loader(),
            browser_factory or self._browser,
            factory,
            SqliteScanRunRepository(self._database),
            tracker,
            RunActivity(self._activity_dir, RuntimeEnvironment().name),
        )

    def _browser(self) -> LinkedInBrowser:
        return LinkedInBrowser(self._project_root / "profile", self._data_dir / "debug")

    def _resume_generator(self, base_data: BaseData) -> ResumeGenerator:
        return ResumeGenerator(base_data, ResumeArchive(self._data_dir / "cvs"))

    def _base_data_loader(self) -> BaseDataLoader:
        return BaseDataLoader(self._paths())

    def _paths(self) -> BaseDataPaths:
        return BaseDataPaths.from_project_root(self._project_root)

    def _tracker(self) -> ApplicationTracker:
        return ApplicationTracker(
            SqliteApplicationRepository(self._database),
            SqliteUnknownQuestionRepository(self._database),
            SqliteBlockingQuestionRepository(self._database),
            SqliteScanRunRepository(self._database),
            self._company_responses(),
            ExcelReportWriter(self._data_dir / "candidaturas.xlsx", self._project_root),
            self._project_root,
        )

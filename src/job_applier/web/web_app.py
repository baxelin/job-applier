import logging
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from jinja2 import Environment, FileSystemLoader, select_autoescape

from job_applier.answering.option_matcher import OptionMatcher
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.cover_letter.cover_letters import CoverLetters
from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.form_field import FieldOption
from job_applier.models.job_application import UnknownQuestion
from job_applier.onboarding.onboarding import Onboarding
from job_applier.onboarding.resume_builder import ProfileError
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.reporting.statistics import StatisticsBuilder
from job_applier.reporting.study_guide import StudyGuideBuilder
from job_applier.resume.saved_resumes import SavedResumes
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.company_responses import CompanyResponses
from job_applier.storage.database_backups import DatabaseUpdateError
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.pending_jobs import PendingJobs
from job_applier.storage.saved_job_search import SavedJobSearch
from job_applier.storage.question_fields import QuestionFields
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor, AnswerChangedError
from job_applier.web.answer_effects import AnswerEffects
from job_applier.web.answer_pages import AnswerPages
from job_applier.web.command_runner import CommandRunner, RunnerError
from job_applier.web.company_response_pages import CompanyResponsePages
from job_applier.web.cover_letter_pages import CoverLetterPages
from job_applier.web.http import Request, Response
from job_applier.web.job_marking_pages import JobMarkingPages
from job_applier.web.job_pages import JobPages
from job_applier.web.router import Router
from job_applier.web.statistics_pages import StatisticsPages
from job_applier.web.study_pages import StudyPages
from job_applier.web.web_link import WebLink

logger = logging.getLogger(__name__)


class WebApp:
    """Interface no navegador: painel do dia, perfil (onboarding), botões para rodar os comandos,
    vagas, estatísticas, o que estudar, perguntas que travam vagas, respostas e cartas de apresentação."""

    TEMPLATES_DIR = Path(__file__).parent / "templates"
    OPTION_TRANSLATIONS = {"Yes": "Sim", "No": "Não"}

    def __init__(
        self,
        base_data_loader: BaseDataLoader,
        summary_builder: DailySummaryBuilder,
        answer_editor: AnswerBookEditor,
        runner: CommandRunner,
        onboarding: Onboarding,
        data_folder: Path,
        cover_letters: CoverLetters,
        saved_jobs: SavedJobSearch,
        applications: ApplicationRepository,
        saved_resumes: SavedResumes,
        marker: JobMarker,
        company_responses: CompanyResponses,
        statistics: StatisticsBuilder,
        study_guide: StudyGuideBuilder,
        pending_jobs: PendingJobs,
        question_fields: QuestionFields,
        answer_effects: AnswerEffects,
        is_busy: Callable[[], bool],
        today: Callable[[], date] = date.today,
    ) -> None:
        self._data_folder = data_folder
        self._base_data_loader = base_data_loader
        self._runner = runner
        self._onboarding = onboarding
        self._summary_builder = summary_builder
        self._answer_editor = answer_editor
        self._today = today
        self._is_busy = is_busy
        self._templates = Environment(
            loader=FileSystemLoader(self.TEMPLATES_DIR), autoescape=select_autoescape(["html"])
        )
        self._templates.filters["option_label"] = self._option_label
        self._templates.filters["chosen_options"] = self._chosen_options
        self._templates.filters["web_link"] = WebLink.safe
        self._router = Router()
        self._router.get("/", self._dashboard)
        self._router.get("/perguntas", self._questions)
        self._router.post("/perguntas", self._answer_question)
        self._router.get("/perfil", self._profile_page)
        self._router.post("/perfil", self._import_profile)
        self._router.get("/executar", self._run_page)
        self._router.post("/executar", self._start_command)
        self._router.post("/executar/parar", self._stop_command)
        self._router.get("/executar/andamento", self._command_progress)
        self._router.get("/estilo.css", self._stylesheet)
        AnswerPages(
            answer_editor, question_fields, answer_effects, base_data_loader, is_busy, self._page_with_menu
        ).register(self._router)
        CoverLetterPages(cover_letters, saved_jobs, self._page_with_menu).register(self._router)
        JobPages(
            applications, saved_resumes, base_data_loader, study_guide, pending_jobs, self._page_with_menu, today
        ).register(self._router)
        StatisticsPages(statistics, base_data_loader, self._page_with_menu, today).register(self._router)
        StudyPages(study_guide, base_data_loader, self._page_with_menu).register(self._router)
        JobMarkingPages(marker, self._page_with_menu).register(self._router)
        CompanyResponsePages(company_responses, self._page_with_menu).register(self._router)

    def __call__(self, request: Request) -> Response:
        try:
            return self._router.dispatch(request)
        except DatabaseUpdateError as error:
            logger.error("%s", error)
            return self._page("banco.html", status=503, summary=None, problem=str(error))

    def _dashboard(self, request: Request) -> Response:
        summary = self._summary_builder.build(self._today())
        return self._page(
            "painel.html", summary=summary, profile=self._profile_status(), response_labels=ApplicationLabels.RESPONSE
        )

    def _questions(self, request: Request) -> Response:
        return self._questions_page(saved=request.query.get("salva"), running="rodando" in request.query)

    def _questions_page(self, status: int = 200, **context: object) -> Response:
        return self._page_with_menu("perguntas.html", status, **context)

    def _answer_question(self, request: Request) -> Response:
        question, typed = request.form.get("question", ""), request.form.get("answer", "")
        pending = self._pending_question(question)
        try:
            self._answer_editor.add(
                question,
                typed,
                pending.field_kind if pending else None,
                pending.max_length if pending else None,
                request.form.get("version", ""),
            )
        except AnswerBookEditError as error:
            return self._questions_page(400, error=str(error), failed_question=question, typed=typed)
        except AnswerChangedError:
            message = "Esta pergunta foi respondida ou mudou depois que você abriu a página. Nada foi gravado agora."
            return self._questions_page(409, error=message, failed_question=question, typed=typed)
        notice = {"salva": question, **({"rodando": "1"} if self._is_busy() else {})}
        return Response.redirect(f"/perguntas?{urlencode(notice)}")

    def _pending_question(self, question: str) -> UnknownQuestion | None:
        """O que se sabe do campo em que a pergunta apareceu; None quando ela já não trava nenhuma vaga."""
        summary = self._summary_builder.build(self._today())
        listed = (*summary.open_questions, *summary.answered_questions)
        return next((item for item in listed if item.question == question), None)

    def _profile_page(self, request: Request) -> Response:
        return self._render_profile_page(imported=request.query.get("importado") == "1")

    def _import_profile(self, request: Request) -> Response:
        content = request.form.get("profile", "")
        try:
            self._onboarding.import_profile(content)
        except ProfileError as error:
            return self._render_profile_page(problems=error.problems, pasted=content)
        except DataFileError as error:
            return self._render_profile_page(problems=[str(error)], pasted=content)
        return Response.redirect("/perfil?importado=1")

    def _render_profile_page(self, imported: bool = False, problems: Sequence[str] = (), pasted: str = "") -> Response:
        try:
            interview, interview_error = self._onboarding.interview_text(), None
        except DataFileError as error:
            interview, interview_error = "", str(error)
        return self._page(
            "perfil.html",
            summary=self._summary_builder.build(self._today()),
            profile=self._profile_status(),
            interview=interview,
            interview_error=interview_error,
            imported=imported,
            problems=problems,
            pasted=pasted,
        )

    def _run_page(self, request: Request) -> Response:
        return self._page(
            "executar.html",
            summary=self._summary_builder.build(self._today()),
            actions=CommandRunner.ACTIONS,
            progress=self._runner.progress(),
            error=request.query.get("erro"),
        )

    def _start_command(self, request: Request) -> Response:
        try:
            self._runner.start(request.form.get("action", ""), self._max_jobs(request.form.get("max_jobs", "")))
        except RunnerError as error:
            return Response.redirect(f"/executar?{urlencode({'erro': str(error)})}")
        return Response.redirect("/executar")

    def _stop_command(self, request: Request) -> Response:
        self._runner.stop()
        return Response.redirect("/executar")

    def _command_progress(self, request: Request) -> Response:
        since = request.query.get("desde", "0")
        return Response.json(self._runner.progress(int(since) if since.isdigit() else 0).to_json())

    @staticmethod
    def _max_jobs(text: str) -> int | None:
        text = text.strip()
        if not text:
            return None
        if not text.isdigit():
            raise RunnerError("O número de vagas precisa ser um número inteiro, como 20.")
        return int(text)

    def _stylesheet(self, request: Request) -> Response:
        return Response.text((self.TEMPLATES_DIR / "estilo.css").read_text(encoding="utf-8"), "text/css; charset=utf-8")

    def _profile_status(self) -> dict[str, str | bool]:
        try:
            status = {"ok": True, "text": self._base_data_loader.load().describe()}
        except DataFileError as error:
            status = {"ok": False, "text": str(error)}
        return {**status, "folder": str(self._data_folder.resolve())}

    @classmethod
    def _option_label(cls, option: str) -> str:
        """Texto do botão: Sim/Não no lugar de Yes/No, que aparecem até em formulários em português."""
        return cls.OPTION_TRANSLATIONS.get(option, option)

    @staticmethod
    def _chosen_options(options: Sequence[str], answer: str) -> list[str]:
        """As opções que a resposta gravada marca, pela mesma regra que preenche o formulário."""
        fields = [FieldOption(label=label, control=label) for label in options]
        return [option.label for option in OptionMatcher().pick_many(fields, [answer])]

    def _page_with_menu(self, name: str, status: int = 200, **context: object) -> Response:
        """Página com o resumo do dia, de onde o menu tira o número de perguntas pendentes."""
        summary = self._summary_builder.build(self._today())
        return self._page(name, status, summary=summary, **context)

    def _page(self, name: str, status: int = 200, **context: object) -> Response:
        return Response.html(self._templates.get_template(name).render(**context), status)

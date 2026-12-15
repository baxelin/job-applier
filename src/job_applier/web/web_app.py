from collections.abc import Callable
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from jinja2 import Environment, FileSystemLoader, select_autoescape

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor
from job_applier.web.http import Request, Response
from job_applier.web.router import Router


class WebApp:
    """Interface no navegador: painel com a situação do dia e as perguntas que travam vagas para responder."""

    TEMPLATES_DIR = Path(__file__).parent / "templates"

    def __init__(
        self,
        base_data_loader: BaseDataLoader,
        summary_builder: DailySummaryBuilder,
        answer_editor: AnswerBookEditor,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._base_data_loader = base_data_loader
        self._summary_builder = summary_builder
        self._answer_editor = answer_editor
        self._today = today
        self._templates = Environment(
            loader=FileSystemLoader(self.TEMPLATES_DIR), autoescape=select_autoescape(["html"])
        )
        self._router = Router()
        self._router.get("/", self._dashboard)
        self._router.get("/perguntas", self._questions)
        self._router.post("/perguntas", self._answer_question)
        self._router.get("/estilo.css", self._stylesheet)

    def __call__(self, request: Request) -> Response:
        return self._router.dispatch(request)

    def _dashboard(self, request: Request) -> Response:
        summary = self._summary_builder.build(self._today())
        return self._page("painel.html", summary=summary, profile=self._profile_status())

    def _questions(self, request: Request) -> Response:
        summary = self._summary_builder.build(self._today())
        return self._page(
            "perguntas.html",
            summary=summary,
            saved=request.query.get("salva"),
            error=request.query.get("erro"),
            failed_question=request.query.get("pergunta"),
        )

    def _answer_question(self, request: Request) -> Response:
        question = request.form.get("question", "")
        try:
            self._answer_editor.add(question, request.form.get("answer", ""))
        except AnswerBookEditError as error:
            return Response.redirect(f"/perguntas?{urlencode({'erro': str(error), 'pergunta': question})}")
        except FileNotFoundError:
            message = "Ainda não existe respostas.json: faça o onboarding (entrevista e importar) antes."
            return Response.redirect(f"/perguntas?{urlencode({'erro': message, 'pergunta': question})}")
        return Response.redirect(f"/perguntas?{urlencode({'salva': question})}")

    def _stylesheet(self, request: Request) -> Response:
        return Response.text((self.TEMPLATES_DIR / "estilo.css").read_text(encoding="utf-8"), "text/css; charset=utf-8")

    def _profile_status(self) -> dict[str, str | bool]:
        try:
            return {"ok": True, "text": self._base_data_loader.load().describe()}
        except DataFileError as error:
            return {"ok": False, "text": str(error)}

    def _page(self, name: str, **context: object) -> Response:
        return Response.html(self._templates.get_template(name).render(**context))

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlencode

from job_applier.config.json_model_loader import DataFileError, DataFileNotFoundError
from job_applier.cover_letter.cover_letter import CoverLetter
from job_applier.cover_letter.cover_letter_writer import UnsupportedLanguageError
from job_applier.cover_letter.cover_letters import (
    CoverLetters,
    EditedLetterError,
    LetterAlreadyExistsError,
    LetterChangedError,
    LetterTextError,
)
from job_applier.cover_letter.letter_presentations import LetterPresentations, PresentationText
from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.storage.saved_job_search import SavedJobSearch
from job_applier.web.cover_letter_form import CoverLetterForm
from job_applier.web.http import Request, Response
from job_applier.web.router import Handler, Router


@dataclass(frozen=True)
class OpenedLetter:
    """A carta e a versão dela que estavam na página enviada."""

    id: str
    version: str


class CoverLetterPages:
    """Telas das cartas de apresentação: lista, nova carta, edição, PDF e textos de apresentação."""

    _MESSAGES = {
        "gerada": "Carta gerada. Leia, ajuste o que quiser e gere o PDF.",
        "salva": "Carta salva.",
        "pdf": "PDF pronto.",
    }

    def __init__(self, letters: CoverLetters, saved_jobs: SavedJobSearch, render: Callable[..., Response]) -> None:
        self._letters = letters
        self._saved_jobs = saved_jobs
        self._render = render

    def register(self, router: Router) -> None:
        router.get("/cartas", self._explained(self._list))
        router.get("/cartas/nova", self._explained(self._new))
        router.post("/cartas/nova", self._explained(self._create))
        router.get("/cartas/editar", self._explained(self._edit))
        router.post("/cartas/salvar", self._explained(self._save))
        router.post("/cartas/gerar-de-novo", self._explained(self._regenerate))
        router.post("/cartas/pdf", self._explained(self._export))
        router.get("/cartas/pdf", self._explained(self._download))
        router.get("/cartas/apresentacao", self._explained(self._presentations))
        router.post("/cartas/apresentacao", self._explained(self._save_presentations))

    def _explained(self, handler: Handler) -> Handler:
        """Troca o erro nos arquivos da pessoa por uma página que diz o que falta."""

        def handle(request: Request) -> Response:
            try:
                return handler(request)
            except DataFileError as error:
                return self._render("cartas_erro.html", problem=str(error))

        return handle

    def _list(self, request: Request) -> Response:
        self._letters.areas()
        return self._render(
            "cartas.html",
            letters=self._letters.all(),
            unreadable=self._letters.unreadable_files(),
            has_presentations=bool(self._letters.presentations().presentations),
        )

    def _new(self, request: Request) -> Response:
        search = request.query.get("busca", "").strip()
        return self._form_page(
            self._initial_form(request), search=search, found=self._saved_jobs.find(search) if search else None
        )

    def _initial_form(self, request: Request) -> CoverLetterForm:
        if job := self._saved_jobs.by_id(request.query.get("vaga", "")):
            return CoverLetterForm.from_job(job)
        if letter := self._opened(request.query.get("carta", "")):
            return CoverLetterForm.from_letter(letter)
        return CoverLetterForm()

    def _create(self, request: Request) -> Response:
        form = CoverLetterForm.from_request(request.form)
        if problems := form.problems():
            return self._form_page(form, problems=problems)
        try:
            letter = self._letters.create(form.to_request(), replace="replace" in request.form)
        except LetterAlreadyExistsError as error:
            return self._form_page(form, existing=error.letter)
        except UnsupportedLanguageError as error:
            return self._form_page(form, problems=[str(error)])
        return self._to_editor(letter, "gerada")

    def _form_page(self, form: CoverLetterForm, **context: object) -> Response:
        return self._render("carta_nova.html", form=form, accepts_english=self._letters.accepts_english(), **context)

    def _edit(self, request: Request) -> Response:
        letter = self._opened(request.query.get("id", ""))
        if letter is None:
            return self._not_found()
        return self._editor(letter, message=self._MESSAGES.get(request.query.get("aviso", "")))

    def _save(self, request: Request) -> Response:
        return self._with_typed_text(request, lambda letter: self._to_editor(letter, "salva"))

    def _export(self, request: Request) -> Response:
        """Salva o que está na tela e gera o PDF desse texto."""

        def export(letter: CoverLetter) -> Response:
            try:
                return self._to_editor(self._letters.export_pdf(letter), "pdf")
            except PdfExportError as error:
                return self._editor(letter, problem=f"A carta foi salva, mas o PDF não foi gerado. {error}")

        return self._with_typed_text(request, export)

    def _with_typed_text(self, request: Request, then: Callable[[CoverLetter], Response]) -> Response:
        opened, typed = self._opened_letter(request), request.form.get("letter", "")
        current = self._opened(opened.id)
        if current is None:
            return self._not_found()
        try:
            saved = self._letters.save(opened, typed)
        except LetterTextError as error:
            return self._editor(current, problem=str(error), typed=typed)
        except LetterChangedError:
            return self._editor(
                current,
                problem="Esta carta mudou em outra aba depois que você abriu esta página, então nada foi salvo. O texto "
                "abaixo é o que você digitou aqui. Se salvar agora, ele substitui o da outra aba.",
                typed=typed,
            )
        return then(saved)

    def _regenerate(self, request: Request) -> Response:
        opened = self._opened_letter(request)
        current = self._opened(opened.id)
        if current is None:
            return self._not_found()
        try:
            letter = self._letters.regenerate(opened, confirmed="confirmed" in request.form)
        except EditedLetterError:
            return self._editor(current, confirm_regeneration=True)
        except LetterChangedError:
            return self._editor(
                current, problem="Esta carta mudou em outra aba. Confira o texto atual antes de gerar de novo."
            )
        return self._to_editor(letter, "gerada")

    def _download(self, request: Request) -> Response:
        letter = self._opened(request.query.get("id", ""))
        if letter is None:
            return self._not_found()
        try:
            pdf = self._letters.pdf(letter)
        except DataFileNotFoundError:
            return self._not_found("O PDF desta carta não está mais na pasta. Abra a carta e gere outro.")
        return Response.pdf(pdf.content, pdf.name, inline="ver" in request.query)

    def _presentations(self, request: Request) -> Response:
        return self._render(
            "cartas_apresentacao.html",
            areas=self._letters.areas(),
            texts=self._letters.presentations().presentations,
            accepts_english=self._letters.accepts_english(),
            saved="salvo" in request.query,
        )

    def _save_presentations(self, request: Request) -> Response:
        def typed(name: str) -> str | None:
            return request.form.get(name, "").replace("\r\n", "\n").strip() or None

        texts = {
            area.id: PresentationText(pt=typed(f"pt_{area.id}"), en=typed(f"en_{area.id}"))
            for area in self._letters.areas()
        }
        self._letters.save_presentations(LetterPresentations(presentations=texts))
        return Response.redirect("/cartas/apresentacao?salvo=1")

    def _opened(self, letter_id: str) -> CoverLetter | None:
        try:
            return self._letters.get(letter_id)
        except DataFileNotFoundError:
            return None

    @staticmethod
    def _opened_letter(request: Request) -> OpenedLetter:
        return OpenedLetter(request.form.get("id", ""), request.form.get("version", ""))

    def _editor(self, letter: CoverLetter, typed: str | None = None, **context: object) -> Response:
        return self._render(
            "carta_editar.html", letter=letter, text=letter.text if typed is None else typed,
            unsaved=typed is not None, **context,
        )

    @staticmethod
    def _to_editor(letter: CoverLetter, message: str) -> Response:
        return Response.redirect(f"/cartas/editar?{urlencode({'id': letter.id, 'aviso': message})}")

    def _not_found(self, problem: str = "Carta não encontrada.") -> Response:
        return self._render("cartas_erro.html", status=404, problem=problem, missing=True)

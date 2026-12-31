from collections.abc import Callable, Mapping
from urllib.parse import urlencode

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.answer_book import Answer, AnswerBook
from job_applier.models.base import Locale
from job_applier.models.job_application import UnknownQuestion
from job_applier.storage.question_fields import QuestionFields
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor, AnswerChangedError
from job_applier.web.answer_effects import AnswerEffects
from job_applier.web.answer_list import AnswerList
from job_applier.web.http import Request, Response
from job_applier.web.router import Router


class AnswerPages:
    """Tela Respostas: rever todas, editar o texto e apagar as dadas no painel. Só os formulários (POST) mudam algo.

    Um comando em andamento não impede a mudança: ele leu as respostas ao começar, e a tela avisa.
    """

    PATH = "/respostas"
    EDIT_PATH = "/respostas/editar"
    DELETE_PATH = "/respostas/apagar"

    def __init__(
        self,
        editor: AnswerBookEditor,
        fields: QuestionFields,
        effects: AnswerEffects,
        base_data_loader: BaseDataLoader,
        is_busy: Callable[[], bool],
        render: Callable[..., Response],
    ) -> None:
        self._editor = editor
        self._fields = fields
        self._effects = effects
        self._base_data_loader = base_data_loader
        self._is_busy = is_busy
        self._render = render

    def register(self, router: Router) -> None:
        router.get(self.PATH, self._list)
        router.get(self.EDIT_PATH, self._edit_page)
        router.post(self.EDIT_PATH, self._edit)
        router.get(self.DELETE_PATH, self._delete_page)
        router.post(self.DELETE_PATH, self._delete)

    def _list(self, request: Request) -> Response:
        return self._list_page(request.query)

    def _list_page(self, query: Mapping[str, str], status: int = 200, **context: object) -> Response:
        try:
            answers = AnswerList(self._editor.read(), query.get("busca", ""))
        except AnswerBookEditError as error:
            return self._render("respostas.html", status, answers=None, **{"problem": str(error), **context})
        returned = query.get("voltaram", "")
        return self._render(
            "respostas.html", status, answers=answers, saved=query.get("salva"), deleted=query.get("apagada"),
            waiting_again=int(returned) if returned.isdecimal() else 0, running="rodando" in query, **context,
        )

    def _edit_page(self, request: Request) -> Response:
        answer = self._find(request.query)
        return self._form_page(answer) if answer else self._not_found()

    def _form_page(
        self, answer: Answer, status: int = 200, typed: Mapping[str, str] | None = None, **context: object
    ) -> Response:
        texts = answer.answer
        return self._render(
            "resposta_editar.html",
            status,
            answer=answer,
            field=self._field(answer),
            single_text=DirectAnswer.has_single_text(answer),
            asks_english=self._asks_english(answer),
            text=typed.get("answer", "") if typed else texts.pt if texts else "",
            english=typed.get("english", "") if typed else (texts.en or "") if texts else "",
            **context,
        )

    def _edit(self, request: Request) -> Response:
        form = request.form
        answer = self._find(form)
        if answer is None:
            return self._gone(form)
        try:
            before = self._editor.read()
            if answer.answer is None and "confirmed" not in form:
                raise AnswerBookEditError("Marque que entendeu o aviso antes de salvar.")
            field = self._field(answer)
            self._editor.edit(
                answer.id, form.get("version", ""), form.get("answer", ""), form.get("english"),
                field.field_kind if field else None, field.max_length if field else None,
            )
        except AnswerBookEditError as error:
            return self._form_page(answer, 400, form, problem=str(error))
        except AnswerChangedError:
            current = self._find(form)
            return self._form_page(current, 409, form, changed=True) if current else self._gone(form)
        return self._to_list("salva", answer, before)

    def _delete_page(self, request: Request) -> Response:
        answer = self._find(request.query)
        if answer is None or not DirectAnswer.is_direct(answer):
            return self._not_found()
        return self._confirmation(answer)

    def _confirmation(self, answer: Answer, status: int = 200, **context: object) -> Response:
        book = self._editor.read()
        remaining = book.model_copy(update={"answers": self._editor.without(answer, book.answers)})
        effect = self._effects.of(book, remaining, answer.patterns[0], self._field(answer))
        return self._render("resposta_apagar.html", status, answer=answer, effect=effect, **context)

    def _delete(self, request: Request) -> Response:
        form = request.form
        answer = self._find(form)
        if answer is None:
            return self._gone(form)
        if not DirectAnswer.is_direct(answer):
            return self._not_found()
        try:
            before = self._editor.read()
            self._editor.delete(answer.id, form.get("version", ""))
        except AnswerBookEditError as error:
            return self._confirmation(answer, 400, problem=str(error))
        except AnswerChangedError:
            current = self._find(form)
            return self._confirmation(current, 409, changed=True) if current else self._gone(form)
        return self._to_list("apagada", answer, before)

    def _to_list(self, notice: str, answer: Answer, before: AnswerBook) -> Response:
        waiting_again = self._effects.waiting_again(before, self._editor.read())
        query = {notice: answer.patterns[0]}
        if waiting_again:
            query["voltaram"] = str(len(waiting_again))
        if self._is_busy():
            query["rodando"] = "1"
        return Response.redirect(f"{self.PATH}?{urlencode(query)}")

    def _find(self, data: Mapping[str, str]) -> Answer | None:
        try:
            answers = self._editor.read().answers
        except AnswerBookEditError:
            return None
        return next((answer for answer in answers if answer.id == data.get("id")), None)

    def _field(self, answer: Answer) -> UnknownQuestion | None:
        """Só a resposta do painel é de um campo só; as outras atendem campos de vários tipos."""
        return self._fields.of(answer.patterns[0]) if DirectAnswer.is_direct(answer) else None

    def _asks_english(self, answer: Answer) -> bool:
        if DirectAnswer.has_single_text(answer):
            return False
        if answer.answer and answer.answer.en:
            return True
        try:
            return Locale.EN in self._base_data_loader.load().settings.filters.job_languages
        except DataFileError:
            return False

    def _not_found(self) -> Response:
        return self._list_page({}, 404, problem="Resposta não encontrada.")

    def _gone(self, form: Mapping[str, str]) -> Response:
        """Apagada em outra aba, por uma importação ou à mão: o que a pessoa digitou não pode sumir junto."""
        typed = "\n".join(form[name] for name in ("answer", "english") if name in form)
        return self._list_page({}, 409, problem="Esta resposta não existe mais, então nada foi gravado.", typed=typed)

from collections.abc import Callable, Mapping
from datetime import date
from typing import ClassVar
from urllib.parse import urlencode

from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.storage.company_response_repository import ResponseHistory
from job_applier.storage.company_responses import CompanyResponses, InvalidResponseError, ResponseDraft
from job_applier.storage.saved_job_errors import JobChangedError, JobNotFoundError
from job_applier.web.http import Request, Response
from job_applier.web.job_list import JobFilter
from job_applier.web.router import Handler, Router


class CompanyResponsePages:
    """O histórico de retornos de uma vaga, com o formulário para registrar, corrigir e apagar. Só POST muda dados.

    Quando nada é gravado (preenchimento errado ou mudança em outra aba), o que a pessoa digitou continua na página.
    """

    PATH = "/vagas/retornos"
    CORRECT_PATH = f"{PATH}/corrigir"
    REMOVE_PATH = f"{PATH}/apagar"
    _CHANGED: ClassVar = (
        "Nada foi gravado agora: os retornos ou a vaga mudaram depois que você abriu a página. Confira a lista abaixo "
        "antes de salvar de novo, porque o retorno pode já estar nela."
    )

    def __init__(self, responses: CompanyResponses, render: Callable[..., Response]) -> None:
        self._responses = responses
        self._render = render

    def register(self, router: Router) -> None:
        router.get(self.PATH, self._found(self._history))
        router.post(self.PATH, self._found(self._add))
        router.get(self.CORRECT_PATH, self._found(self._correction))
        router.post(self.CORRECT_PATH, self._found(self._correct))
        router.get(self.REMOVE_PATH, self._found(self._removal))
        router.post(self.REMOVE_PATH, self._found(self._remove))

    @classmethod
    def link_for(cls, job: JobApplication, chosen: JobFilter) -> str | None:
        """Os filtros vão junto, para a pessoa voltar à mesma lista."""
        if job.status is not ApplicationStatus.APPLIED:
            return None
        return cls._url(cls.PATH, job, chosen)

    @classmethod
    def _url(cls, path: str, job: JobApplication, chosen: JobFilter, **more: object) -> str:
        return f"{path}?{urlencode({'id': job.id, 'filters': chosen.query, **more})}"

    def _found(self, handler: Handler) -> Handler:
        def handle(request: Request) -> Response:
            try:
                return handler(request)
            except JobNotFoundError:
                return self._render("vaga_erro.html", status=404, problem="Vaga não encontrada.")

        return handle

    def _history(self, request: Request) -> Response:
        return self._page(request.query)

    def _add(self, request: Request) -> Response:
        form = request.form
        return self._save(form, lambda: self._responses.add(form.get("id", ""), form.get("version", ""), self._draft(form)))

    def _correction(self, request: Request) -> Response:
        return self._page_of_one(request.query, self.CORRECT_PATH)

    def _correct(self, request: Request) -> Response:
        form = request.form
        return self._save(
            form,
            lambda: self._responses.correct(
                form.get("id", ""), form.get("retorno", ""), form.get("version", ""), self._draft(form)
            ),
            path=self.CORRECT_PATH,
        )

    def _removal(self, request: Request) -> Response:
        return self._page_of_one(request.query, self.REMOVE_PATH)

    def _remove(self, request: Request) -> Response:
        form = request.form
        return self._save(
            form,
            lambda: self._responses.remove(form.get("id", ""), form.get("retorno", ""), form.get("version", "")),
        )

    def _save(self, form: Mapping[str, str], change: Callable[[], bool], path: str = PATH) -> Response:
        try:
            sheet_updated = change()
        except InvalidResponseError as error:
            return self._page(form, path=path, problem=str(error))
        except JobChangedError:
            return self._page(form, path=path, status=409, problem=self._CHANGED)
        notice = {"salvo": 1, **({} if sheet_updated else {"planilha": "pendente"})}
        job = self._responses.open(form.get("id", "")).job
        return Response.redirect(self._url(self.PATH, job, JobFilter.from_link(form), **notice))

    def _page_of_one(self, query: Mapping[str, str], path: str) -> Response:
        """Sem o retorno pedido (apagado em outra aba), sobra o histórico como está agora."""
        history = self._responses.open(query.get("id", ""))
        response = history.find(query.get("retorno", ""))
        if response is None or not history.is_open:
            return self._page({"id": query.get("id", ""), "filters": query.get("filters", "")}, status=409, problem=self._CHANGED)
        saved = {"stage": response.stage.value, "day": response.responded_on.isoformat(), "notes": response.notes or ""}
        return self._page({"id": query["id"], "filters": query.get("filters", ""), "retorno": query["retorno"], **saved}, path=path)

    def _page(
        self, data: Mapping[str, str], path: str = PATH, status: int = 200, problem: str | None = None
    ) -> Response:
        """data traz o que foi digitado, ou o retorno que está sendo corrigido ou apagado."""
        history, chosen = self._responses.open(data.get("id", "")), JobFilter.from_link(data)
        response = history.find(data.get("retorno", "")) if path != self.PATH else None
        return self._render(
            "vaga_retornos.html",
            status=status,
            history=history,
            job=history.job,
            situation=ApplicationLabels.situation_of(history.job),
            response=response,
            path=path if response else self.PATH,
            removing=response is not None and path == self.REMOVE_PATH,
            typed={
                "stage": data.get("stage"), "day": data.get("day", self._responses.today().isoformat()),
                "notes": data.get("notes", ""),
            },
            stages=ApplicationLabels.RESPONSE,
            today=self._responses.today().isoformat(),
            max_notes=CompanyResponses.MAX_NOTES,
            problem=problem,
            saved="salvo" in data and problem is None,
            sheet_is_late="planilha" in data,
            filters=chosen.query,
            back=chosen.url,
            history_url=self._url(self.PATH, history.job, chosen),
            correct_url=lambda item: self._item_url(self.CORRECT_PATH, history, item, chosen),
            remove_url=lambda item: self._item_url(self.REMOVE_PATH, history, item, chosen),
        )

    @classmethod
    def _item_url(cls, path: str, history: ResponseHistory, item: CompanyResponse, chosen: JobFilter) -> str:
        return cls._url(path, history.job, chosen, retorno=item.id)

    @staticmethod
    def _draft(form: Mapping[str, str]) -> ResponseDraft:
        try:
            stage = ResponseStage(form.get("stage", ""))
        except ValueError:
            raise InvalidResponseError("Escolha qual foi o retorno da empresa.") from None
        try:
            day = date.fromisoformat(form.get("day", ""))
        except ValueError:
            raise InvalidResponseError("Escolha o dia em que a empresa respondeu. Pode ser aproximado.") from None
        return ResponseDraft(stage, day, form.get("notes", ""))

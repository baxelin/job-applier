from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import ClassVar
from urllib.parse import urlencode

from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.job_application import JobApplication, MarkingAction
from job_applier.run_activity import BrowserInUseError
from job_applier.storage.job_marker import CommandRunningError, JobMarker, SentDateError
from job_applier.storage.saved_job_errors import JobChangedError, JobHasResponsesError, JobNotFoundError
from job_applier.web.company_response_pages import CompanyResponsePages
from job_applier.web.http import Request, Response
from job_applier.web.job_list import JobFilter
from job_applier.web.router import Handler, Router


@dataclass(frozen=True)
class MarkingText:
    """O botão da lista e o que a página de confirmação explica."""

    label: str
    explanation: str
    asks_day: bool = False


@dataclass(frozen=True)
class MarkingLink:
    label: str
    url: str


class JobMarkingPages:
    """Páginas que confirmam uma marcação ou a desfazem. Abrir a página não muda nada: só o formulário (POST) muda."""

    MARK_PATH = "/vagas/marcar"
    UNDO_PATH = "/vagas/desfazer"
    _APPLIED = "A vaga fica como candidatura enviada, e o robô não tenta mais."
    _INHIRE_NOT_SENT = (
        "A vaga volta para a lista da InHire. Lá o robô só preenche o formulário, e quem envia é você."
    )
    _TEXTS: ClassVar[Mapping[MarkingAction, MarkingText]] = {
        MarkingAction.APPLIED: MarkingText("Já me candidatei", _APPLIED, asks_day=True),
        MarkingAction.CONFIRMED_SENT: MarkingText("Conferi: foi enviada", _APPLIED, asks_day=True),
        MarkingAction.CONFIRMED_NOT_SENT: MarkingText(
            "Conferi: não foi enviada",
            "A vaga vai para as que você aplica manualmente. O robô nunca envia essas vagas sozinho.",
        ),
        MarkingAction.DISCARDED: MarkingText(
            "Descartar", "A vaga sai das pendências, e o robô não tenta mais. Ela fica guardada em Descartada por você."
        ),
    }

    def __init__(self, marker: JobMarker, render: Callable[..., Response]) -> None:
        self._marker = marker
        self._render = render

    def register(self, router: Router) -> None:
        router.get(self.MARK_PATH, self._explained(self._confirm_marking))
        router.post(self.MARK_PATH, self._explained(self._mark))
        router.get(self.UNDO_PATH, self._explained(self._confirm_undoing))
        router.post(self.UNDO_PATH, self._explained(self._undo))

    @classmethod
    def links_for(cls, job: JobApplication, chosen: JobFilter) -> list[MarkingLink]:
        """Os botões que a situação da vaga permite; os filtros vão junto, para a pessoa voltar à mesma lista."""
        shared = {"id": job.id, "filters": chosen.query}
        links = [
            MarkingLink(cls._TEXTS[action].label, f"{cls.MARK_PATH}?{urlencode({**shared, 'acao': action.value})}")
            for action in JobMarker.actions_for(job)
        ]
        if job.marking:
            links.append(MarkingLink("Desfazer", f"{cls.UNDO_PATH}?{urlencode(shared)}"))
        return links

    def _explained(self, handler: Handler) -> Handler:
        def handle(request: Request) -> Response:
            try:
                try:
                    return handler(request)
                except JobChangedError:
                    return self._changed(request)
            except JobNotFoundError:
                return self._render("vaga_erro.html", status=404, problem="Vaga não encontrada.")

        return handle

    def _changed(self, request: Request) -> Response:
        data = request.form or request.query
        job = self._marker.find(data.get("id", ""))
        return self._render(
            "vaga_marcar.html", status=409, job=job, situation=ApplicationLabels.situation_of(job),
            back=JobFilter.from_link(data).url, changed=True,
        )

    def _confirm_marking(self, request: Request) -> Response:
        job, action = self._marker.find(request.query.get("id", "")), self._action(request.query)
        if action not in JobMarker.actions_for(job):
            raise JobChangedError
        return self._marking_page(job, action, request.query)

    def _mark(self, request: Request) -> Response:
        form = request.form
        job_id, version, action = form.get("id", ""), form.get("version", ""), self._action(form)
        try:
            sheet_updated = self._marker.mark(job_id, version, action, self._typed_day(form, action))
        except SentDateError:
            problem = "Escolha o dia em que a candidatura foi enviada (hoje ou antes) ou marque que não lembra."
            return self._marking_page(self._unchanged(job_id, version), action, form, problem=problem)
        except CommandRunningError:
            return self._marking_page(
                self._unchanged(job_id, version), action, form, status=409, problem=str(BrowserInUseError())
            )
        return self._to_list(job_id, form, sheet_updated)

    def _confirm_undoing(self, request: Request) -> Response:
        return self._undoing_page(self._marker.find(request.query.get("id", "")), request.query)

    def _undo(self, request: Request) -> Response:
        form = request.form
        job_id, version = form.get("id", ""), form.get("version", "")
        try:
            sheet_updated = self._marker.undo(job_id, version)
        except JobHasResponsesError:
            return self._undoing_page(self._unchanged(job_id, version), form, status=409)
        except CommandRunningError:
            return self._undoing_page(
                self._unchanged(job_id, version), form, status=409, problem=str(BrowserInUseError())
            )
        return self._to_list(job_id, form, sheet_updated)

    def _marking_page(
        self, job: JobApplication, action: MarkingAction, data: Mapping[str, str], status: int = 200,
        problem: str | None = None,
    ) -> Response:
        text = self._TEXTS[action]
        explanation = text.explanation
        if action is MarkingAction.CONFIRMED_NOT_SENT and job.is_on_inhire:
            explanation = self._INHIRE_NOT_SENT
        return self._confirmation(
            job, data, status, problem=problem, path=self.MARK_PATH, action=action.value, label=text.label,
            explanation=explanation, asks_day=text.asks_day and job.applied_at is None,
            day=data.get("day") or self._marker.suggested_day(job, action).isoformat(),
            unknown_day="unknown_day" in data, today=self._marker.today().isoformat(),
        )

    def _undoing_page(
        self, job: JobApplication, data: Mapping[str, str], status: int = 200, problem: str | None = None
    ) -> Response:
        before = self._marker.before(job)
        if before is None:
            raise JobChangedError
        return self._confirmation(
            job, data, status, problem=problem, path=self.UNDO_PATH, label="Desfazer",
            explanation=f"A vaga volta a ser: {ApplicationLabels.situation_of(before)}.",
            robot_may_send=before.may_be_sent_by_the_robot,
            responses_url=CompanyResponsePages.link_for(job, JobFilter.from_link(data)) if job.response else None,
        )

    def _confirmation(self, job: JobApplication, data: Mapping[str, str], status: int, **context: object) -> Response:
        chosen = JobFilter.from_link(data)
        return self._render(
            "vaga_marcar.html", status=status, job=job, situation=ApplicationLabels.situation_of(job),
            filters=chosen.query, back=chosen.url, **context,
        )

    def _unchanged(self, job_id: str, version: str) -> JobApplication:
        """Para repetir a página com o que a pessoa escolheu, só se a vaga ainda for a que ela viu."""
        job = self._marker.find(job_id)
        if job.version != version:
            raise JobChangedError
        return job

    @staticmethod
    def _action(data: Mapping[str, str]) -> MarkingAction:
        try:
            return MarkingAction(data.get("acao", ""))
        except ValueError:
            raise JobChangedError from None

    @classmethod
    def _typed_day(cls, form: Mapping[str, str], action: MarkingAction) -> date | None:
        if not cls._TEXTS[action].asks_day or "unknown_day" in form:
            return None
        try:
            return date.fromisoformat(form.get("day", ""))
        except ValueError:
            raise SentDateError from None

    def _to_list(self, job_id: str, form: Mapping[str, str], sheet_updated: bool) -> Response:
        notice = {"mudou": job_id, **({} if sheet_updated else {"planilha": "aberta"})}
        return Response.redirect(f"{JobFilter.from_link(form).url}&{urlencode(notice)}")

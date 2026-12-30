import re
from datetime import datetime
from html import unescape

import pytest

from job_applier.models.job_application import ApplicationStatus
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.web.http import Request
from tests.web.conftest import TODAY
from tests.web.test_job_marking_pages import app, current, form_of, get, press  # noqa: F401 (fixtures)
from tests.web.test_job_pages import add, companies, html, open_jobs  # noqa: F401 (fixtures)

APPLIED = ApplicationStatus.APPLIED
SENT = datetime(2026, 12, 1, 10)
PATH = "/vagas/retornos"


@pytest.fixture
def saved(database):  # noqa: F811
    return SqliteCompanyResponseRepository(database).list_all


@pytest.fixture
def respond(app, get):  # noqa: F811
    """Preenche o formulário de um retorno novo e salva."""

    def run(job, stage="entrevista", day="2026-12-10", notes="", **changes):
        fields = form_of(get(f"{PATH}?id={job.id}"))
        return app(Request("POST", PATH, form={**fields, "stage": stage, "day": day, "notes": notes, **changes}))

    return run


def shown(page: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page)).split())


class TestRegister:
    def test_from_the_list_to_the_history_and_back(self, app, get, add, open_jobs, saved):  # noqa: F811
        add(company="Petz", status=APPLIED, applied_at=SENT)
        url = re.search(r'href="([^"]+)">Retorno da empresa<', open_jobs(busca="petz")).group(1)
        form = form_of(get(url))
        assert form["day"] == TODAY.isoformat()

        response = app(Request("POST", PATH, form={**form, "stage": "entrevista", "notes": "Dia 20, às 14h"}))

        assert response.status == 303
        page = html(get(dict(response.headers)["Location"]))
        assert "Entrevista" in page and "15/12/2026" in page and "Dia 20, às 14h" in page
        assert "/vagas?busca=petz" in page
        assert [item.stage for item in saved()] == ["entrevista"]
        assert "Retorno: Entrevista em 15/12/2026" in shown(open_jobs())

    @pytest.mark.parametrize("status", [item for item in ApplicationStatus if item is not APPLIED])
    def test_other_jobs_have_no_button_and_explain_why(self, get, respond, add, open_jobs, saved, status):  # noqa: F811
        job = add(status=status)

        assert "Retorno da empresa" not in open_jobs(situacao="todas")
        assert "Já me candidatei" in html(get(f"{PATH}?id={job.id}"))
        assert respond(job, id=str(job.id)).status == 409 and saved() == []

    @pytest.mark.parametrize(
        ("changes", "problem"),
        [
            ({"stage": ""}, "Escolha"), ({"stage": "contratado"}, "Escolha"), ({"day": ""}, "dia"),
            ({"day": "10/12"}, "dia"), ({"day": "2026-12-16"}, "ainda não chegou"), ({"day": "2026-11-30"}, "01/12/2026"),
        ],
    )
    def test_an_invalid_form_keeps_what_was_typed(self, respond, add, saved, changes, problem):  # noqa: F811
        page = html(respond(add(status=APPLIED, applied_at=SENT), **{"notes": "Falei com a Ana", **changes}))

        assert problem in page and "Falei com a Ana</textarea>" in page
        assert saved() == []

    def test_reading_or_sending_the_data_by_get_changes_nothing(self, app, respond, add, saved):  # noqa: F811
        job = add(status=APPLIED)
        respond(job)
        before = saved()
        data = {"id": str(job.id), "retorno": str(before[0].id), "stage": "recusa", "day": "2026-12-11", "version": "x"}

        for path in (PATH, f"{PATH}/corrigir", f"{PATH}/apagar"):
            assert app(Request("GET", path, data)).status == 200

        assert saved() == before

    def test_a_running_command_does_not_block(self, make_app, add, saved):  # noqa: F811
        job, app = add(status=APPLIED), make_app(busy=True)  # noqa: F811
        form = form_of(app(Request("GET", PATH, {"id": str(job.id)})))

        response = app(Request("POST", PATH, form={**form, "stage": "proposta"}))

        assert response.status == 303 and "planilha=" in dict(response.headers)["Location"]
        assert len(saved()) == 1

    def test_escapes_the_notes_and_what_came_from_the_site(self, get, respond, add, open_jobs):  # noqa: F811
        job = add(company="<b>X</b>", status=APPLIED)
        respond(job, notes="</textarea><script>alert(1)</script>")
        pages = [html(get(f"{PATH}?id={job.id}")), open_jobs()]
        pages += [html(get(f"{PATH}/{name}?id={job.id}&retorno=1")) for name in ("corrigir", "apagar")]

        for page in pages:
            assert "alert(1)" in page and "<script>alert" not in page and "<b>X" not in page

    def test_unknown_job_or_response(self, get, add):  # noqa: F811
        job = add(status=APPLIED)

        assert get(f"{PATH}?id=99").status == 404
        assert get(f"{PATH}/corrigir?id={job.id}&retorno=7").status == 409


class TestCorrectAndRemove:
    def test_corrects(self, app, get, respond, add, saved):  # noqa: F811
        job = add(status=APPLIED)
        respond(job, notes="Com o RH")
        page = get(f"{PATH}/corrigir?id={job.id}&retorno=1")
        assert "Com o RH</textarea>" in html(page) and re.search(r'value="entrevista"[^>]* checked', html(page))

        response = app(Request(
            "POST", f"{PATH}/corrigir", form={**form_of(page), "stage": "recusa", "notes": "Outra vaga"}
        ))

        assert response.status == 303
        [item] = saved()
        assert (item.stage, item.responded_on.isoformat(), item.notes) == ("recusa", "2026-12-10", "Outra vaga")

    def test_removes_after_confirming(self, app, get, respond, add, saved, open_jobs):  # noqa: F811
        job = add(status=APPLIED)
        respond(job)
        page = get(f"{PATH}/apagar?id={job.id}&retorno=1")
        assert "Entrevista" in html(page) and len(saved()) == 1

        app(Request("POST", f"{PATH}/apagar", form=form_of(page)))

        assert saved() == [] and "Retorno:" not in open_jobs()


class TestAnotherTab:
    def test_a_repeated_click_does_not_repeat_the_response(self, app, get, add, saved):  # noqa: F811
        form = {**form_of(get(f"{PATH}?id={add(status=APPLIED).id}")), "stage": "entrevista", "notes": "Ligar às 9h"}

        app(Request("POST", PATH, form=form))
        response = app(Request("POST", PATH, form=form))

        assert response.status == 409 and len(saved()) == 1
        assert "Ligar às 9h</textarea>" in html(response) and "Nada foi gravado agora" in html(response)

    def test_a_correction_keeps_the_text_even_if_the_response_is_gone(self, app, get, respond, add, saved):  # noqa: F811
        job = add(status=APPLIED)
        respond(job)
        correction = {**form_of(get(f"{PATH}/corrigir?id={job.id}&retorno=1")), "stage": "recusa", "notes": "Texto longo"}
        app(Request("POST", f"{PATH}/apagar", form=form_of(get(f"{PATH}/apagar?id={job.id}&retorno=1"))))

        response = app(Request("POST", f"{PATH}/corrigir", form=correction))

        assert response.status == 409 and "Texto longo</textarea>" in html(response) and saved() == []

    def test_a_job_that_left_the_sent_ones_shows_the_text(self, app, get, press, add, saved):  # noqa: F811
        job = add()
        press("Já me candidatei")
        form = {**form_of(get(f"{PATH}?id={job.id}")), "stage": "proposta", "notes": "Texto longo"}
        press("Desfazer")

        response = app(Request("POST", PATH, form=form))

        assert response.status == 409 and "Texto longo" in html(response) and saved() == []


class TestUndoingTheMarking:
    def test_asks_to_remove_the_responses_first(self, app, get, press, add, respond, current):  # noqa: F811
        job = add(apply_type="candidatura_simplificada")
        press("Já me candidatei")
        undo = f"/vagas/desfazer?id={job.id}"
        form = form_of(get(undo))
        respond(current(job), day="2026-12-15")

        page = html(get(undo))
        assert "Apague os retornos" in page and "<form" not in page and f"{PATH}?id={job.id}" in page
        assert app(Request("POST", "/vagas/desfazer", form=form)).status == 409
        assert current(job).status is APPLIED


class TestFilterAndDashboard:
    def test_the_lists_match_the_numbers(self, applications, questions, database, pending_jobs, open_jobs, add, respond):  # noqa: F811
        add(company="Nova")
        add(company="Calada", status=APPLIED)
        talking = add(company="Conversa", status=APPLIED)
        closed = add(company="Encerrou", status=APPLIED)
        respond(talking)
        respond(closed)
        respond(closed, stage="recusa", day="2026-12-12")
        repository = SqliteCompanyResponseRepository(database)
        summary = DailySummaryBuilder(applications, questions, repository, pending_jobs).build(TODAY)

        def listed(**query) -> list[str]:
            return companies(open_jobs(**query))

        assert listed(retorno="sem_retorno") == ["Calada"] and summary.without_response == 1
        assert listed(retorno="com_retorno") == ["Encerrou", "Conversa"]
        assert {stage.value: len(listed(retorno=stage.value)) for stage in summary.responses} == {
            stage.value: count for stage, count in summary.responses.items()
        } == {"em_analise": 0, "entrevista": 1, "proposta": 0, "recusa": 1}
        assert len(listed()) == len(listed(retorno="inventado")) == 4

    def test_combines_with_the_other_filters_and_leaves_their_counts_alone(self, open_jobs, add, respond):  # noqa: F811
        before = add(company="Petz", status=APPLIED)
        add(company="Outra")
        options = re.findall(r"<option[^>]*>([^<]+ \(\d+\))<", open_jobs())
        respond(before)

        page = open_jobs()
        assert [option for option in options if option in page] == [o for o in options if not o.startswith("Sem retorno")]
        assert companies(open_jobs(retorno="entrevista", situacao="candidatura_enviada", busca="petz")) == ["Petz"]
        assert companies(open_jobs(retorno="entrevista", situacao="cv_gerado")) == []

    def test_without_sent_jobs_there_is_no_filter(self, open_jobs, add):  # noqa: F811
        add()
        assert 'name="retorno"' not in open_jobs()

    def test_the_dashboard_links_each_number(self, make_app):
        page = html(make_app(without_response=4, interviews=2)(Request("GET", "/")))

        assert 'href="/vagas?retorno=sem_retorno"' in page and 'href="/vagas?retorno=entrevista"' in page
        assert 'href="/vagas?retorno=recusa"' not in page
        assert "Retorno das empresas" not in html(make_app()(Request("GET", "/")))

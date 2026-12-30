import re
from datetime import datetime
from html import unescape
from urllib.parse import parse_qsl, urlsplit

import pytest

from job_applier.models.job_application import ApplicationStatus
from job_applier.web.http import Request
from tests.web.test_job_pages import add, companies, html, open_jobs  # noqa: F401 (fixtures)

EASY = "candidatura_simplificada"
PENDING = ApplicationStatus.MANUAL_APPLICATION_PENDING


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def get(app):
    def open_url(url: str):
        parts = urlsplit(unescape(url))
        return app(Request("GET", parts.path, dict(parse_qsl(parts.query))))

    return open_url


@pytest.fixture
def current(applications):
    return lambda job: next(item for item in applications.list_all() if item.id == job.id)


def links(page: str) -> dict[str, str]:
    """Os botões das marcações: texto e endereço."""
    return {label: url for url, label in re.findall(r'href="(/vagas/(?:marcar|desfazer)\?[^"]+)">([^<]+)<', page)}


def form_of(response) -> dict[str, str]:
    """O que o formulário da página enviaria sem a pessoa mudar nada."""
    page = html(response)
    fields = {}
    for tag in re.findall(r"<input[^>]+>", page):
        attributes = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        if attributes.get("type") in ("hidden", "date"):
            fields[attributes["name"]] = unescape(attributes["value"])
    return {name: value for name, value in fields.items() if value}


@pytest.fixture
def press(app, get, open_jobs):  # noqa: F811
    """Clica no botão da lista e confirma."""

    def run(label: str, changes=None, **query):
        page = get(links(open_jobs(**query))[label])
        action = re.search(r'<form[^>]+action="([^"]+)"', html(page)).group(1)
        return app(Request("POST", action, form={**form_of(page), **(changes or {})}))

    return run


class TestButtons:
    @pytest.mark.parametrize(
        ("status", "labels"),
        [
            (PENDING, ["Já me candidatei", "Descartar"]),
            (ApplicationStatus.SUBMISSION_STARTED, ["Conferi: foi enviada", "Conferi: não foi enviada"]),
            (ApplicationStatus.FAILED, ["Conferi: foi enviada", "Conferi: não foi enviada", "Descartar"]),
            (ApplicationStatus.APPLIED, []),
            (ApplicationStatus.SKIPPED, ["Já me candidatei"]),
        ],
    )
    def test_each_situation_has_its_own(self, open_jobs, add, status, labels):  # noqa: F811
        add(status=status)

        assert list(links(open_jobs(situacao="todas"))) == labels

    def test_opening_the_pages_changes_nothing(self, get, open_jobs, add, applications):  # noqa: F811
        job = add(status=PENDING)

        for url in links(open_jobs()).values():
            assert get(url).status == 200

        assert applications.list_all() == [job]

    @pytest.mark.parametrize("path", ["/vagas/marcar", "/vagas/desfazer"])
    def test_a_get_with_the_form_data_changes_nothing(self, app, add, applications, path):  # noqa: F811
        job = add(status=PENDING)
        data = {"id": str(job.id), "acao": "descartada", "version": job.version}

        app(Request("GET", path, {**data}, {**data}))

        assert applications.list_all() == [job]


class TestMarking:
    def test_marks_and_goes_back_to_the_same_list(self, press, add, current, get):  # noqa: F811
        job = add(company="Petz", status=PENDING)

        response = press("Já me candidatei", situacao=PENDING.value, busca="petz", ordem="aderencia")

        location = dict(response.headers)["Location"]
        assert response.status == 303
        assert location.startswith("/vagas?") and "busca=petz" in location and "ordem=aderencia" in location
        assert f"situacao={PENDING.value}" in location
        assert current(job).status is ApplicationStatus.APPLIED
        page = html(get(location))
        assert companies(page) == [] and "Petz" in page and "Candidatura enviada" in page
        assert list(links(page)) == ["Desfazer"]

    def test_the_suggested_day_can_be_changed_or_unknown(self, press, add, current):  # noqa: F811
        first, second, third = add(company="A"), add(company="B"), add(company="C")

        press("Já me candidatei", busca="A")
        press("Já me candidatei", {"day": "2026-12-01"}, busca="B")
        press("Já me candidatei", {"unknown_day": "1"}, busca="C")

        assert current(first).applied_at.date().isoformat() == "2026-12-15"
        assert current(second).applied_at == datetime(2026, 12, 1)
        assert current(third).applied_at is None

    @pytest.mark.parametrize("day", ["", "ontem", "2026-12-16"])
    def test_an_invalid_day_asks_again(self, press, add, applications, day):  # noqa: F811
        job = add(status=PENDING)

        response = press("Já me candidatei", {"day": day})

        assert "flash alert" in html(response) and form_of(response)["id"] == str(job.id)
        assert applications.list_all() == [job]

    def test_an_unconfirmed_submission_suggests_the_day_of_the_attempt(self, get, open_jobs, add):  # noqa: F811
        add(status=ApplicationStatus.SUBMISSION_STARTED)

        assert form_of(get(links(open_jobs())["Conferi: foi enviada"]))["day"] == "2026-10-29"

    def test_the_page_says_where_the_job_goes(self, get, open_jobs, add):  # noqa: F811
        add(status=ApplicationStatus.SUBMISSION_STARTED)
        add(
            company="Pela InHire", status=ApplicationStatus.SUBMISSION_STARTED, apply_type="site_externo",
            external_apply_url="https://a.inhire.app/1",
        )
        label = "Conferi: não foi enviada"

        assert "nunca envia" in html(get(links(open_jobs(onde="fora_da_inhire"))[label]))
        assert "quem envia é você" in html(get(links(open_jobs(onde="InHire"))[label]))

    def test_discarded_jobs_have_their_own_filter(self, press, open_jobs, add):  # noqa: F811
        add(company="Filtrada", status=ApplicationStatus.SKIPPED)
        add(company="Petz", status=PENDING)

        press("Descartar")

        assert companies(open_jobs()) == []
        assert companies(open_jobs(situacao="descartada")) == ["Petz"]
        assert companies(open_jobs(situacao="ignorada")) == ["Filtrada"]
        assert "Descartada por você" in open_jobs(situacao="descartada")

    def test_the_filters_never_lead_out_of_the_panel(self, app, add):  # noqa: F811
        job = add(status=PENDING)
        form = {"id": str(job.id), "acao": "descartada", "version": job.version, "filters": "//evil.com?busca=x&y=//evil.com"}

        assert dict(app(Request("POST", "/vagas/marcar", form=form)).headers)["Location"].startswith("/vagas?")


class TestUndoing:
    def test_restores_the_job(self, press, add, applications):  # noqa: F811
        job = add(status=PENDING, notes="Original")
        press("Descartar")

        press("Desfazer", situacao="descartada")

        assert applications.list_all() == [job]

    def test_warns_when_the_robot_may_send_it(self, press, get, open_jobs, add):  # noqa: F811
        add(company="Automática", apply_type=EASY)
        add(company="Do site", status=PENDING)
        press("Já me candidatei", busca="Automática")
        press("Já me candidatei", busca="Do site")

        assert "o robô pode enviar" in html(get(links(open_jobs(busca="Automática"))["Desfazer"]))
        assert "o robô pode enviar" not in html(get(links(open_jobs(busca="Do site"))["Desfazer"]))


class TestRefusals:
    def test_another_tab_changed_the_job(self, app, get, open_jobs, add, current):  # noqa: F811
        job = add(status=PENDING)
        old_page = form_of(get(links(open_jobs())["Descartar"]))
        app(Request("POST", "/vagas/marcar", form={**old_page, "acao": "me_candidatei", "day": "2026-12-15"}))
        marked = current(job)

        response = app(Request("POST", "/vagas/marcar", form=old_page))

        assert response.status == 409
        assert "mudou" in html(response) and "Candidatura enviada" in html(response)
        assert current(job) == marked

    def test_a_running_command_blocks_and_the_choice_can_be_repeated(self, make_app, add, applications):  # noqa: F811
        job = add(status=PENDING)
        form = {"id": str(job.id), "acao": "me_candidatei", "version": job.version, "day": "2026-12-03"}

        response = make_app(busy=True)(Request("POST", "/vagas/marcar", form=form))

        assert response.status == 409 and "Já tem um comando rodando" in html(response)
        assert form_of(response)["day"] == "2026-12-03"
        assert applications.list_all() == [job]

    @pytest.mark.parametrize("method", ["GET", "POST"])
    @pytest.mark.parametrize("data", [{}, {"id": "99", "acao": "descartada"}, {"id": "1", "acao": "apagar"}])
    def test_unknown_job_or_action(self, app, add, applications, method, data):  # noqa: F811
        job = add(status=PENDING)

        response = app(Request(method, "/vagas/marcar", *((data,) if method == "GET" else ({}, data))))

        assert response.status in (404, 409)
        assert applications.list_all() == [job]

    def test_escapes_what_came_from_the_site(self, press, get, open_jobs, add):  # noqa: F811
        attack = '"><script>alert(1)</script>'
        add(company=attack, title=attack, notes=attack, status=PENDING)

        confirmation = html(get(links(open_jobs())["Descartar"]))
        after = html(get(dict(press("Descartar").headers)["Location"]))

        assert "<script>" not in confirmation + after and "&lt;script&gt;" in confirmation

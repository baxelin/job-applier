import re
from datetime import datetime
from html import unescape
from urllib.parse import parse_qsl, urlsplit

import pytest

from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.models.job_application import ApplicationStatus
from job_applier.models.job_posting import JobPosting
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.job_discovery_repository import JobFound, JobSkipped, SqliteJobDiscoveryRepository
from job_applier.web.http import Request
from tests.storage.conftest import application
from tests.web.conftest import TODAY

OLD = datetime(2026, 11, 19, 9)
SEARCH = "Dev Júnior (São Paulo, SP)"


def html(response) -> str:
    return response.body.decode("utf-8")


@pytest.fixture
def open_page(make_app):
    app = make_app()

    def get(url: str) -> str:
        parts = urlsplit(url)
        return html(app(Request("GET", parts.path, dict(parse_qsl(parts.query)))))

    return get


@pytest.fixture
def add(applications, database):
    discoveries, responses = SqliteJobDiscoveryRepository(database), SqliteCompanyResponseRepository(database)
    count = 0

    def save(searches=(SEARCH,), stages=(), **changes):
        nonlocal count
        count += 1
        url = JobPosting.url_for(str(count))
        discoveries.record([JobFound(str(count), search, OLD) for search in searches])
        job = applications.save(application(**{"job_key": url, "url": url, "updated_at": OLD, **changes}))
        for stage in stages:
            responses.add(
                responses.history_of(job),
                CompanyResponse(application_id=job.id, stage=stage, responded_on=TODAY, created_at=OLD, updated_at=OLD),
            )
        return job

    return save


@pytest.fixture
def send(add):
    def save(sent_at=OLD, **changes):
        easy = {"status": ApplicationStatus.APPLIED, "applied_at": sent_at, "apply_type": "candidatura_simplificada"}
        return add(**{**easy, **changes})

    return save


@pytest.fixture
def full_database(add, send, database):
    """Um pouco de tudo o que tem número na tela."""
    recent = datetime(2026, 12, 14, 9)
    send(stages=[ResponseStage.INTERVIEW, ResponseStage.REJECTED])
    send(stages=[ResponseStage.UNDER_REVIEW], focus="dev + devops")
    send(None, searches=(), focus="devops")
    send(None, apply_type="site_externo")
    send(recent, stages=[ResponseStage.OFFER], updated_at=recent)
    send(datetime(2026, 1, 5), apply_type="site_externo", external_apply_url="https://a.inhire.app/1")
    add()
    for notes in ("Título contém 'pleno'", "Aderência de 1% abaixo do mínimo de 30%", None, None):
        add(status=ApplicationStatus.SKIPPED, notes=notes)
    SqliteJobDiscoveryRepository(database).record([JobSkipped("900", "empresa bloqueada: Jobbol", OLD)])


class TestStatisticsPage:
    def test_the_menu_leads_to_it(self, open_page):
        assert '<a href="/estatisticas">Estatísticas</a>' in open_page("/")

    def test_an_empty_database_points_to_the_run_page(self, open_page):
        assert 'href="/executar"' in open_page("/estatisticas").split("<main>")[1]

    def test_every_number_leads_to_a_list_with_the_same_count(self, open_page, full_database):
        links = re.findall(r'<a href="(/vagas\?[^"]*)">(\d+)</a>', open_page("/estatisticas"))

        assert len(links) > 25
        for url, number in links:
            page = open_page(unescape(url))
            assert re.search(r'<p class="meta">(\d+) vagas?</p>', page).group(1) == number, unescape(url)

    def test_the_list_says_where_it_came_from_and_keeps_it(self, open_page, full_database):
        page = open_page(f"/vagas?situacao=candidatura_enviada&origem={SEARCH.replace(' ', '+')}")

        assert f"Busca: {SEARCH}" in page
        assert f'<input type="hidden" name="origem" value="{SEARCH}">' in page

    def test_few_sends_have_no_percentage(self, open_page, send):
        send()
        assert "poucos envios para comparar" in open_page("/estatisticas")

        for _ in range(9):
            send(stages=[ResponseStage.INTERVIEW])
        assert "90%" in open_page("/estatisticas")

    def test_areas_show_the_name_from_the_glossary(self, make_app, send, example_base_data):
        areas = [example_base_data.glossary.areas[0].model_copy(update={"description": "Desenvolvimento: sites"}),
                 *example_base_data.glossary.areas[1:]]
        glossary = example_base_data.glossary.model_copy(update={"areas": areas})
        send(focus="dev + devops")

        page = html(make_app(base_data=example_base_data.model_copy(update={"glossary": glossary}))(
            Request("GET", "/estatisticas")))

        assert "Desenvolvimento + devops" in page

    def test_works_without_a_profile(self, make_app, send):
        send()

        assert make_app(base_data=None)(Request("GET", "/estatisticas")).status == 200

    def test_escapes_what_came_from_outside(self, open_page, send):
        attack = "<script>alert(1)</script>"
        send(searches=(attack,), focus=attack, apply_type="site_externo", external_apply_url="https://<script>x/")

        for page in (open_page("/estatisticas"), open_page(f"/vagas?origem={attack}&area={attack}&onde={attack}")):
            assert "<script>" not in page

    def test_only_reads(self, open_page, full_database, applications):
        before = applications.list_all()

        assert 'method="post"' not in open_page("/estatisticas")
        assert applications.list_all() == before

    @pytest.mark.parametrize("query", ["semana=xx", "semana=antes_de_xx", "motivo=xx", "taxa=xx", "semana=2026-99-99"])
    def test_an_unknown_filter_is_ignored(self, open_page, add, query):
        add()

        assert "1 vaga<" in open_page(f"/vagas?{query}") and "Vindo das" not in open_page(f"/vagas?{query}")

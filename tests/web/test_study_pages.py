import re
from datetime import datetime
from html import unescape
from urllib.parse import parse_qsl, urlsplit

import pytest

from job_applier.models.job_application import ApplicationStatus
from job_applier.web.http import Request
from tests.storage.conftest import application

MOMENT = datetime(2026, 12, 1, 9)
ATTACK = "<script>alert(1)</script>"


def fetch(app, url: str) -> str:
    parts = urlsplit(url)
    response = app(Request("GET", parts.path, dict(parse_qsl(parts.query))))
    assert response.status == 200
    return response.body.decode("utf-8")


@pytest.fixture
def add(applications):
    count = 0

    def save(text: str, times: int = 1, **changes):
        nonlocal count
        for _ in range(times):
            count += 1
            data = {
                "job_key": f"vaga {count}", "company": f"Empresa {count}", "title": f"Vaga {count}", "focus": "dev",
                "description": f"{text}\nVaga {count}", "is_unwanted_role": False, "updated_at": MOMENT,
            }
            applications.save(application(**{**data, **changes}))

    return save


@pytest.fixture
def full_database(add):
    add("Kotlin, Django e Jira com Metabase", times=20)
    add("Kotlin", times=5, status=ApplicationStatus.SKIPPED, notes="Presencial fora de São Paulo")
    add("PHP e Kotlin", times=10, focus="dev + devops")
    add("Kotlin", times=4, company="Acme", title="Repetida")
    add("Kotlin", times=3, is_unwanted_role=True, status=ApplicationStatus.SKIPPED)


class TestStudyPage:
    def test_the_menu_and_the_statistics_lead_to_it(self, make_app, add):
        add("Kotlin")
        assert '<a href="/estudar">O que estudar</a>' in fetch(make_app(), "/")
        assert '<a href="/estudar">' in fetch(make_app(), "/estatisticas").split("<main>")[1]

    @pytest.mark.parametrize("page", ["/estudar", "/estudar?area=devops"])
    def test_every_number_leads_to_a_list_with_the_same_count(self, make_app, full_database, page):
        app = make_app()

        links = re.findall(r'<a href="(/vagas\?[^"]*)">(\d+)</a>', fetch(app, page))

        assert links
        for url, number in links:
            found = re.search(r'<p class="meta">(\d+) vagas?</p>', fetch(app, unescape(url))).group(1)
            assert found == number, unescape(url)

    def test_shows_terms_words_and_what_is_close(self, make_app, full_database):
        page = fetch(make_app(), "/estudar")

        assert all(name in page for name in ("Kotlin", "Django", "Jira", "Metabase", "PHP"))
        assert "Python" in page

    def test_the_list_says_where_it_came_from_and_keeps_it(self, make_app, full_database):
        page = fetch(make_app(), "/vagas?situacao=todas&falta=kotlin&na_area=devops")

        assert 'Vindo de <a href="/estudar">O que estudar</a>' in page and "Pedem Kotlin" in page
        assert '<input type="hidden" name="falta" value="kotlin">' in page
        assert '<input type="hidden" name="na_area" value="devops">' in page

    def test_the_next_page_keeps_the_term(self, make_app, add):
        add("Kotlin", times=51)

        page = fetch(make_app(), "/vagas?situacao=todas&falta=kotlin")

        assert "falta=kotlin" in re.search(r'<a href="([^"]*)">Próxima', page).group(1)

    def test_an_unknown_term_is_ignored(self, make_app, add):
        add("Kotlin")

        page = fetch(make_app(), "/vagas?falta=xx")

        assert "1 vaga<" in page and "Vindo de" not in page

    def test_few_jobs_are_a_warning(self, make_app, add):
        add("Kotlin", times=3)

        assert "só um começo" in fetch(make_app(), "/estudar")

    def test_without_a_profile_explains_what_is_missing(self, make_app, add):
        add("Kotlin")
        app = make_app(base_data=None)

        assert 'href="/perfil"' in fetch(app, "/estudar").split("<main>")[1]
        assert "1 vaga<" in fetch(app, "/vagas?falta=kotlin")

    def test_an_empty_database_points_to_the_run_page(self, make_app):
        assert 'href="/executar"' in fetch(make_app(), "/estudar").split("<main>")[1]

    def test_escapes_what_came_from_outside(self, make_app, add):
        add(f"Kotlin {ATTACK} com Me<b>tabase e Aa&Bb", times=30)
        app = make_app()

        for url in ("/estudar", f"/estudar?area={ATTACK}", f"/vagas?falta={ATTACK}&palavra={ATTACK}&na_area={ATTACK}"):
            page = fetch(app, url)
            assert "<script>" not in page and "Me<b>" not in page

    def test_only_reads(self, make_app, full_database, applications):
        before = applications.list_all()

        assert 'method="post"' not in fetch(make_app(), "/estudar")
        assert applications.list_all() == before

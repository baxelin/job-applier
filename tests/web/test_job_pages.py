import re
from datetime import datetime, timedelta

import pytest

from job_applier.models.job_application import ApplicationStatus
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.web.http import Request
from tests.factories import text_field, tracker_for
from tests.storage.conftest import MOMENT, application

PDF = b"%PDF-1.7 curriculo"


def html(response) -> str:
    return response.body.decode("utf-8")


def headers(response) -> dict[str, str]:
    return dict(response.headers)


@pytest.fixture
def add(applications):
    """Grava uma vaga; cada uma é mais nova que a anterior."""
    count = 0

    def save(**changes):
        nonlocal count
        count += 1
        moment = MOMENT + timedelta(minutes=count)
        return applications.save(
            application(**{"job_key": str(count), "created_at": moment, "updated_at": moment, **changes})
        )

    return save


@pytest.fixture
def add_pdf(tmp_path):
    def write(path: str, content: bytes = PDF) -> str:
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return path

    return write


@pytest.fixture
def open_jobs(make_app):
    app = make_app()
    return lambda **query: html(app(Request("GET", "/vagas", query)))


def companies(page: str) -> list[str]:
    return re.findall(r"<h2>(.*?):", page)


class TestList:
    def test_shows_what_matters_about_a_job(self, open_jobs, add):
        add(
            company="Petz", title="Dev Python", location="São Paulo, SP", fit_percentage=82, notes="Pergunta sem resposta",
            status=ApplicationStatus.MANUAL_APPLICATION_PENDING, apply_type="site_externo",
            external_apply_url="https://petz.gupy.io/jobs/1",
        )

        page = open_jobs()

        for text in ("Petz: Dev Python", "São Paulo, SP", "82%", "Gupy", "Pendente – aplicar manualmente",
                     "Pergunta sem resposta", "29/10/2026"):
            assert text in page
        assert 'href="https://www.linkedin.com/jobs/view/1/"' in page and 'href="https://petz.gupy.io/jobs/1"' in page

    def test_the_letter_button_opens_the_filled_form(self, open_jobs, add):
        assert f'href="/cartas/nova?vaga={add().id}"' in open_jobs()

    def test_shows_when_the_application_was_sent(self, open_jobs, add):
        add(status=ApplicationStatus.APPLIED, applied_at=datetime(2026, 11, 3, 9))

        assert "enviada em 03/11/2026" in open_jobs()

    def test_opens_without_the_skipped_jobs_newest_first(self, open_jobs, add):
        add(company="Antiga")
        add(company="Ignorada SA", status=ApplicationStatus.SKIPPED)
        add(company="Nova")

        assert companies(open_jobs()) == ["Nova", "Antiga"]

    @pytest.mark.parametrize(
        ("changes", "reason"),
        [({"is_unwanted_role": True}, "Área recusada"), ({}, "Motivo não registrado"), ({"notes": "Exige SAP"}, "Exige SAP")],
    )
    def test_a_skipped_job_says_why(self, open_jobs, add, changes, reason):
        add(status=ApplicationStatus.SKIPPED, resume_path=None, **changes)

        assert reason in open_jobs(situacao="ignorada")

    def test_a_job_without_a_known_button_asks_to_check(self, open_jobs, add):
        add(status=ApplicationStatus.MANUAL_APPLICATION_PENDING, apply_type="desconhecido")

        assert "Conferir como se candidatar" in open_jobs()

    def test_an_empty_database_points_to_the_run_page(self, open_jobs):
        assert "O robô ainda não viu nenhuma vaga" in open_jobs()

    def test_the_menu_leads_to_the_list(self, make_app):
        assert '<a href="/vagas">Vagas</a>' in html(make_app()(Request("GET", "/")))

    def test_nothing_on_the_page_changes_a_job(self, open_jobs, add):
        add()

        assert 'method="post"' not in open_jobs()


class TestUntrustedTexts:
    def test_escapes_everything_that_came_from_the_site(self, open_jobs, add):
        attack = '"><script>alert(1)</script>'
        add(company=attack, title=attack, location=attack, notes=attack, external_apply_url=f"https://x.com/{attack}")

        page = open_jobs(busca=attack[:10])

        assert "<script>" not in page and "&lt;script&gt;" in page

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", " JaVaScRiPt:alert(1)", "file:///C:/x", "//x.com/a", "http://["])
    def test_only_web_links_become_clickable(self, open_jobs, add, url):
        add(company="Petz", url=url, external_apply_url=url)

        page = open_jobs()

        assert companies(page) == ["Petz"]
        assert "Abrir a vaga" not in page and "Site da empresa" not in page

    def test_the_dashboard_follows_the_same_rule(self, make_app):
        job = application(company="Petz", url="javascript:alert(1)")

        page = html(make_app(unconfirmed=(job,), to_check=(job,), failed=(job,))(Request("GET", "/")))

        assert page.count("Petz: Dev Júnior") == 3 and "javascript:" not in page


class TestFilters:
    def test_searches_company_and_title_ignoring_accents(self, open_jobs, add):
        add(company="Café Ação", title="Analista")
        add(company="Outra", title="Analista")

        assert companies(open_jobs(busca="acao ANALISTA")) == ["Café Ação"]

    def test_by_situation_with_the_count_of_each_one(self, open_jobs, add):
        add(company="A", status=ApplicationStatus.SKIPPED)
        add(company="B", status=ApplicationStatus.SKIPPED)
        add(company="C", status=ApplicationStatus.FAILED)

        page = open_jobs(situacao="ignorada")

        assert companies(page) == ["B", "A"]
        assert "Ignorada (2)" in page and "Erro (1)" in page and "Todas (3)" in page
        assert '<option value="ignorada" selected>' in page
        assert companies(open_jobs(situacao="todas")) == ["C", "B", "A"]

    def test_pending_and_to_check_are_different_situations(self, open_jobs, add):
        pending = ApplicationStatus.MANUAL_APPLICATION_PENDING
        add(company="Site", status=pending, apply_type="site_externo")
        add(company="Conferir", status=pending, apply_type="desconhecido")

        assert companies(open_jobs(situacao="pendente_aplicar_manualmente")) == ["Site"]
        assert companies(open_jobs(situacao="conferir_candidatura")) == ["Conferir"]

    def test_by_platform_offering_only_the_ones_in_the_database(self, open_jobs, add):
        add(company="A", apply_type="site_externo", external_apply_url="https://a.gupy.io/1")
        add(company="B", apply_type="candidatura_simplificada")

        assert companies(open_jobs(onde="Gupy")) == ["A"]
        assert companies(open_jobs(onde="LinkedIn")) == ["B"]
        assert "InHire" not in open_jobs()

    def test_everything_but_inhire(self, open_jobs, add):
        add(company="A", apply_type="site_externo", external_apply_url="https://a.gupy.io/1")
        add(company="B", apply_type="site_externo", external_apply_url="https://b.inhire.app/1")

        assert companies(open_jobs(onde="fora_da_inhire")) == ["A"]

    def test_by_fit(self, open_jobs, add):
        for company, fit in (("Média", 50), ("Alta", 90), ("Baixa", 10)):
            add(company=company, fit_percentage=fit)

        assert companies(open_jobs(ordem="aderencia")) == ["Alta", "Média", "Baixa"]

    def test_says_when_no_job_matches(self, open_jobs, add):
        add()

        assert "Nenhuma vaga com esses filtros" in open_jobs(busca="inexistente")

    def test_unknown_values_fall_back_to_the_default(self, open_jobs, add):
        add(company="Petz")

        assert companies(open_jobs(situacao="xx", ordem="xx", pagina="²")) == ["Petz"]


class TestPages:
    @pytest.fixture(autouse=True)
    def many_jobs(self, add):
        for number in range(1, 121):
            add(company=f"Empresa {number}", title="Dev & Ops")

    def test_shows_fifty_at_a_time_keeping_the_filters(self, open_jobs):
        first = open_jobs(busca="dev & ops", ordem="aderencia")

        assert len(companies(first)) == 50 and "120 vagas" in first and "Página 1 de 3" in first
        assert "busca=dev+%26+ops&amp;ordem=aderencia&amp;pagina=2" in first
        assert companies(open_jobs(pagina="3"))[-1] == "Empresa 1"

    @pytest.mark.parametrize(("page", "shown"), [("0", 1), ("-3", 1), ("999", 3), ("9" * 5000, 1)])
    def test_a_page_out_of_range_shows_the_nearest_one(self, open_jobs, page, shown):
        assert f"Página {shown} de 3" in open_jobs(pagina=page)


class TestResume:
    def test_downloads_with_the_name_the_company_should_see(self, make_app, add, add_pdf):
        job = add(resume_path=add_pdf("data/cvs/2026-10-29_Petz_Dev.pdf"))

        response = make_app()(Request("GET", "/vagas/cv", {"id": str(job.id)}))

        assert (response.status, response.body, response.content_type) == (200, PDF, "application/pdf")
        assert re.fullmatch(r'attachment; filename="Curriculo_\S+\.pdf"', headers(response)["Content-Disposition"])

    def test_opens_in_the_browser(self, make_app, add, add_pdf):
        job = add(resume_path=add_pdf("data/cvs/a.pdf"))

        response = make_app()(Request("GET", "/vagas/cv", {"id": str(job.id), "ver": "1"}))

        assert headers(response)["Content-Disposition"].startswith("inline;")

    def test_without_a_profile_the_file_keeps_its_name(self, make_app, add, add_pdf):
        job = add(resume_path=add_pdf("data/cvs/2026-10-29_Petz_Dev.pdf"))

        response = make_app(base_data=None)(Request("GET", "/vagas/cv", {"id": str(job.id)}))

        assert response.status == 200 and '"2026-10-29-Petz-Dev.pdf"' in headers(response)["Content-Disposition"]

    def test_the_card_offers_the_resume(self, open_jobs, add, add_pdf):
        job = add(resume_path=add_pdf("data/cvs/a.pdf"))

        page = open_jobs()

        assert f'href="/vagas/cv?id={job.id}"' in page and f'href="/vagas/cv?id={job.id}&amp;ver=1"' in page

    def test_a_missing_pdf_is_explained(self, make_app, open_jobs, add):
        job = add(resume_path="data/cvs/sumiu.pdf")

        assert "O PDF do CV não está mais na pasta" in open_jobs() and "/vagas/cv?" not in open_jobs()
        response = make_app()(Request("GET", "/vagas/cv", {"id": str(job.id)}))
        assert response.status == 404 and "O PDF do CV desta vaga não está mais na pasta" in html(response)

    def test_a_job_without_resume_offers_none(self, open_jobs, add):
        add(resume_path=None)

        assert "PDF" not in open_jobs()

    @pytest.mark.parametrize("job_id", ["", "999", "abc", "../../personal/cv_base.json"])
    def test_an_unknown_job(self, make_app, job_id):
        response = make_app()(Request("GET", "/vagas/cv", {"id": job_id}))

        assert response.status == 404 and "Vaga não encontrada" in html(response)

    def test_reading_never_changes_the_database(self, make_app, open_jobs, add, applications):
        job = add()

        open_jobs()
        make_app()(Request("GET", "/vagas/cv", {"id": str(job.id)}))

        assert applications.list_all() == [job]


class TestDashboardLinks:
    def test_each_number_leads_to_its_jobs(self, make_app):
        failed = application(company="Petz")

        page = html(make_app(manual_pending=3, inhire_pending=2, failed=(failed,))(Request("GET", "/")))

        assert 'href="/vagas?situacao=prontas_para_enviar"' in page
        assert 'href="/vagas?situacao=pendente_aplicar_manualmente&amp;onde=fora_da_inhire"' in page
        assert 'href="/vagas?situacao=pendente_aplicar_manualmente&amp;onde=InHire"' in page
        assert 'href="/vagas?situacao=erro"' in page
        assert "planilha" not in page

    def test_the_lists_match_the_numbers(self, applications, questions, database, pending_jobs, open_jobs, add):
        pending, blocked = ApplicationStatus.MANUAL_APPLICATION_PENDING, ApplicationStatus.UNKNOWN_QUESTION_PENDING
        easy, external = "candidatura_simplificada", "site_externo"
        inhire = "https://a.inhire.app/1"
        add(company="Pronta", apply_type=easy)
        add(company="Ensaiada", apply_type=easy, status=ApplicationStatus.REHEARSED)
        add(company="Do comando cv")
        add(company="Site", apply_type=external, status=pending, external_apply_url="https://a.gupy.io/1")
        add(company="Site sem link", apply_type=external, status=pending)
        add(company="Conferir", apply_type="desconhecido", status=pending)
        add(company="InHire", apply_type=external, status=pending, external_apply_url=inhire)
        add(company="InHire travada", apply_type=external, status=blocked, external_apply_url=inhire)
        add(company="Travada", apply_type=easy, status=blocked)
        summary = DailySummaryBuilder(applications, questions, SqliteCompanyResponseRepository(database), pending_jobs).build(MOMENT.date())

        def shown(**query) -> int:
            return len(companies(open_jobs(**query)))

        assert shown(situacao="prontas_para_enviar") == summary.ready_to_send == 2
        assert shown(situacao=pending, onde="fora_da_inhire") == summary.manual_pending == 2
        assert shown(situacao=pending, onde="InHire") == summary.inhire_pending == 1
        assert shown(situacao="conferir_candidatura") == len(summary.to_check) == 1
        assert shown(situacao=blocked, onde="fora_da_inhire") == summary.question_pending == 1
        assert shown(situacao=blocked, onde="InHire") == summary.inhire_question_pending == 1

    def test_the_blocked_jobs_are_split_by_who_has_every_answer(
        self, applications, questions, database, pending_jobs, open_jobs, add, tmp_path
    ):
        easy = {"apply_type": "candidatura_simplificada", "resume_path": "data/cvs/cv.pdf"}
        inhire = {**easy, "apply_type": "site_externo", "external_apply_url": "https://a.inhire.app/1"}
        for company, asked, kind in [
            ("Respondida", "Pretensão salarial?", easy), ("Travada", "Por que nós?", easy),
            ("InHire respondida", "Pretensão salarial", inhire), ("InHire travada", "Por que nós?", inhire),
        ]:
            tracker_for(tmp_path).record_unknown_questions(add(company=company, **kind), [text_field(asked)])
        summary = DailySummaryBuilder(
            applications, questions, SqliteCompanyResponseRepository(database), pending_jobs
        ).build(MOMENT.date())

        def shown(situation: str, where: str) -> list[str]:
            return companies(open_jobs(situacao=situation, onde=where))

        assert shown("pergunta_respondida", "fora_da_inhire") == ["Respondida"] and summary.question_answered == 1
        assert shown("pergunta_esperando", "fora_da_inhire") == ["Travada"] and summary.question_waiting == 1
        assert shown("pergunta_respondida", "InHire") == ["InHire respondida"] and summary.inhire_question_answered == 1
        assert shown("pergunta_esperando", "InHire") == ["InHire travada"] and summary.inhire_question_waiting == 1

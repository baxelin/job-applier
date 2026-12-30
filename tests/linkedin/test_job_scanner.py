from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from job_applier.linkedin.job_scanner import JobScanner
from job_applier.linkedin.linkedin_browser import JobBrowser, PageLoadError
from job_applier.linkedin.pacer import Pacer
from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.linkedin.search_log_recovery import SearchLogRecovery
from job_applier.models.base import Locale
from job_applier.models.job_application import ApplicationStatus, ScanStatus
from job_applier.models.job_posting import JobPosting
from job_applier.models.skip_reason import SkipReason
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator
from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.job_discovery_repository import SqliteJobDiscoveryRepository
from job_applier.storage.search_progress_repository import (
    SearchProgressRepository,
    SqliteSearchProgressRepository,
)
from job_applier.storage.unreadable_job_repository import (
    SqliteUnreadableJobRepository,
    UnreadableJobRepository,
)
from tests.factories import database_for, tracker_for
from tests.linkedin.pages import current_job_page, job_page, search_page
from tests.matching.foreign_jobs import FRENCH, GERMAN, ITALIAN, SPANISH
from tests.storage.conftest import application

TODAY = date(2026, 10, 29)
NOW = datetime(2026, 10, 29, 9, 0)


class FakeBrowser(JobBrowser):
    """Simula o LinkedIn: páginas de busca (por número de página) e páginas de vaga (por id)."""

    def __init__(
        self,
        search_pages: list[list[str | tuple[str, str, str]]],
        job_pages: dict[str, str],
        job_url: str | None = None,
        search_text: str = "Vagas",
    ) -> None:
        self._search_pages = search_pages
        self._search_text = search_text
        self._job_pages = job_pages
        self._job_url = job_url
        self.opened_jobs: list[str] = []
        self.snapshots: list[str] = []
        self.searched_urls: list[str] = []

    def open_search(self, url: str) -> PageSnapshot:
        self.searched_urls.append(url)
        start = int(parse_qs(urlsplit(url).query).get("start", ["0"])[0])
        page = start // 25
        ids = self._search_pages[page] if page < len(self._search_pages) else []
        return PageSnapshot(url=url, html=search_page(*ids), text=self._search_text)

    def open_job(self, linkedin_id: str) -> PageSnapshot:
        self.opened_jobs.append(linkedin_id)
        url = self._job_url or JobPosting.url_for(linkedin_id)
        return PageSnapshot(url=url, html=self._job_pages[linkedin_id], text="Página da vaga " * 500)

    def save_snapshot(self, name: str) -> Path:
        self.snapshots.append(name)
        return Path(f"data/debug/{name}.html")


class LateBrowser(FakeBrowser):
    """A primeira abertura de cada página de busca listada em late_pages vem sem as vagas."""

    def __init__(self, *args, late_pages: set[int], **options) -> None:
        super().__init__(*args, **options)
        self._late_pages = set(late_pages)

    def open_search(self, url: str) -> PageSnapshot:
        snapshot = super().open_search(url)
        page = int(parse_qs(urlsplit(url).query).get("start", ["0"])[0]) // 25
        if page in self._late_pages:
            self._late_pages.remove(page)
            return PageSnapshot(url=url, html=search_page(), text=snapshot.text)
        return snapshot


class FakePdfExporter:
    def export(self, html: str) -> bytes:
        return b"%PDF-fake"


BROKEN_PAGE = "<html><body><h1>Layout novo</h1></body></html>"


def dev_job(title: str = "Desenvolvedor Python Júnior") -> str:
    return job_page(title=title, description="<p>Python, Docker e React para nosso time de produto.</p>")


@pytest.fixture
def applications(tmp_path) -> SqliteApplicationRepository:
    return SqliteApplicationRepository(database_for(tmp_path))


@pytest.fixture
def make_scanner(example_base_data, applications, tmp_path):
    def build(
        browser: JobBrowser,
        max_jobs: int | None = None,
        progress: SearchProgressRepository | None = None,
        unreadable: UnreadableJobRepository | None = None,
        on_easy_apply_resume=None,
        now=lambda: NOW,
        today=TODAY,
        **settings_changes,
    ) -> JobScanner:
        settings = example_base_data.settings.model_copy(
            update={"searches": example_base_data.settings.searches[:1], **settings_changes}
        )
        generator = ResumeGenerator(
            example_base_data, ResumeArchive(tmp_path / "data" / "cvs"), exporter=FakePdfExporter(), today=lambda: TODAY
        )
        return JobScanner(
            browser,
            settings,
            generator,
            tracker_for(tmp_path),
            applications,
            Pacer(settings, sleep=lambda seconds: None),
            today=lambda: today,
            max_jobs=max_jobs,
            progress=progress,
            unreadable=unreadable,
            on_easy_apply_resume=on_easy_apply_resume,
            now=now,
            discoveries=SqliteJobDiscoveryRepository(database_for(tmp_path)),
        )

    return build


class TestJobScanner:
    def test_records_new_jobs_with_resume_and_skips_processed_ones(self, make_scanner, applications):
        applications.save(application(job_key=JobPosting.url_for("2"), url=JobPosting.url_for("2")))
        browser = FakeBrowser([["1", "2", "3"]], {"1": dev_job(), "3": dev_job("Desenvolvedor Full Stack Júnior")})

        result = make_scanner(browser).run()

        assert browser.opened_jobs == ["1", "3"]
        assert (result.status, result.jobs_seen, result.jobs_recorded) == (ScanStatus.COMPLETED, 2, 2)
        recorded = {item.url: item for item in applications.list_all()}
        assert recorded[JobPosting.url_for("1")].status is ApplicationStatus.CV_GENERATED
        assert recorded[JobPosting.url_for("1")].resume_path.endswith(".pdf")
        assert recorded[JobPosting.url_for("1")].apply_type == "candidatura_simplificada"

    def test_next_run_asks_only_for_jobs_published_since_the_completed_search(self, make_scanner, tmp_path):
        progress = SqliteSearchProgressRepository(database_for(tmp_path))
        make_scanner(FakeBrowser([["1"]], {"1": dev_job()}), progress=progress).run()
        browser = FakeBrowser([["2"]], {"2": dev_job("Desenvolvedor Vue Júnior")})

        make_scanner(browser, progress=progress, now=lambda: NOW + timedelta(hours=26)).run()

        assert parse_qs(urlsplit(browser.searched_urls[0]).query)["f_TPR"] == [f"r{(26 + 24) * 3600}"]

    def test_a_search_stopped_by_the_run_limit_keeps_its_window(self, make_scanner, tmp_path, example_base_data):
        progress = SqliteSearchProgressRepository(database_for(tmp_path))
        make_scanner(FakeBrowser([["1", "2"]], {"1": dev_job()}), max_jobs=1, progress=progress).run()

        assert progress.last_completed(example_base_data.settings.searches[0].key()) is None

    def test_a_search_that_reaches_the_end_is_marked_with_its_start(self, make_scanner, tmp_path, example_base_data):
        progress = SqliteSearchProgressRepository(database_for(tmp_path))
        make_scanner(FakeBrowser([["1"]], {"1": dev_job()}), progress=progress).run()

        assert progress.last_completed(example_base_data.settings.searches[0].key()) == NOW

    def test_reads_more_than_three_pages_and_stops_when_a_page_repeats(self, make_scanner, example_base_data):
        scan = example_base_data.settings.scan.model_copy(update={"max_pages_per_search": 10})
        pages = [[str(number)] for number in range(1, 6)] + [["5"]] * 5
        browser = FakeBrowser(pages, {str(number): dev_job(f"Dev {number} Júnior") for number in range(1, 6)})

        make_scanner(browser, scan=scan).run()

        assert browser.opened_jobs == ["1", "2", "3", "4", "5"]
        assert len(browser.searched_urls) == 6

    def test_follows_pages_until_an_empty_one(self, make_scanner):
        browser = FakeBrowser([["1"], ["2"]], {"1": dev_job(), "2": dev_job("Desenvolvedor Vue Júnior")})

        make_scanner(browser).run()

        assert browser.opened_jobs == ["1", "2"]

    def test_skips_forbidden_titles_and_support_roles_without_resume(self, make_scanner, applications):
        support = job_page(
            title="Assistente de TI",
            description="<p>Prestar suporte aos usuários, chamados no help desk, hardware e redes.</p>",
        )
        browser = FakeBrowser([["1", "2"]], {"1": dev_job("Desenvolvedor Python Sênior"), "2": support})

        make_scanner(browser).run()

        notes = {item.url: (item.status, item.notes, item.resume_path) for item in applications.list_all()}
        assert notes[JobPosting.url_for("1")] == (ApplicationStatus.SKIPPED, "Título contém 'sênior'", None)
        assert notes[JobPosting.url_for("2")] == (ApplicationStatus.SKIPPED, "Vaga de suporte", None)

    def test_skips_jobs_in_a_language_the_person_does_not_accept(self, make_scanner, applications, example_base_data):
        filters = example_base_data.settings.filters.model_copy(update={"job_languages": [Locale.PT]})
        english = job_page(
            title="Python Developer",
            description="<p>We are looking for a developer with experience in Python and Docker for our team.</p>",
        )
        browser = FakeBrowser([["1", "2"]], {"1": dev_job(), "2": english})

        make_scanner(browser, filters=filters).run()

        notes = {item.url: (item.status, item.notes, item.resume_path) for item in applications.list_all()}
        assert notes[JobPosting.url_for("1")][0] is ApplicationStatus.CV_GENERATED
        assert notes[JobPosting.url_for("2")] == (ApplicationStatus.SKIPPED, "Vaga em inglês, idioma não aceito", None)

    @pytest.mark.parametrize("languages", [[Locale.PT, Locale.EN], [Locale.PT]])
    @pytest.mark.parametrize(
        ("text", "language"),
        [(SPANISH, "espanhol"), (GERMAN, "alemão"), (FRENCH, "francês"), (ITALIAN, "italiano")],
    )
    def test_skips_jobs_in_other_languages_without_resume_or_application(
        self, make_scanner, applications, example_base_data, languages, text, language
    ):
        filters = example_base_data.settings.filters.model_copy(update={"job_languages": languages})
        browser = FakeBrowser([["1"]], {"1": job_page(title="Junior Developer", description=f"<p>{text}</p>")})
        sent = []

        make_scanner(browser, on_easy_apply_resume=sent.append, filters=filters).run()

        [recorded] = applications.list_all()
        assert (recorded.status, recorded.notes, recorded.resume_path) == (
            ApplicationStatus.SKIPPED,
            f"Vaga em {language}, idioma não aceito",
            None,
        )
        assert sent == []

    def test_skips_a_repost_with_the_same_company_and_title(self, make_scanner, applications):
        browser = FakeBrowser([["1", "2"]], {"1": dev_job(), "2": dev_job("desenvolvedor  python júnior")})

        make_scanner(browser).run()

        notes = {item.url: (item.status, item.notes, item.resume_path) for item in applications.list_all()}
        assert notes[JobPosting.url_for("1")][0] is ApplicationStatus.CV_GENERATED
        assert notes[JobPosting.url_for("2")] == (
            ApplicationStatus.SKIPPED,
            "Vaga repetida: mesma empresa e título de outra já registrada",
            None,
        )

    def test_skips_jobs_below_the_minimum_fit(self, make_scanner, applications, example_base_data):
        filters = example_base_data.settings.filters.model_copy(update={"minimum_fit_percentage": 60})
        browser = FakeBrowser([["1"]], {"1": job_page(description="<p>Python, Java e Kotlin no backend.</p>")})

        make_scanner(browser, filters=filters).run()

        [recorded] = applications.list_all()
        assert recorded.status is ApplicationStatus.SKIPPED
        assert recorded.notes.startswith("Aderência de ") and recorded.notes.endswith("abaixo do mínimo de 60%")
        assert recorded.resume_path is None

    def test_jobs_citing_few_technologies_are_not_filtered_by_fit(self, make_scanner, applications, example_base_data):
        filters = example_base_data.settings.filters.model_copy(
            update={"minimum_fit_percentage": 60, "minimum_terms_for_fit": 3}
        )
        browser = FakeBrowser(
            [["1", "2"]],
            {
                "1": job_page(description="<p>Estágio em desenvolvimento com Java.</p>"),
                "2": job_page(title="Desenvolvedor Back-end Júnior", description="<p>Java, Kotlin e Go.</p>"),
            },
        )

        make_scanner(browser, filters=filters).run()

        status = {item.url: item.status for item in applications.list_all()}
        assert status[JobPosting.url_for("1")] is ApplicationStatus.CV_GENERATED
        assert status[JobPosting.url_for("2")] is ApplicationStatus.SKIPPED

    def test_outside_the_accepted_cities_only_remote_jobs_get_a_resume(
        self, make_scanner, applications, example_base_data
    ):
        filters = example_base_data.settings.filters.model_copy(update={"on_site_cities": ["São Paulo"]})
        rio = "Rio de Janeiro, RJ · há 1 dia · 10 pessoas clicaram em Candidate-se"
        browser = FakeBrowser(
            [["1", "2", "3"]],
            {
                "1": current_job_page(job_id="1", title="Dev Júnior", top_line=rio, workplace="Presencial"),
                "2": current_job_page(job_id="2", title="Dev Front Júnior", top_line=rio, workplace="Remoto"),
                "3": current_job_page(
                    job_id="3", title="Dev Back Júnior", top_line="São Paulo, SP · há 1 dia", workplace="Híbrido"
                ),
            },
        )

        make_scanner(browser, filters=filters).run()

        notes = {item.url: (item.status, item.notes) for item in applications.list_all()}
        assert notes[JobPosting.url_for("1")] == (
            ApplicationStatus.SKIPPED,
            "Presencial fora de São Paulo (Rio de Janeiro, RJ)",
        )
        assert notes[JobPosting.url_for("2")][0] is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert notes[JobPosting.url_for("3")][0] is ApplicationStatus.MANUAL_APPLICATION_PENDING

    def test_discards_a_repost_from_the_results_list_without_opening(self, make_scanner, applications):
        applications.save(application(company="Empresa X", title="Desenvolvedor Python Júnior"))
        browser = FakeBrowser([[("9", "Desenvolvedor Python Júnior", "Empresa X"), "10"]], {"10": dev_job()})

        make_scanner(browser).run()

        assert browser.opened_jobs == ["10"]

    def test_discards_blocked_companies_from_the_results_list_without_opening(self, make_scanner, applications):
        browser = FakeBrowser(
            [[("1", "Desenvolvedor Júnior", "BairesDev"), ("2", "Desenvolvedor Júnior", "Empresa Boa")]],
            {"2": dev_job()},
        )

        make_scanner(browser).run()

        assert browser.opened_jobs == ["2"]
        assert [item.url for item in applications.list_all()] == [JobPosting.url_for("2")]

    def test_discards_forbidden_titles_from_the_results_list_without_opening(self, make_scanner):
        browser = FakeBrowser([[("1", "Desenvolvedor Python Pleno", "Empresa X"), "2"]], {"2": dev_job()})

        make_scanner(browser).run()

        assert browser.opened_jobs == ["2"]

    def test_saves_only_the_first_search_page_of_the_run(self, make_scanner):
        browser = FakeBrowser([["1"], ["2"]], {"1": dev_job(), "2": dev_job("Desenvolvedor Vue Júnior")})

        make_scanner(browser).run()

        assert browser.snapshots == ["busca"]

    def test_skips_blocked_companies_found_only_after_opening(self, make_scanner, applications):
        browser = FakeBrowser([["1"]], {"1": current_job_page(job_id="1", company="BairesDev")})

        make_scanner(browser).run()

        [recorded] = applications.list_all()
        assert (recorded.status, recorded.notes, recorded.resume_path) == (
            ApplicationStatus.SKIPPED,
            "Empresa bloqueada (BairesDev)",
            None,
        )

    def test_reads_jobs_in_the_current_linkedin_layout(self, make_scanner, applications):
        browser = FakeBrowser([["1"]], {"1": current_job_page(job_id="1")})

        result = make_scanner(browser).run()

        [recorded] = applications.list_all()
        assert result.jobs_recorded == 1
        assert recorded.company == "Jungle Gaming"

    def test_external_job_gets_resume_and_waits_for_manual_application(self, make_scanner, applications):
        browser = FakeBrowser([["1"]], {"1": current_job_page(job_id="1", apply_href="https://empresa.example/vaga-1")})

        make_scanner(browser).run()

        [recorded] = applications.list_all()
        assert recorded.status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert recorded.external_apply_url == "https://empresa.example/vaga-1"
        assert recorded.resume_path.endswith(".pdf")

    def test_external_job_without_link_stays_pending_and_saves_the_page(self, make_scanner, applications):
        button = '<button class="jobs-apply-button" aria-label="Candidatar-se no site da empresa">Candidatar-se</button>'
        page = job_page(description="<p>Python e Docker no nosso produto.</p>", apply_button=button)
        browser = FakeBrowser([["1"]], {"1": page})

        make_scanner(browser).run()

        [recorded] = applications.list_all()
        assert recorded.status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert recorded.external_apply_url is None
        assert browser.snapshots == ["busca", "vaga-1"]

    def test_job_without_a_known_apply_button_waits_for_the_user_and_saves_the_page(self, make_scanner, applications):
        page = job_page(description="<p>Python e Docker no nosso produto.</p>", apply_button="")
        browser, sent = FakeBrowser([["1"]], {"1": page}), []

        make_scanner(browser, on_easy_apply_resume=sent.append).run()

        [recorded] = applications.list_all()
        assert recorded.needs_apply_check and sent == []
        assert browser.snapshots == ["busca", "vaga-1-candidatura"]

    def test_pending_external_jobs_count_towards_the_daily_limit(self, make_scanner, applications):
        applications.save(
            application(
                job_key="antiga",
                status=ApplicationStatus.MANUAL_APPLICATION_PENDING,
                created_at=TODAY.isoformat() + "T08:00:00",
            )
        )
        browser = FakeBrowser([["1"]], {"1": dev_job()})

        result = make_scanner(browser, daily_application_limit=1).run()

        assert browser.opened_jobs == []
        assert result.reason == "Limite diário de vagas atingido."

    def test_stops_at_the_daily_limit_counting_todays_resumes(self, make_scanner, applications):
        applications.save(application(job_key="antiga", created_at=TODAY.isoformat() + "T08:00:00"))
        browser = FakeBrowser([["1", "2"]], {"1": dev_job(), "2": dev_job()})

        result = make_scanner(browser, daily_application_limit=2).run()

        assert browser.opened_jobs == ["1"]
        assert result.reason == "Limite diário de vagas atingido."

    def test_stops_at_the_run_limit(self, make_scanner):
        browser = FakeBrowser([["1", "2"]], {"1": dev_job(), "2": dev_job()})

        result = make_scanner(browser, max_jobs=1).run()

        assert browser.opened_jobs == ["1"]
        assert "Limite desta execução" in result.reason

    def test_stops_immediately_on_security_check_saving_the_page(self, make_scanner, applications):
        browser = FakeBrowser(
            [["1", "2"]], {"1": dev_job(), "2": dev_job()}, job_url="https://www.linkedin.com/checkpoint/challenge/x"
        )

        result = make_scanner(browser).run()

        assert result.status is ScanStatus.STOPPED
        assert "verificação de segurança" in result.reason
        assert browser.opened_jobs == ["1"]
        assert browser.snapshots == ["busca", "bloqueio"]
        assert applications.list_all() == []

    def test_unexpected_browser_error_stops_keeping_the_counts(self, make_scanner):
        class FailingBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                if linkedin_id == "2":
                    raise RuntimeError("Element is not attached to the DOM")
                return super().open_job(linkedin_id)

        browser = FailingBrowser([["1", "2", "3"]], {"1": dev_job(), "3": dev_job()})

        result = make_scanner(browser).run()

        assert result.status is ScanStatus.STOPPED
        assert "Element is not attached to the DOM" in result.reason
        assert (result.jobs_seen, result.jobs_recorded) == (1, 1)

    def test_job_page_that_does_not_load_is_left_for_the_next_run(self, make_scanner, applications):
        class SlowBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                if linkedin_id == "2":
                    raise PageLoadError(JobPosting.url_for(linkedin_id), attempts=2)
                return super().open_job(linkedin_id)

        browser = SlowBrowser([["1", "2", "3"]], {"1": dev_job(), "3": dev_job("Desenvolvedor Vue Júnior")})

        result = make_scanner(browser).run()

        assert result.status is ScanStatus.COMPLETED
        assert browser.opened_jobs == ["1", "3"]
        assert JobPosting.url_for("2") not in {item.url for item in applications.list_all()}

    def test_a_search_with_pages_that_did_not_load_keeps_its_window(self, make_scanner, tmp_path, example_base_data):
        class SlowBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                raise PageLoadError(JobPosting.url_for(linkedin_id), attempts=2)

        progress = SqliteSearchProgressRepository(database_for(tmp_path))

        make_scanner(SlowBrowser([["1"]], {}), progress=progress).run()

        assert progress.last_completed(example_base_data.settings.searches[0].key()) is None

    def test_search_page_that_does_not_load_ends_only_that_search(self, make_scanner, tmp_path, example_base_data):
        class SlowBrowser(FakeBrowser):
            def open_search(self, url: str) -> PageSnapshot:
                raise PageLoadError(url, attempts=2)

        progress = SqliteSearchProgressRepository(database_for(tmp_path))
        browser = SlowBrowser([["1"]], {"1": dev_job()})

        result = make_scanner(browser, progress=progress).run()

        assert result.status is ScanStatus.COMPLETED
        assert browser.opened_jobs == []
        assert progress.last_completed(example_base_data.settings.searches[0].key()) is None

    def test_stops_after_consecutive_pages_that_did_not_load(self, make_scanner, example_base_data):
        class SlowBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                if linkedin_id == "1":
                    return super().open_job(linkedin_id)
                self.opened_jobs.append(linkedin_id)
                raise PageLoadError(JobPosting.url_for(linkedin_id), attempts=2)

        browser = SlowBrowser([["1", "2", "3", "4"]], {"1": dev_job()})
        scan = example_base_data.settings.scan.model_copy(update={"max_consecutive_extraction_errors": 2})

        result = make_scanner(browser, scan=scan).run()

        assert result.status is ScanStatus.STOPPED
        assert "2 páginas seguidas não carregaram" in result.reason
        assert browser.opened_jobs == ["1", "2", "3"]
        assert result.jobs_seen == 1

    def test_stops_after_consecutive_unrecognized_pages(self, make_scanner, example_base_data):
        broken = "<html><body><h1>Layout novo</h1></body></html>"
        browser = FakeBrowser([["1", "2", "3", "4"]], {"1": broken, "2": dev_job(), "3": broken, "4": broken})
        scan = example_base_data.settings.scan.model_copy(update={"max_consecutive_extraction_errors": 2})

        result = make_scanner(browser, scan=scan).run()

        assert result.status is ScanStatus.STOPPED
        assert "layout do LinkedIn pode ter mudado" in result.reason
        assert browser.snapshots == ["busca", "vaga-1", "vaga-3", "vaga-4"]
        assert result.jobs_seen == 1


class TestInterruptedScan:
    def test_knows_what_was_done_until_the_interruption(self, make_scanner):
        class InterruptedBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                if linkedin_id == "3":
                    raise KeyboardInterrupt
                return super().open_job(linkedin_id)

        scanner = make_scanner(
            InterruptedBrowser([["1", "2", "3"]], {"1": dev_job(), "2": dev_job("Desenvolvedor Vue Júnior")})
        )
        with pytest.raises(KeyboardInterrupt):
            scanner.run()

        result = scanner.stopped("Interrompida.")

        assert (result.status, result.jobs_seen, result.jobs_recorded) == (ScanStatus.STOPPED, 2, 2)
        assert result.reason == "Interrompida. Até ali: 2 vagas vistas, 2 registradas."


class TestSearchesThatWereNotFullyRead:
    """A janela da busca só avança quando tudo foi lido; senão as vagas que falharam sumiriam sem aviso."""

    @pytest.fixture
    def progress(self, tmp_path) -> SearchProgressRepository:
        return SqliteSearchProgressRepository(database_for(tmp_path))

    @pytest.fixture
    def unreadable(self, tmp_path) -> UnreadableJobRepository:
        return SqliteUnreadableJobRepository(database_for(tmp_path))

    @pytest.fixture
    def last_completed(self, progress, example_base_data):
        return lambda: progress.last_completed(example_base_data.settings.searches[0].key())

    def test_first_page_without_jobs_keeps_the_window_and_says_why(self, make_scanner, progress, last_completed):
        browser = FakeBrowser([[]], {})

        result = make_scanner(browser, progress=progress).run()

        assert last_completed() is None
        assert result.status is ScanStatus.COMPLETED
        assert "nenhuma vaga reconhecida" in result.reason
        assert "mesma janela" in result.reason
        assert browser.snapshots == ["busca", "busca-nao-reconhecida"]

    def test_fewer_jobs_than_announced_is_an_unrecognized_layout(self, make_scanner, progress, last_completed):
        """Com o card irreconhecível, sobra só o link da vaga aberta ao lado: uma vaga, e não zero."""
        browser = FakeBrowser([["1"]], {"1": dev_job()}, search_text="Vagas\n99 + resultados\nBrasil")

        result = make_scanner(browser, progress=progress).run()

        assert last_completed() is None
        assert "99 ou mais resultados" in result.reason and "layout" in result.reason
        assert result.jobs_recorded == 1

    def test_first_page_that_shows_the_jobs_late_is_read_again(self, make_scanner, progress, last_completed):
        browser = LateBrowser([["1"]], {"1": dev_job()}, late_pages={0})

        result = make_scanner(browser, progress=progress).run()

        assert browser.opened_jobs == ["1"]
        assert last_completed() == NOW
        assert result.reason == "Todas as buscas foram percorridas."

    def test_empty_page_after_a_full_one_is_confirmed_before_ending(self, make_scanner, progress, last_completed):
        first_page = [str(number) for number in range(100, 125)]
        pages = {job_id: dev_job(f"Dev {job_id} Júnior") for job_id in [*first_page, "200"]}
        browser = LateBrowser([first_page, ["200"]], pages, late_pages={1})

        make_scanner(browser, progress=progress).run()

        assert browser.opened_jobs[-1] == "200"
        assert last_completed() == NOW

    def test_empty_page_after_a_full_one_is_the_end_when_confirmed(self, make_scanner, progress, last_completed):
        first_page = [str(number) for number in range(100, 125)]
        browser = FakeBrowser([first_page], {job_id: dev_job(f"Dev {job_id} Júnior") for job_id in first_page})

        make_scanner(browser, progress=progress).run()

        assert len(browser.searched_urls) == 3
        assert last_completed() == NOW

    def test_unreadable_job_keeps_the_window_and_is_named(self, make_scanner, progress, last_completed):
        browser = FakeBrowser([["1", "2"]], {"1": BROKEN_PAGE, "2": dev_job()})

        result = make_scanner(browser, progress=progress).run()

        assert last_completed() is None
        assert result.status is ScanStatus.COMPLETED
        assert "vaga 1 não pôde ser lida" in result.reason

    def test_job_that_did_not_load_is_named_in_the_reason(self, make_scanner, progress, last_completed):
        class SlowBrowser(FakeBrowser):
            def open_job(self, linkedin_id: str) -> PageSnapshot:
                raise PageLoadError(JobPosting.url_for(linkedin_id), attempts=2)

        result = make_scanner(SlowBrowser([["1"]], {}), progress=progress).run()

        assert last_completed() is None
        assert "vaga 1 não carregou" in result.reason

    def test_unreadable_job_is_opened_once_per_run_and_holds_every_search_that_lists_it(
        self, make_scanner, progress, example_base_data
    ):
        first = example_base_data.settings.searches[0]
        second = first.model_copy(update={"keywords": "Outra busca"})
        browser = FakeBrowser([["1", "2"]], {"1": BROKEN_PAGE, "2": dev_job()})

        make_scanner(browser, progress=progress, searches=[first, second]).run()

        assert browser.opened_jobs == ["1", "2"]
        assert progress.last_completed(first.key()) is None
        assert progress.last_completed(second.key()) is None

    def test_job_unreadable_on_three_days_stops_holding_the_search(
        self, make_scanner, progress, unreadable, last_completed
    ):
        def run_on(day: date):
            browser = FakeBrowser([["1"]], {"1": BROKEN_PAGE})
            result = make_scanner(browser, progress=progress, unreadable=unreadable, today=day).run()
            return browser.opened_jobs, result.reason

        for days in range(3):
            opened, _ = run_on(TODAY + timedelta(days=days))
            assert opened == ["1"]
            assert last_completed() is None
        opened, reason = run_on(TODAY + timedelta(days=3))

        assert opened == []
        assert last_completed() == NOW
        assert "Desisti" in reason and JobPosting.url_for("1") in reason

    def test_repeating_on_the_same_day_does_not_give_up(self, make_scanner, progress, unreadable, last_completed):
        for _ in range(5):
            browser = FakeBrowser([["1"]], {"1": BROKEN_PAGE})
            make_scanner(browser, progress=progress, unreadable=unreadable).run()

        assert browser.opened_jobs == ["1"]
        assert last_completed() is None

    def test_failures_of_a_new_layout_are_not_blamed_on_the_jobs(self, make_scanner, unreadable, example_base_data):
        scan = example_base_data.settings.scan.model_copy(update={"max_consecutive_extraction_errors": 2})
        browser = FakeBrowser([["1", "2", "3"]], {"1": BROKEN_PAGE, "2": BROKEN_PAGE})

        result = make_scanner(browser, unreadable=unreadable, scan=scan).run()

        assert "layout do LinkedIn pode ter mudado" in result.reason
        assert unreadable.failed_days("1") == unreadable.failed_days("2") == 0


class TestWhichSearchFoundTheJob:
    FIRST, SECOND = "Desenvolvedor Júnior (São Paulo, SP)", "Estágio Desenvolvimento de Software (São Paulo, SP)"

    @pytest.fixture
    def scan(self, make_scanner, example_base_data):
        def run(browser: FakeBrowser) -> None:
            make_scanner(browser, searches=example_base_data.settings.searches[:2]).run()

        return run

    def test_registers_every_search_that_found_the_job(self, scan, applications):
        scan(FakeBrowser([["1"]], {"1": dev_job()}))

        assert applications.list_all()[0].searches == (self.FIRST, self.SECOND)

    def test_registers_what_was_skipped_without_opening(self, scan, tmp_path):
        scan(FakeBrowser([[("1", "Desenvolvedor Sênior", "Empresa X"), ("2", "Dev", "BairesDev")]], {}))

        skipped = SqliteJobDiscoveryRepository(database_for(tmp_path)).list_skipped()
        assert [(item.linkedin_id, SkipReason.of_text(item.reason)) for item in skipped] == [
            ("1", SkipReason.TITLE), ("2", SkipReason.BLOCKED_COMPANY),
        ]

    def test_a_republished_job_is_grouped_as_repeated(self, scan, applications, tmp_path):
        applications.save(application(company="Empresa X", title="Desenvolvedor Python Júnior"))
        scan(FakeBrowser([[("9", "Desenvolvedor Python Júnior", "Empresa X")]], {}))

        [skipped] = SqliteJobDiscoveryRepository(database_for(tmp_path)).list_skipped()
        assert SkipReason.of_text(skipped.reason) is SkipReason.REPEATED

    def test_every_reason_to_skip_an_open_job_has_a_group(self, scan, applications):
        pages = {
            "1": dev_job("Desenvolvedor Sênior"),
            "2": job_page(title="Analista de TI", description="<p>Help desk, service desk e suporte técnico.</p>"),
            "3": job_page(title="Entwickler", description=f"<p>{GERMAN}</p>"),
        }
        scan(FakeBrowser([list(pages)], pages))

        reasons = [SkipReason.of(item) for item in reversed(applications.list_all())]
        assert reasons == [SkipReason.TITLE, SkipReason.UNWANTED_AREA, SkipReason.LANGUAGE]

    def test_the_log_tells_the_same_story(self, scan, applications, tmp_path, caplog):
        """A recuperação das vagas antigas depende dos textos que a busca escreve no log."""
        with caplog.at_level("INFO"):
            scan(FakeBrowser([["1", ("2", "Dev", "BairesDev")]], {"1": dev_job()}))
        logs = tmp_path / "logs"
        logs.mkdir()
        lines = "".join(f"29/10 09:00:00 {record.getMessage()}\n" for record in caplog.records)
        (logs / "2026-10-29.log").write_text(lines, encoding="utf-8")
        other = tmp_path / "outra"
        discoveries = SqliteJobDiscoveryRepository(database_for(other))
        copy = SqliteApplicationRepository(database_for(other))
        copy.save(applications.list_all()[0])

        SearchLogRecovery(logs, discoveries).run()

        assert copy.list_all()[0].searches == (self.FIRST,)
        assert [item.linkedin_id for item in discoveries.list_skipped()] == ["2"]

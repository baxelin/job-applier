import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from job_applier.linkedin.job_page_parser import JobExtractionError, JobPageParser
from job_applier.linkedin.linkedin_browser import JobBrowser, PageLoadError
from job_applier.linkedin.pacer import Pacer
from job_applier.linkedin.run_stop import StopRun
from job_applier.linkedin.search_results_parser import JobCard, SearchResultsParser
from job_applier.linkedin.search_url_builder import LinkedInSearchUrlBuilder
from job_applier.linkedin.search_window import SearchWindow
from job_applier.linkedin.session_guard import SessionBlockedError, SessionGuard
from job_applier.matching.location_policy import LocationPolicy
from job_applier.matching.word_filter import WordFilter
from job_applier.models.automation_settings import AutomationSettings, SearchQuery
from job_applier.models.base import Locale
from job_applier.models.job_application import JobApplication, ScanStatus
from job_applier.models.job_posting import ApplyType, JobPosting
from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.resume.resume_generator import JobEvaluation, ResumeGenerator
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.application_tracker import ApplicationTracker
from job_applier.storage.search_progress_repository import SearchProgressRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScanResult:
    status: ScanStatus
    reason: str
    jobs_seen: int
    jobs_recorded: int


class JobScanner:
    """Percorre as buscas do config.json e registra cada vaga nova com análise e CV, sem se candidatar.

    Empresas bloqueadas (e títulos proibidos, quando o card mostra o título) são descartadas já na
    lista de resultados, sem abrir a vaga. O que só aparece depois de abrir (título proibido, área recusada como suporte,
    vaga encerrada, empresa bloqueada não detectada no card, aderência abaixo do mínimo) é registrado
    como ignorado, sem CV. Também é ignorada a vaga repetida, com mesma empresa e título de outra já
    registrada: anunciantes de vagas fantasma republicam o mesmo título em várias cidades.
    Vagas com candidatura no site da empresa ganham CV e ficam pendentes de aplicação manual. Com
    on_easy_apply_resume, cada vaga de Candidatura Simplificada é entregue a ele logo depois de ganhar o CV
    (a busca que já se candidata); um StopRun lançado por ele encerra a varredura.

    Cada busca pede só as vagas publicadas desde a última vez que foi percorrida inteira (SearchWindow) e
    segue de página em página até os resultados acabarem, até max_pages_per_search. Só a busca que chega ao
    fim conta como percorrida: a interrompida pelo limite repete a mesma janela na próxima execução.

    Página que não carrega (LinkedIn ou conexão lentos) é pulada sem registro: a vaga é reaberta na próxima
    execução, e a busca em que isso aconteceu não conta como percorrida, para repetir a mesma janela.

    Para na hora ao primeiro sinal de captcha, logout ou bloqueio, ao atingir o limite diário,
    quando várias páginas seguidas não forem reconhecidas (provável mudança de layout) ou não carregarem
    (site ou conexão fora do ar).
    Um erro inesperado também encerra a varredura, mas mantendo a contagem do que já foi feito.
    """

    _LANGUAGE_NAMES = {Locale.PT: "português", Locale.EN: "inglês"}

    def __init__(
        self,
        browser: JobBrowser,
        settings: AutomationSettings,
        generator: ResumeGenerator,
        tracker: ApplicationTracker,
        applications: ApplicationRepository,
        pacer: Pacer,
        today: Callable[[], date] = date.today,
        max_jobs: int | None = None,
        on_easy_apply_resume: Callable[[JobApplication], None] | None = None,
        progress: SearchProgressRepository | None = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._browser = browser
        self._settings = settings
        self._generator = generator
        self._tracker = tracker
        self._applications = applications
        self._pacer = pacer
        self._today = today
        self._max_jobs = max_jobs
        self._on_easy_apply_resume = on_easy_apply_resume
        self._now = now
        self._window = SearchWindow(
            settings.filters.posted_within_hours, settings.scan.window_margin_hours, progress, now
        )
        self._url_builder = LinkedInSearchUrlBuilder(settings.filters)
        self._search_parser = SearchResultsParser()
        self._job_parser = JobPageParser()
        self._guard = SessionGuard()
        self._title_filter = WordFilter(settings.filters.forbidden_title_words)
        self._company_filter = WordFilter(settings.filters.blocked_companies)
        self._location_policy = LocationPolicy(settings.filters.on_site_cities)
        self._jobs_seen = 0
        self._jobs_recorded = 0
        self._resumes_left_today = 0
        self._consecutive_extraction_errors = 0
        self._consecutive_load_errors = 0
        self._load_errors = 0
        self._search_page_saved = False

    def run(self) -> ScanResult:
        self._resumes_left_today = self._settings.daily_application_limit - self._applications.count_processed_on(
            self._today()
        )
        try:
            self._ensure_can_continue()
            for search in self._settings.searches:
                self._scan_search(search)
        except StopRun as stop:
            return self._result(stop.status, stop.reason)
        except SessionBlockedError as blocked:
            snapshot = self._browser.save_snapshot("bloqueio")
            return self._result(ScanStatus.STOPPED, f"{blocked.reason} Página salva em {snapshot}.")
        except PdfExportError:
            raise
        except Exception as error:
            logger.exception("Erro inesperado durante a varredura.")
            return self._result(ScanStatus.STOPPED, f"Erro inesperado: {error!r}")
        return self._result(ScanStatus.COMPLETED, "Todas as buscas foram percorridas.")

    def _scan_search(self, search: SearchQuery) -> None:
        started_at = self._now()
        hours = self._window.hours_for(search)
        window = f"publicadas nas últimas {hours} h" if hours else "sem limite de data"
        logger.info("Busca: %s (%s), %s", search.keywords, search.location, window)
        load_errors_before = self._load_errors
        self._scan_pages(search, hours)
        if self._load_errors == load_errors_before:
            self._window.mark_completed(search, started_at)
        else:
            logger.info("Houve páginas que não carregaram: a próxima execução repete esta busca na mesma janela.")

    def _scan_pages(self, search: SearchQuery, hours: int | None) -> None:
        previous_ids: list[str] | None = None
        for page in range(self._settings.scan.max_pages_per_search):
            self._pacer.between_actions()
            try:
                snapshot = self._browser.open_search(self._url_builder.build(search, page, hours))
            except PageLoadError as error:
                self._handle_load_error(error)
                return
            self._consecutive_load_errors = 0
            self._guard.check(snapshot)
            self._save_first_search_page()
            cards = self._search_parser.cards(snapshot.html)
            ids = [card.linkedin_id for card in cards]
            if not cards or ids == previous_ids:
                break
            previous_ids = ids
            for card in cards:
                self._consider(card)

    def _consider(self, card: JobCard) -> None:
        if self._applications.exists(JobPosting.url_for(card.linkedin_id)):
            return
        if reason := self._card_skip_reason(card):
            logger.info("Pulada na lista, sem abrir: vaga %s (%s)", card.linkedin_id, reason)
            return
        self._scan_job(card.linkedin_id)

    def _card_skip_reason(self, card: JobCard) -> str | None:
        """Descarta pela lista de resultados o que dá para saber sem abrir a vaga.

        A republicação (mesma empresa e mesmo título de uma vaga já registrada, com outro link) também é
        reconhecida pelo card, que traz o título e o nome da empresa.
        """
        if company := self._company_filter.first_match_in(card.text):
            return f"empresa bloqueada: {company}"
        if card.title and (word := self._title_filter.first_match_in(card.title)):
            return f"título contém '{word}'"
        if card.title and (company := self._applications.company_with_title_in(card.title, card.text)):
            return f"republicação: {company} já tem vaga registrada com este título"
        return None

    def _save_first_search_page(self) -> None:
        """Guarda a primeira página de busca de cada execução, para diagnóstico de mudanças de layout."""
        if not self._search_page_saved:
            self._browser.save_snapshot("busca")
            self._search_page_saved = True

    def _scan_job(self, job_id: str) -> None:
        self._ensure_can_continue()
        self._pacer.between_actions()
        logger.info("Abrindo vaga %s.", job_id)
        try:
            snapshot = self._browser.open_job(job_id)
        except PageLoadError as error:
            self._handle_load_error(error)
            return
        self._consecutive_load_errors = 0
        self._guard.check(snapshot)
        try:
            posting = self._job_parser.parse(snapshot.html, job_id, self._today())
        except JobExtractionError as error:
            self._handle_extraction_error(error)
            return

        self._consecutive_extraction_errors = 0
        self._jobs_seen += 1
        self._save_page_if_external_link_is_missing(posting)
        self._save_page_if_workplace_is_missing(posting)
        self._record(posting)
        self._pacer.after_job(self._jobs_seen)

    def _save_page_if_external_link_is_missing(self, posting: JobPosting) -> None:
        """A vaga segue pendente com o link do LinkedIn; a página salva mostra se o botão mudou de layout."""
        if posting.apply_type is ApplyType.EXTERNAL and not posting.external_apply_url:
            snapshot = self._browser.save_snapshot(f"vaga-{posting.linkedin_id}")
            logger.warning("Vaga %s: link externo não encontrado. Página salva em %s.", posting.linkedin_id, snapshot)

    def _save_page_if_workplace_is_missing(self, posting: JobPosting) -> None:
        """Sem modalidade, uma vaga fora das cidades aceitas é ignorada; a página mostra se o layout mudou."""
        description = posting.description
        if posting.workplace is None and self._location_policy.skip_reason(None, description.title, description.location):
            snapshot = self._browser.save_snapshot(f"vaga-{posting.linkedin_id}-modalidade")
            logger.warning("Vaga %s: modalidade não encontrada. Página salva em %s.", posting.linkedin_id, snapshot)

    def _record(self, posting: JobPosting) -> None:
        evaluation = self._generator.evaluate(posting.description)
        if reason := self._skip_reason(posting, evaluation):
            self._tracker.record_skipped(evaluation, posting, reason)
            self._jobs_recorded += 1
            logger.info("Ignorada: %s - %s (%s)", posting.description.company, posting.description.title, reason)
            return

        application = self._tracker.record(self._generator.generate_for(evaluation), posting)
        self._resumes_left_today -= 1
        self._jobs_recorded += 1
        logger.info(
            "CV gerado: %s - %s (aderência %d%%)",
            posting.description.company,
            posting.description.title,
            evaluation.fit.percentage,
        )
        if posting.apply_type is ApplyType.EASY_APPLY and self._on_easy_apply_resume:
            self._on_easy_apply_resume(application)

    def _skip_reason(self, posting: JobPosting, evaluation: JobEvaluation) -> str | None:
        description = posting.description
        if company := self._company_filter.first_match_in(description.company):
            return f"Empresa bloqueada ({company})"
        if word := self._title_filter.first_match_in(description.title):
            return f"Título contém '{word}'"
        if area := evaluation.analysis.unwanted_area:
            return f"Vaga de {area}"
        if evaluation.analysis.locale not in self._settings.filters.job_languages:
            return f"Vaga em {self._LANGUAGE_NAMES[evaluation.analysis.locale]}, idioma não aceito"
        if location := self._location_policy.skip_reason(posting.workplace, description.title, description.location):
            return location
        if posting.apply_type is ApplyType.CLOSED:
            return "Vaga não aceita mais candidaturas"
        if self._applications.has_company_and_title(description.company, description.title):
            return "Vaga repetida: mesma empresa e título de outra já registrada"
        return self._low_fit_reason(evaluation)

    def _low_fit_reason(self, evaluation: JobEvaluation) -> str | None:
        """Com poucas tecnologias citadas (comum em estágio), a aderência vira 0% ou 100% por acaso: não filtra."""
        filters = self._settings.filters
        fit = evaluation.fit
        if fit.term_count < filters.minimum_terms_for_fit or fit.percentage >= filters.minimum_fit_percentage:
            return None
        return f"Aderência de {fit.percentage}% abaixo do mínimo de {filters.minimum_fit_percentage}%"

    def _ensure_can_continue(self) -> None:
        if self._resumes_left_today <= 0:
            raise StopRun("Limite diário de vagas atingido.", ScanStatus.COMPLETED)
        if self._max_jobs is not None and self._jobs_seen >= self._max_jobs:
            raise StopRun(f"Limite desta execução atingido ({self._max_jobs} vagas).", ScanStatus.COMPLETED)

    def _handle_extraction_error(self, error: JobExtractionError) -> None:
        snapshot = self._browser.save_snapshot(f"vaga-{error.linkedin_id}")
        self._consecutive_extraction_errors += 1
        logger.warning("%s Página salva em %s.", error, snapshot)
        if self._consecutive_extraction_errors >= self._settings.scan.max_consecutive_extraction_errors:
            raise StopRun(
                f"{self._consecutive_extraction_errors} páginas de vaga seguidas não foram reconhecidas; "
                f"o layout do LinkedIn pode ter mudado. Última página salva em {snapshot}.",
            )

    def _handle_load_error(self, error: PageLoadError) -> None:
        self._load_errors += 1
        self._consecutive_load_errors += 1
        logger.warning("%s Fica para a próxima execução.", error)
        if self._consecutive_load_errors >= self._settings.scan.max_consecutive_extraction_errors:
            raise StopRun(
                f"{self._consecutive_load_errors} páginas seguidas não carregaram; o LinkedIn ou a conexão "
                f"podem estar fora do ar. Última: {error.url}",
            )

    def _result(self, status: ScanStatus, reason: str) -> ScanResult:
        return ScanResult(status=status, reason=reason, jobs_seen=self._jobs_seen, jobs_recorded=self._jobs_recorded)

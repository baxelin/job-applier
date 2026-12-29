import logging
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Self

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from job_applier.linkedin.easy_apply_form import ApplicationForm, EasyApplyForm, EasyApplyFormError, EasyApplyUnavailableError
from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.linkedin.run_stop import StopRun
from job_applier.models.job_posting import JobPosting

logger = logging.getLogger(__name__)


class PageLoadError(Exception):
    """A página não carregou nem depois de tentar de novo: LinkedIn ou conexão lentos ou fora do ar naquele momento.

    Não diz nada sobre a vaga: quem abriu a página deixa a vaga para a próxima execução.
    """

    def __init__(self, url: str, attempts: int, cause: str = "") -> None:
        detail = f" ({cause})" if cause else ""
        super().__init__(f"A página não carregou em {attempts} tentativa(s){detail}: {url}")
        self.url = url


class BrowserClosedError(StopRun):
    """O navegador fechou ou caiu. Nenhuma outra página abriria: a execução para e as vagas seguem como estavam."""

    def __init__(self) -> None:
        super().__init__("O navegador foi fechado ou parou de funcionar. Rode de novo para continuar de onde parou.")


class JobPageBrowser(ABC):
    """O que todo trabalho no navegador precisa: abrir vagas e guardar páginas para diagnóstico."""

    @abstractmethod
    def open_job(self, linkedin_id: str) -> PageSnapshot:
        """Abre a página de uma vaga; lança PageLoadError se ela não carregar e BrowserClosedError se o
        navegador não estiver mais aberto."""

    @abstractmethod
    def save_snapshot(self, name: str) -> Path:
        """Salva HTML e screenshot da página atual para diagnóstico; devolve o caminho do HTML."""


class JobBrowser(JobPageBrowser):
    """O que a varredura precisa de um navegador."""

    @abstractmethod
    def open_search(self, url: str) -> PageSnapshot:
        """Abre uma página de busca e rola a lista para carregar todas as vagas; lança PageLoadError se ela
        não carregar e BrowserClosedError se o navegador não estiver mais aberto."""


class ApplicationBrowser(JobPageBrowser):
    """O que o preenchimento de candidaturas precisa de um navegador."""

    @abstractmethod
    def open_application_form(self) -> ApplicationForm:
        """Abre o formulário da vaga aberta; lança EasyApplyUnavailableError se ela não oferecer um e
        EasyApplyFormError se ele existir, mas não abrir."""

    @abstractmethod
    def ensure_open(self) -> None:
        """Lança BrowserClosedError se o navegador fechou: uma falha com ele fechado não é culpa da vaga."""


class LinkedInBrowser(JobBrowser, ApplicationBrowser):
    """Firefox controlado pelo Playwright com perfil persistente (a sessão do LinkedIn fica salva).

    No Docker roda com interface numa tela virtual (Xvfb), visível pelo noVNC em http://localhost:6080; no Windows,
    numa janela normal.
    """

    _LOGIN_URL = "https://www.linkedin.com/login"
    _FEED_URL = "https://www.linkedin.com/feed/"
    _LOGGED_IN_URL_PARTS = ("/feed", "/jobs", "/in/", "/mynetwork")
    _SESSION_COOKIE = "li_at"
    _SESSION_COOKIE_URL = "https://www.linkedin.com"
    _CONTENT_TIMEOUT_MS = 15_000
    _NAVIGATION_ATTEMPTS = 2
    _RETRY_WAIT_MS = 3_000
    _JOB_DESCRIPTION = (
        "xpath=//*[@data-testid='expandable-text-box']"
        "[preceding::h2[1][normalize-space()='Sobre a vaga' or normalize-space()='About the job']]"
        " | //*[@id='job-details'] | //*[contains(@class, 'show-more-less-html__markup')]"
    )
    _JOB_COLUMN = "[data-testid='lazy-column']"
    _JOB_SCROLL_STEPS = 10
    _JOB_SCROLL_STEP_WAIT_MS = 1_500
    _TEXT_CHECK_INTERVAL_MS = 500
    _TEXT_STABLE_CHECKS = 4
    _TEXT_MAX_CHECKS = 20
    _EASY_APPLY_BUTTON = (
        "button[aria-label*='candidatura simplificada' i], a[aria-label*='candidatura simplificada' i],"
        "button[aria-label*='easy apply' i], a[aria-label*='easy apply' i]"
    )
    _EASY_APPLY_BUTTON_WAIT_MS = 5_000
    _SEARCH_CARD = "[componentkey^='job-card-component-ref-'], [data-job-id], [data-occludable-job-id]"
    _SCROLL_PAUSE_MS = (400, 900)
    _SCROLL_DOWN_SCRIPT = """
        anchorSelector => {
            let element = document.querySelector(anchorSelector);
            while (element && element !== document.body) {
                const style = getComputedStyle(element);
                if (/(auto|scroll)/.test(style.overflowY) && element.scrollHeight > element.clientHeight) break;
                element = element.parentElement;
            }
            const target = element && element !== document.body ? element : document.scrollingElement;
            target.scrollBy(0, 700);
        }
    """

    def __init__(
        self,
        profile_dir: Path,
        snapshots_dir: Path,
        headless: bool = False,
        scroll_steps: int = 10,
        job_url_for: Callable[[str], str] = JobPosting.url_for,
        navigation_timeout_ms: int = 30_000,
    ) -> None:
        self._profile_dir = profile_dir
        self._snapshots_dir = snapshots_dir
        self._headless = headless
        self._scroll_steps = scroll_steps
        self._job_url_for = job_url_for
        self._navigation_timeout_ms = navigation_timeout_ms
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def __enter__(self) -> Self:
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self._context = self._playwright.firefox.launch_persistent_context(
            str(self._profile_dir),
            headless=self._headless,
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            viewport={"width": 1366, "height": 860},
        )
        self._context.set_default_navigation_timeout(self._navigation_timeout_ms)
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        if self._context:
            self._close_quietly(self._context.close)
        if self._playwright:
            self._close_quietly(self._playwright.stop)

    @staticmethod
    def _close_quietly(close: Callable[[], None]) -> None:
        """Com o navegador já morto, fechar pode falhar: isso não pode esconder o resultado da execução."""
        try:
            close()
        except Exception as error:
            logger.warning("O navegador não fechou direito: %r", error)

    def open(self, url: str, wait_for: str = "body") -> PageSnapshot:
        self._go_to(url)
        self._wait_for(wait_for)
        return self._snapshot()

    def open_search(self, url: str) -> PageSnapshot:
        with self._reading(url):
            self.open(url, wait_for=f"{self._SEARCH_CARD}, a[href*='/jobs/view/']")
            page = self._current_page()
            for _ in range(self._scroll_steps):
                page.evaluate(self._SCROLL_DOWN_SCRIPT, self._SEARCH_CARD)
                page.wait_for_timeout(random.randint(*self._SCROLL_PAUSE_MS))
            return self._snapshot()

    def open_job(self, linkedin_id: str) -> PageSnapshot:
        url = self._job_url_for(linkedin_id)
        with self._reading(url):
            self._go_to(url)
            if self._scroll_until_description_appears():
                self._wait_for_description_to_finish()
            else:
                logger.info("A descrição da vaga não apareceu a tempo: %s", self._current_page().url)
            return self._snapshot()

    @contextmanager
    def _reading(self, url: str) -> Iterator[None]:
        """A página que abre e falha durante a leitura (conexão que cai no meio) também não carregou."""
        try:
            yield
        except PlaywrightError as error:
            self.ensure_open()
            raise PageLoadError(url, attempts=1, cause=self._first_line(error)) from error

    def ensure_open(self) -> None:
        """Só uma chamada à página revela o Firefox que morreu: page.is_closed() continua falso até lá."""
        page = self._current_page()
        try:
            page.wait_for_timeout(1)
        except Exception as error:
            raise BrowserClosedError from error

    def open_application_form(self) -> ApplicationForm:
        page = self._current_page()
        try:
            if not self._appears(self._EASY_APPLY_BUTTON, self._EASY_APPLY_BUTTON_WAIT_MS):
                raise EasyApplyUnavailableError("A vaga não mostra o botão de Candidatura Simplificada.")
            page.locator(self._EASY_APPLY_BUTTON).first.click()
            form = EasyApplyForm(page)
            form.wait_until_ready()
        except PlaywrightError as error:
            raise EasyApplyFormError(f"Não consegui abrir o formulário: {self._first_line(error)}") from error
        return form

    def _go_to(self, url: str) -> None:
        """De vez em quando o LinkedIn demora mais que o limite para responder, ou a conexão oscila; na maioria
        das vezes, a segunda tentativa carrega. A queda de conexão falha na hora, por isso a espera entre as duas.
        Se nem ela carregar, PageLoadError deixa quem chamou seguir em frente."""
        page = self._current_page()
        cause = ""
        for attempt in range(1, self._NAVIGATION_ATTEMPTS + 1):
            try:
                if attempt > 1:
                    page.wait_for_timeout(self._RETRY_WAIT_MS)
                page.goto(url, wait_until="domcontentloaded")
                return
            except PlaywrightError as error:
                self.ensure_open()
                cause = self._first_line(error)
                logger.warning(
                    "A página não carregou (tentativa %d de %d): %s (%s)", attempt, self._NAVIGATION_ATTEMPTS, url, cause
                )
        raise PageLoadError(url, self._NAVIGATION_ATTEMPTS, cause)

    @staticmethod
    def _first_line(error: PlaywrightError) -> str:
        """Sem o "Call log" que o Playwright acrescenta nas linhas seguintes."""
        return error.message.partition("\n")[0]

    def _scroll_until_description_appears(self) -> bool:
        """Na mesma versão do site, a descrição ora já vem pronta, ora nasce como esqueleto vazio que só
        é preenchido ao ficar visível. Por isso desce a coluna da vaga aos poucos até o texto aparecer,
        sem depender de um elemento da seção, que o LinkedIn pode recriar ou nem renderizar."""
        page = self._current_page()
        for _ in range(self._JOB_SCROLL_STEPS):
            if self._appears(self._JOB_DESCRIPTION, self._JOB_SCROLL_STEP_WAIT_MS):
                return True
            page.evaluate(self._SCROLL_DOWN_SCRIPT, self._JOB_COLUMN)
        return False

    def _wait_for_description_to_finish(self) -> None:
        """O texto chega em partes: o início vem antes das listas, cerca de meio segundo depois o resto.
        Ler assim que ele aparece gera CV com a descrição cortada, então espera o tamanho parar de mudar."""
        lengths: list[int] = []
        for _ in range(self._TEXT_MAX_CHECKS):
            lengths.append(self._description_length())
            recent = lengths[-self._TEXT_STABLE_CHECKS :]
            if len(recent) == self._TEXT_STABLE_CHECKS and len(set(recent)) == 1:
                return
            self._current_page().wait_for_timeout(self._TEXT_CHECK_INTERVAL_MS)

    def _description_length(self) -> int:
        description = self._current_page().locator(self._JOB_DESCRIPTION).first
        try:
            return len(description.text_content(timeout=self._CONTENT_TIMEOUT_MS) or "")
        except PlaywrightTimeoutError:
            return 0

    def save_snapshot(self, name: str) -> Path:
        self._snapshots_dir.mkdir(parents=True, exist_ok=True)
        base = self._snapshots_dir / f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{name}"
        page = self._current_page()
        html_path = base.with_suffix(".html")
        html_path.write_text(self._content_for_diagnosis(page), encoding="utf-8")
        try:
            page.screenshot(path=base.with_suffix(".png"), full_page=True)
        except PlaywrightError as error:
            logger.warning("Não consegui salvar o print de %s: %s", name, self._first_line(error))
        return html_path

    def _content_for_diagnosis(self, page: Page) -> str:
        """O diagnóstico é melhor esforço: uma página ilegível não pode virar outro erro por cima do primeiro."""
        try:
            return page.content()
        except PlaywrightError as error:
            return f"Não consegui ler a página: {self._first_line(error)}"

    def is_logged_in(self) -> bool:
        self.open(self._FEED_URL)
        return self._is_logged_in_url(self._current_page().url)

    def wait_for_login(self, timeout_seconds: float, poll_seconds: float = 2) -> bool:
        """Abre a tela de login e espera a pessoa entrar manualmente (na janela do Firefox ou pelo noVNC no Docker).

        Depois do login o LinkedIn pode parar em telas intermediárias (verificação, "salvar senha", boas-vindas)
        com endereços que não são do site logado; o cookie de sessão aparece assim que a pessoa entra.
        """
        self.open(self._LOGIN_URL)
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self._has_session_cookie() or self._is_logged_in_url(self._current_page().url):
                return True
            time.sleep(poll_seconds)
        return False

    def _has_session_cookie(self) -> bool:
        if self._context is None:
            raise RuntimeError("Use o navegador dentro de um bloco 'with'.")
        cookies = self._context.cookies(self._SESSION_COOKIE_URL)
        return any(cookie["name"] == self._SESSION_COOKIE for cookie in cookies)

    def _wait_for(self, selector: str) -> None:
        if not self._appears(selector, self._CONTENT_TIMEOUT_MS):
            logger.info("A página não mostrou '%s' a tempo: %s", selector, self._current_page().url)

    def _appears(self, selector: str, timeout_ms: int) -> bool:
        try:
            self._current_page().wait_for_selector(selector, timeout=timeout_ms)
        except PlaywrightTimeoutError:
            return False
        return True

    def _is_logged_in_url(self, url: str) -> bool:
        return any(part in url for part in self._LOGGED_IN_URL_PARTS)

    def _snapshot(self) -> PageSnapshot:
        page = self._current_page()
        return PageSnapshot(url=page.url, html=page.content(), text=page.inner_text("body"))

    def _current_page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Use o navegador dentro de um bloco 'with'.")
        return self._page

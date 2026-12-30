import logging
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from playwright.sync_api import BrowserContext, Playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from job_applier.linkedin.browser_window import BrowserClosedError, BrowserWindow, PageLoadError
from job_applier.linkedin.easy_apply_form import ApplicationForm, EasyApplyForm, EasyApplyFormError, EasyApplyUnavailableError
from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.models.job_posting import JobPosting

logger = logging.getLogger(__name__)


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


class LinkedInBrowser(BrowserWindow, JobBrowser, ApplicationBrowser):
    """Firefox controlado pelo Playwright com perfil persistente (a sessão do LinkedIn fica salva).

    No Docker roda com interface numa tela virtual (Xvfb), visível pelo noVNC em http://localhost:6080; no Windows,
    numa janela normal.
    """

    _LOGIN_URL = "https://www.linkedin.com/login"
    _FEED_URL = "https://www.linkedin.com/feed/"
    _LOGGED_IN_URL_PARTS = ("/feed", "/jobs", "/in/", "/mynetwork")
    _SESSION_COOKIE = "li_at"
    _SESSION_COOKIE_URL = "https://www.linkedin.com"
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
        super().__init__(snapshots_dir, navigation_timeout_ms)
        self._profile_dir = profile_dir
        self._headless = headless
        self._scroll_steps = scroll_steps
        self._job_url_for = job_url_for

    def _open_context(self, playwright: Playwright) -> BrowserContext:
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        return playwright.firefox.launch_persistent_context(
            str(self._profile_dir),
            headless=self._headless,
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            viewport={"width": 1366, "height": 860},
        )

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

    def _is_logged_in_url(self, url: str) -> bool:
        return any(part in url for part in self._LOGGED_IN_URL_PARTS)

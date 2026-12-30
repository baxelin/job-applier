import logging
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

from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.linkedin.run_stop import StopRun

logger = logging.getLogger(__name__)


class PageLoadError(Exception):
    """A página não carregou nem depois de tentar de novo: site ou conexão lentos ou fora do ar naquele momento.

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


class BrowserWindow(ABC):
    """Janela do Firefox controlada pelo Playwright: abrir páginas, tentar de novo e guardar o que apareceu.

    Cada site tem a sua subclasse, que decide como o Firefox abre (com ou sem perfil salvo) e o que ler da página.
    """

    _CONTENT_TIMEOUT_MS = 15_000
    _NAVIGATION_ATTEMPTS = 2
    _RETRY_WAIT_MS = 3_000

    def __init__(self, snapshots_dir: Path, navigation_timeout_ms: int = 30_000) -> None:
        self._snapshots_dir = snapshots_dir
        self._navigation_timeout_ms = navigation_timeout_ms
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    @abstractmethod
    def _open_context(self, playwright: Playwright) -> BrowserContext:
        """Abre o Firefox do jeito que o site precisa."""

    def __enter__(self) -> Self:
        self._playwright = sync_playwright().start()
        self._context = self._open_context(self._playwright)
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

    def _go_to(self, url: str) -> None:
        """De vez em quando o site demora mais que o limite para responder, ou a conexão oscila; na maioria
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

    def _wait_for(self, selector: str) -> None:
        if not self._appears(selector, self._CONTENT_TIMEOUT_MS):
            logger.info("A página não mostrou '%s' a tempo: %s", selector, self._current_page().url)

    def _appears(self, selector: str, timeout_ms: int) -> bool:
        try:
            self._current_page().wait_for_selector(selector, timeout=timeout_ms)
        except PlaywrightTimeoutError:
            return False
        return True

    def _snapshot(self) -> PageSnapshot:
        page = self._current_page()
        return PageSnapshot(url=page.url, html=page.content(), text=page.inner_text("body"))

    def _current_page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Use o navegador dentro de um bloco 'with'.")
        return self._page

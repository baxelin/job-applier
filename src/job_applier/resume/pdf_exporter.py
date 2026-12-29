import base64
import contextlib
import io
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from job_applier.resume.html_resume_renderer import HtmlResumeRenderer


class PdfExportError(Exception):
    """Falha ao gerar o PDF; a mensagem é pensada para o usuário final."""


class PdfExporter(ABC):
    """Converte o HTML do CV em PDF."""

    @abstractmethod
    def export(self, html: str) -> bytes: ...

    @staticmethod
    def best_available(assets_dir: Path = HtmlResumeRenderer.TEMPLATES_DIR) -> "PdfExporter":
        """WeasyPrint onde ele roda (Docker e CI); no Windows, um navegador Chromium da máquina."""
        if WeasyPrintPdfExporter.is_available():
            return WeasyPrintPdfExporter(assets_dir)
        return ChromiumPdfExporter(assets_dir)


class WeasyPrintPdfExporter(PdfExporter):
    """Gera o PDF com o WeasyPrint.

    O WeasyPrint depende de bibliotecas do sistema (Pango) que existem no Docker e no CI,
    mas normalmente não no Windows. Por isso a importação é feita só na hora de exportar.
    """

    def __init__(self, assets_dir: Path = HtmlResumeRenderer.TEMPLATES_DIR) -> None:
        self._assets_dir = assets_dir

    @staticmethod
    def is_available() -> bool:
        """Sem o Pango, a importação falha e o WeasyPrint ainda imprime um aviso em inglês: a saída é descartada,
        porque no Windows a falta dele é esperada (o PDF sai pelo Chromium)."""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                import weasyprint  # noqa: F401
            except (ImportError, OSError):
                return False
        return True

    def export(self, html: str) -> bytes:
        try:
            from weasyprint import HTML
        except (ImportError, OSError) as error:
            raise PdfExportError(
                "O WeasyPrint não está disponível neste ambiente (faltam as bibliotecas do Pango)."
            ) from error
        return HTML(string=html, base_url=str(self._assets_dir)).write_pdf()


class EmbeddedAssets:
    """Coloca dentro do HTML, como data URI, as fontes que o template referencia por caminho relativo.

    Uma página aberta a partir de texto (sem endereço) não pode ler arquivos do disco, então o navegador
    trocaria a Lato por outra fonte sem avisar.
    """

    _FONT_URL = re.compile(r'url\("(fonts/[^"]+\.ttf)"\)')

    def __init__(self, assets_dir: Path) -> None:
        self._assets_dir = assets_dir

    def embed(self, html: str) -> str:
        return self._FONT_URL.sub(self._data_uri, html)

    def _data_uri(self, match: re.Match[str]) -> str:
        content = base64.b64encode((self._assets_dir / match.group(1)).read_bytes()).decode("ascii")
        return f'url("data:font/ttf;base64,{content}")'


class ChromiumPdfExporter(PdfExporter):
    """Gera o PDF imprimindo o HTML num navegador Chromium pelo Playwright (usado no Windows, sem o Pango).

    Tenta, nesta ordem, o Edge e o Chrome instalados e o Chromium baixado pelo Playwright. Roda numa thread
    própria: durante a busca o Firefox já está aberto pelo Playwright nesta thread, e ele não aceita
    outra instância na mesma thread.
    """

    DEFAULT_CHANNELS: tuple[str | None, ...] = ("msedge", "chrome", None)

    def __init__(
        self,
        assets_dir: Path = HtmlResumeRenderer.TEMPLATES_DIR,
        channels: Sequence[str | None] = DEFAULT_CHANNELS,
    ) -> None:
        self._assets = EmbeddedAssets(assets_dir)
        self._channels = tuple(channels)

    def export(self, html: str) -> bytes:
        with ThreadPoolExecutor(max_workers=1) as executor:
            try:
                return executor.submit(self._print, self._assets.embed(html)).result()
            except PlaywrightError as error:
                raise PdfExportError(f"O navegador não conseguiu gerar o PDF do CV: {error.message}") from error

    def _print(self, html: str) -> bytes:
        with sync_playwright() as playwright:
            for channel in self._channels:
                try:
                    browser = playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
                except PlaywrightError:
                    continue
                try:
                    page = browser.new_page()
                    page.set_content(html, wait_until="load")
                    page.evaluate("document.fonts.ready")
                    return page.pdf(prefer_css_page_size=True, print_background=True)
                finally:
                    browser.close()
        raise PdfExportError(
            "Nenhum navegador para gerar o PDF do CV. Instale o Microsoft Edge ou o Google Chrome "
            "(ou rode: playwright install chromium)."
        )

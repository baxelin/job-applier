import base64
from functools import cache

import pytest
from playwright.sync_api import sync_playwright

from job_applier.resume.pdf_exporter import (
    ChromiumPdfExporter,
    EmbeddedAssets,
    PdfExporter,
    PdfExportError,
    WeasyPrintPdfExporter,
)

SIMPLE_HTML = "<html><body><h1>Teste</h1></body></html>"


@cache
def chromium_available() -> bool:
    try:
        ChromiumPdfExporter().export(SIMPLE_HTML)
    except PdfExportError:
        return False
    return True


@pytest.mark.skipif(
    not WeasyPrintPdfExporter.is_available(),
    reason="WeasyPrint sem as bibliotecas do Pango neste ambiente (roda no Docker e no CI)",
)
class TestWeasyPrintPdfExporter:
    def test_exports_html_to_pdf(self):
        assert WeasyPrintPdfExporter().export(SIMPLE_HTML).startswith(b"%PDF")


class TestBestAvailable:
    def test_prefers_weasyprint_where_it_runs(self, monkeypatch):
        monkeypatch.setattr(WeasyPrintPdfExporter, "is_available", staticmethod(lambda: True))

        assert isinstance(PdfExporter.best_available(), WeasyPrintPdfExporter)

    def test_uses_a_chromium_browser_without_weasyprint(self, monkeypatch):
        monkeypatch.setattr(WeasyPrintPdfExporter, "is_available", staticmethod(lambda: False))

        assert isinstance(PdfExporter.best_available(), ChromiumPdfExporter)


class TestWeasyPrintAvailability:
    def test_checks_without_printing_the_library_warning(self, capsys):
        WeasyPrintPdfExporter.is_available()

        assert capsys.readouterr() == ("", "")


class TestEmbeddedAssets:
    def test_embeds_fonts_as_data_uri(self, tmp_path):
        (tmp_path / "fonts").mkdir()
        (tmp_path / "fonts" / "Lato.ttf").write_bytes(b"fonte")
        html = '<style>@font-face { src: url("fonts/Lato.ttf"); }</style>'

        embedded = EmbeddedAssets(tmp_path).embed(html)

        assert embedded == f'<style>@font-face {{ src: url("data:font/ttf;base64,{base64.b64encode(b"fonte").decode()}"); }}</style>'

    def test_keeps_html_without_fonts(self, tmp_path):
        assert EmbeddedAssets(tmp_path).embed(SIMPLE_HTML) == SIMPLE_HTML


class TestChromiumPdfExporter:
    def test_reports_when_no_browser_is_found(self):
        with pytest.raises(PdfExportError, match="Edge ou o Google Chrome"):
            ChromiumPdfExporter(channels=("canal-que-nao-existe",)).export(SIMPLE_HTML)

    @pytest.mark.skipif(not chromium_available(), reason="Sem Edge, Chrome ou Chromium do Playwright nesta máquina")
    def test_exports_resume_with_the_embedded_font(self):
        html = '<html><head><style>@font-face { font-family: "Lato"; src: url("fonts/Lato-Bold.ttf"); }</style></head><body style="font-family: Lato">Teste</body></html>'

        pdf = ChromiumPdfExporter(channels=("canal-que-nao-existe", *ChromiumPdfExporter.DEFAULT_CHANNELS)).export(html)

        assert pdf.startswith(b"%PDF")
        assert b"Lato" in pdf

    @pytest.mark.skipif(not chromium_available(), reason="Sem Edge, Chrome ou Chromium do Playwright nesta máquina")
    def test_exports_while_the_search_browser_is_open(self):
        with sync_playwright():
            pdf = ChromiumPdfExporter().export(SIMPLE_HTML)

        assert pdf.startswith(b"%PDF")

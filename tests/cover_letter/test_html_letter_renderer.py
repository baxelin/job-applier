import io

import pytest
from pypdf import PdfReader

from job_applier.cover_letter.html_letter_renderer import HtmlLetterRenderer
from job_applier.models.base import Locale
from job_applier.resume.pdf_exporter import PdfExporter, PdfExportError


class TestHtmlLetterRenderer:
    def test_shows_the_contact_and_the_text(self, example_base_data):
        html = HtmlLetterRenderer().render("Olá,\n\nLinha 1\nLinha 2", example_base_data.resume.contact, Locale.PT)

        assert "MARIA EXEMPLO" in html and "maria.exemplo@example.com" in html
        assert "<p>Olá,</p>" in html and "<p>Linha 1<br>Linha 2</p>" in html

    def test_lines_with_a_marker_become_a_list(self, example_base_data):
        html = HtmlLetterRenderer().render("Destaques:\n• Um\n- Dois\nFim", example_base_data.resume.contact, Locale.PT)

        assert html.index("<p>Destaques:</p>") < html.index("<li>Um</li>") < html.index("<li>Dois</li>")
        assert "<p>Fim</p>" in html

    def test_typed_html_is_only_text(self, example_base_data):
        html = HtmlLetterRenderer().render(
            '<script>alert(1)</script>\n• <img src="x">', example_base_data.resume.contact, Locale.PT
        )

        assert "<script" not in html and "<img" not in html and "&lt;script&gt;" in html

    def test_the_real_pdf_has_the_text(self, example_base_data):
        html = HtmlLetterRenderer().render("Ação <b>e</b> reação\n• Um item", example_base_data.resume.contact, Locale.PT)
        try:
            pdf = PdfExporter.best_available().export(html)
        except PdfExportError as error:
            pytest.skip(str(error))

        text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
        assert "MARIA EXEMPLO" in text and "Ação <b>e</b> reação" in text and "Um item" in text

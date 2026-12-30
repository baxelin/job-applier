from urllib.parse import parse_qs, urlsplit

import pytest

from job_applier.resume.pdf_exporter import PdfExportError
from job_applier.web.http import Request
from tests.cover_letter.conftest import PORTUGUESE_JOB, letter_request, only_portuguese
from tests.storage.conftest import application

FORM = {"company": "Nuvem Fictícia", "title": "Dev Python", "text": PORTUGUESE_JOB}


def html(response) -> str:
    return response.body.decode("utf-8")


def location(response) -> str:
    assert response.status == 303, html(response)
    return dict(response.headers)["Location"]


def follow(app, response) -> str:
    parts = urlsplit(location(response))
    return html(app(Request("GET", parts.path, {key: values[0] for key, values in parse_qs(parts.query).items()})))


def edit_form(letter, text: str) -> dict[str, str]:
    return {"id": letter.id, "version": letter.version, "letter": text}


class TestNewLetter:
    def test_creates_the_letter_and_opens_the_editor(self, make_app):
        app = make_app()

        page = follow(app, app(Request("POST", "/cartas/nova", form=FORM)))

        assert "Escrevo para me candidatar à vaga de Dev Python" in page and '<textarea name="letter"' in page

    def test_lists_what_is_missing_and_keeps_what_was_typed(self, make_app):
        page = html(make_app()(Request("POST", "/cartas/nova", form={"company": "Nuvem <Fictícia>", "text": " "})))

        assert "Escreva o cargo." in page and "Cole a descrição da vaga." in page
        assert 'value="Nuvem &lt;Fictícia&gt;"' in page

    def test_warns_before_replacing_a_letter(self, make_app, letters):
        letters.save(letters.create(letter_request(title="Dev Python")), "Minha versão.")
        app = make_app()

        page = html(app(Request("POST", "/cartas/nova", form=FORM)))

        assert "Já existe uma carta" in page and "você editou" in page and 'name="replace"' in page
        assert letters.all()[0].text == "Minha versão."
        app(Request("POST", "/cartas/nova", form={**FORM, "replace": "1"}))
        assert "Escrevo para me candidatar" in letters.all()[0].text

    def test_only_offers_english_to_who_accepts_it(self, make_app, make_letters, example_base_data):
        assert 'name="locale"' in html(make_app()(Request("GET", "/cartas/nova")))

        app = make_app(letters=make_letters(only_portuguese(example_base_data)))
        assert 'name="locale"' not in html(app(Request("GET", "/cartas/nova")))

    def test_an_invalid_language_is_automatic(self, make_app):
        assert location(make_app()(Request("POST", "/cartas/nova", form={**FORM, "locale": "xx"})))


class TestSavedJobs:
    def test_finds_a_job_and_fills_the_form(self, make_app, applications):
        saved = applications.save(application(company="Café Ação", description="Descrição guardada"))
        applications.save(application(job_key="2", company="Outra"))
        app = make_app()

        found = html(app(Request("GET", "/cartas/nova", {"busca": "cafe junior"})))
        assert "Café Ação" in found and "Outra" not in found

        filled = html(app(Request("GET", "/cartas/nova", {"vaga": str(saved.id)})))
        assert 'value="Café Ação"' in filled and "Descrição guardada</textarea>" in filled

    @pytest.mark.parametrize("job_id", ["999", "abc", "-1"])
    def test_an_unknown_job_leaves_the_form_empty(self, make_app, job_id):
        assert make_app()(Request("GET", "/cartas/nova", {"vaga": job_id})).status == 200

    def test_says_when_nothing_was_found(self, make_app):
        assert "Nenhuma vaga encontrada" in html(make_app()(Request("GET", "/cartas/nova", {"busca": "nada"})))


class TestEditor:
    def test_saves_the_text_escaping_it_on_the_page(self, make_app, letters):
        letter = letters.create(letter_request())
        app = make_app()

        page = follow(app, app(Request("POST", "/cartas/salvar", form=edit_form(letter, "</textarea><script>x</script>"))))

        assert "Carta salva" in page and "<script>x" not in page
        assert letters.get(letter.id).text == "</textarea><script>x</script>"

    def test_an_old_tab_is_warned_and_keeps_the_typed_text(self, make_app, letters):
        old = letters.create(letter_request())
        letters.save(old, "Versão nova.")

        page = html(make_app()(Request("POST", "/cartas/salvar", form=edit_form(old, "Versão velha."))))

        assert "mudou em outra aba" in page and "Versão velha.</textarea>" in page
        assert letters.get(old.id).text == "Versão nova."

    def test_an_empty_text_is_not_saved(self, make_app, letters):
        letter = letters.create(letter_request())

        page = html(make_app()(Request("POST", "/cartas/salvar", form={"id": letter.id, "version": letter.version})))

        assert "A carta está vazia" in page and letters.get(letter.id) == letter

    def test_regenerating_an_edited_letter_asks_first(self, make_app, letters):
        letter = letters.save(letters.create(letter_request()), "Minha versão.")
        app = make_app()
        form = {"id": letter.id, "version": letter.version}

        page = html(app(Request("POST", "/cartas/gerar-de-novo", form=form)))
        assert "Você editou esta carta" in page and letters.get(letter.id).text == "Minha versão."

        page = follow(app, app(Request("POST", "/cartas/gerar-de-novo", form={**form, "confirmed": "1"})))
        assert "Escrevo para me candidatar" in page

    def test_an_unknown_letter_goes_back_to_the_list(self, make_app):
        response = make_app()(Request("GET", "/cartas/editar", {"id": "../../personal/cv_base"}))

        assert response.status == 404 and "Carta não encontrada" in html(response)

    def test_warns_about_a_refused_area(self, make_app, letters):
        letter = letters.create(letter_request(title="Analista de Suporte", text="Vaga de suporte técnico."))

        assert "área que você recusa" in html(make_app()(Request("GET", "/cartas/editar", {"id": letter.id})))


class TestPdf:
    def test_saves_generates_and_downloads(self, make_app, letters):
        letter = letters.create(letter_request())
        app = make_app()

        page = follow(app, app(Request("POST", "/cartas/pdf", form=edit_form(letter, "Texto final."))))
        assert "PDF pronto" in page

        response = app(Request("GET", "/cartas/pdf", {"id": letter.id}))
        headers = dict(response.headers)
        assert response.content_type == "application/pdf" and b"Texto final." in response.body
        assert headers["Content-Disposition"] == 'attachment; filename="Carta_Apresentacao_Maria_Exemplo.pdf"'
        viewed = app(Request("GET", "/cartas/pdf", {"id": letter.id, "ver": "1"}))
        assert dict(viewed.headers)["Content-Disposition"].startswith("inline")

    def test_a_pdf_failure_is_explained_and_the_text_is_saved(self, make_app, letters, exporter):
        letter = letters.create(letter_request())
        exporter.error = PdfExportError("Nenhum navegador para gerar o PDF.")

        page = html(make_app()(Request("POST", "/cartas/pdf", form=edit_form(letter, "Texto final."))))

        assert "Nenhum navegador" in page and "Texto final.</textarea>" in page
        assert letters.get(letter.id).text == "Texto final."

    def test_an_outdated_pdf_is_pointed_out(self, make_app, letters):
        letter = letters.save(letters.export_pdf(letters.create(letter_request())), "Mudou.")

        assert "antes da última mudança" in html(make_app()(Request("GET", "/cartas/editar", {"id": letter.id})))

    def test_a_missing_pdf(self, make_app, letters):
        letter = letters.create(letter_request())

        assert make_app()(Request("GET", "/cartas/pdf", {"id": letter.id})).status == 404


class TestListAndPresentations:
    def test_the_menu_leads_to_the_list(self, make_app, letters):
        letters.create(letter_request())

        page = html(make_app()(Request("GET", "/cartas")))

        assert '<a href="/cartas">Cartas</a>' in page and "Nuvem Fictícia" in page and 'href="/cartas/nova"' in page

    def test_saves_one_text_per_wanted_area(self, make_app, letters):
        app = make_app()
        page = html(app(Request("GET", "/cartas/apresentacao")))
        assert 'name="pt_dev"' in page and 'name="en_devops"' in page and "pt_suporte" not in page

        app(Request("POST", "/cartas/apresentacao", form={"pt_dev": "Gosto de código.\r\n", "pt_suporte": "x"}))
        assert letters.presentations().text_for({"dev"}, "pt") == "Gosto de código."

        app(Request("POST", "/cartas/apresentacao", form={}))
        assert letters.presentations().text_for({"dev"}, "pt") is None

    @pytest.mark.parametrize("path", ["/cartas", "/cartas/nova", "/cartas/apresentacao"])
    def test_explains_a_missing_profile(self, make_app, make_letters, path):
        page = html(make_app(letters=make_letters(None))(Request("GET", path)))

        assert "Monte o seu perfil" in page

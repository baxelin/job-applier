import json
from datetime import datetime

import pytest

from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind, FieldOption, FormField
from job_applier.web.http import Request
from tests.factories import text_field, tracker_for
from tests.storage.conftest import application
from tests.web.test_web_app import html, redirect_query

NOW = datetime(2026, 12, 15, 10, 0)


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def saved(answers_path):
    def find(answer_id: str):
        book = AnswerBook.model_validate_json(answers_path.read_text(encoding="utf-8"))
        return next((answer for answer in book.answers if answer.id == answer_id), None)

    return find


@pytest.fixture
def answer(app):
    def run(question: str, text: str) -> None:
        app(Request("POST", "/perguntas", form={"question": question, "answer": text}))

    return run


@pytest.fixture
def block(applications, tmp_path):
    def run(company: str, *fields: FormField, at: datetime = NOW) -> None:
        job = applications.save(
            application(job_key=company, company=company, apply_type="candidatura_simplificada")
        )
        tracker_for(tmp_path, now=lambda: at).record_unknown_questions(job, fields)

    return run


def get(app, path: str, **query: str) -> str:
    return html(app(Request("GET", path, query=query)))


def post(app, path: str, **form: str):
    return app(Request("POST", path, form=form))


class TestList:
    def test_separates_the_answers_by_what_can_be_done(self, app, answer):
        answer("Possui CNH?", "Sim, <B>")

        page = get(app, "/respostas")

        panel, rest = page.split("Respostas prontas")
        ready, silent = rest.split("O robô não responde, de propósito")
        assert "possui cnh" in panel and "Sim, &lt;B&gt;" in panel
        assert "/respostas/apagar?id=possui-cnh" in panel and "/respostas/editar?id=possui-cnh" in panel
        assert "Imediata" in ready and "Immediately" in ready and "/respostas/editar?id=inicio" in ready
        assert "/respostas/apagar" not in ready + silent
        assert "/respostas/editar?id=pcd" in silent
        assert "2.400" in silent and "2.000" in silent

    def test_yes_and_no_appear_in_portuguese(self, app, answer):
        answer("Possui CNH?", "Yes")

        assert '<p class="pre">Sim</p>' in get(app, "/respostas")

    def test_searches_questions_and_answers_ignoring_accents(self, app, answer):
        answer("Possui habilitação?", "Sim")

        page = get(app, "/respostas", busca="HABILITACAO")

        assert "possui habilitação" in page and "/respostas/editar?id=inicio" not in page
        assert "/respostas/editar?id=inicio" in get(app, "/respostas", busca="imediata")

    def test_shows_only_the_answer_in_use_when_there_are_two(self, app, answers_path):
        data = json.loads(answers_path.read_text(encoding="utf-8"))
        for answer_id, text in (("possui-cnh", "Sim"), ("possui-cnh-2", "Não")):
            data["answers"].append({"id": answer_id, "patterns": ["possui cnh"], "answer": {"pt": text, "en": text}})
        answers_path.write_text(json.dumps(data), encoding="utf-8")

        page = get(app, "/respostas")

        assert "editar?id=possui-cnh-2" in page and 'editar?id=possui-cnh"' not in page

    def test_explains_a_missing_or_broken_file(self, app, answers_path):
        answers_path.write_text('{"answers": [', encoding="utf-8")
        assert "respostas.json" in get(app, "/respostas")
        answers_path.unlink()
        assert "faça o onboarding" in get(app, "/respostas")

    def test_the_menu_leads_to_it(self, app):
        assert '<a href="/respostas">Respostas</a>' in get(app, "/")


class TestEditing:
    def test_saves_and_confirms(self, app, answer, saved):
        answer("Possui CNH?", "Sim")
        page = get(app, "/respostas/editar", id="possui-cnh")
        assert ">Sim</textarea>" in page and 'name="english"' not in page

        response = post(app, "/respostas/editar", id="possui-cnh", version=saved("possui-cnh").version, answer="Não")

        assert response.status == 303 and redirect_query(response)["salva"] == ["possui cnh"]
        assert saved("possui-cnh").answer.pt == "Não"

    def test_a_ready_answer_has_one_field_per_language(self, app, saved):
        page = get(app, "/respostas/editar", id="inicio")
        assert ">Imediata</textarea>" in page and ">Immediately</textarea>" in page and "start date" in page

        post(app, "/respostas/editar", id="inicio", version=saved("inicio").version, answer="Já", english="Now")

        assert (saved("inicio").answer.pt, saved("inicio").answer.en) == ("Já", "Now")

    def test_who_only_takes_portuguese_jobs_does_not_see_the_english(self, make_app, example_base_data, answers_path):
        data = json.loads(answers_path.read_text(encoding="utf-8"))
        del data["answers"][0]["answer"]["en"]
        answers_path.write_text(json.dumps(data), encoding="utf-8")
        filters = example_base_data.settings.filters.model_copy(update={"job_languages": ["pt"]})
        settings = example_base_data.settings.model_copy(update={"filters": filters})
        app = make_app(base_data=example_base_data.model_copy(update={"settings": settings}))

        assert 'name="english"' not in get(app, "/respostas/editar", id="inicio")

    def test_uses_the_field_seen_in_the_form(self, app, answer, block):
        options = tuple(FieldOption(label=label, control=label) for label in ("Yes", "No"))
        block("Petz", FormField(kind=FieldKind.RADIO, question="Tem CNH?", options=options))
        block("Loja", FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=9))
        answer("Tem CNH?", "Yes")
        answer("Por que nós?", "Produto")

        choice = get(app, "/respostas/editar", id="tem-cnh")
        text = get(app, "/respostas/editar", id="por-que-nos")

        assert 'value="Yes" class="option chosen"' in choice and 'value="No" class="option"' in choice
        assert 'maxlength="9"' in text and "Não sei que tipo de campo" not in text

    def test_warns_when_the_field_is_unknown(self, app, answer):
        answer("Possui CNH?", "Sim")

        assert "Não sei que tipo de campo" in get(app, "/respostas/editar", id="possui-cnh")

    def test_an_error_keeps_the_typed_text(self, app, answer, block, saved):
        block("Loja", FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=9))
        answer("Por que nós?", "Produto")

        response = post(
            app, "/respostas/editar", id="por-que-nos", version=saved("por-que-nos").version, answer="Comprida demais"
        )

        assert response.status == 400 and "até 9 caracteres" in html(response)
        assert ">Comprida demais</textarea>" in html(response) and saved("por-que-nos").answer.pt == "Produto"

    def test_a_change_in_another_tab_is_shown_and_nothing_is_saved(self, app, answer, saved):
        answer("Possui CNH?", "Sim")
        seen = saved("possui-cnh").version
        post(app, "/respostas/editar", id="possui-cnh", version=seen, answer="Não")

        response = post(app, "/respostas/editar", id="possui-cnh", version=seen, answer="Talvez")

        page = html(response)
        assert response.status == 409 and "mudou" in page
        assert ">Talvez</textarea>" in page and "Não" in page
        assert saved("possui-cnh").answer.pt == "Não"

    def test_an_answer_deleted_in_another_tab_still_shows_the_typed_text(self, app):
        response = post(app, "/respostas/editar", id="possui-cnh", version="x", answer="Um texto comprido", english="A long text")

        page = html(response)
        assert response.status == 409 and "Um texto comprido" in page and "A long text" in page

    def test_a_null_answer_needs_the_confirmation(self, app, saved):
        assert "de propósito" in get(app, "/respostas/editar", id="pcd")
        form = {"id": "pcd", "version": saved("pcd").version, "answer": "Não", "english": "No"}

        refused = post(app, "/respostas/editar", **form)
        assert refused.status == 400 and saved("pcd").answer is None and ">Não</textarea>" in html(refused)

        post(app, "/respostas/editar", **form, confirmed="1")
        assert saved("pcd").answer.pt == "Não"

    def test_says_how_many_jobs_wait_again(self, app, block, saved):
        """Uma resposta pronta atende várias perguntas, e só a vaga sabe o limite do campo dela."""
        block("Loja", FormField(kind=FieldKind.TEXT, question="Start date?", max_length=9))
        block("Petz", FormField(kind=FieldKind.TEXT, question="Start date?", max_length=30))

        response = post(
            app, "/respostas/editar", id="inicio", version=saved("inicio").version, answer="Em trinta dias",
            english="In thirty days",
        )

        assert redirect_query(response)["voltaram"] == ["1"]

    def test_a_running_command_is_only_a_warning(self, make_app, saved):
        response = post(
            make_app(busy=True), "/respostas/editar", id="inicio", version=saved("inicio").version, answer="Já",
            english="Now",
        )

        assert redirect_query(response)["rodando"] == ["1"] and saved("inicio").answer.pt == "Já"
        assert "a partir do próximo" in get(make_app(), "/respostas", rodando="1")

    def test_unknown_answer(self, app):
        assert app(Request("GET", "/respostas/editar", query={"id": "nada"})).status == 404


class TestDeleting:
    def test_the_page_shows_the_effects_and_changes_nothing(self, app, answer, block, answers_path):
        block("Loja & Cia", text_field("Por que nós?"))
        answer("Por que nós?", "Produto")
        before = answers_path.read_text(encoding="utf-8")

        page = get(app, "/respostas/apagar", id="por-que-nos")

        assert "Loja &amp; Cia" in page and "volta a esperar" in page and "fica sem resposta" in page
        assert answers_path.read_text(encoding="utf-8") == before

    def test_shows_what_a_general_rule_would_answer(self, app, answer):
        answer("Qual a sua pretensão salarial?", "9000")

        page = get(app, "/respostas/apagar", id="qual-a-sua-pretensao-salarial")

        assert "2400" in page and "fica sem resposta" not in page

    def test_deletes(self, app, answer, block, saved):
        block("Loja", text_field("Por que nós?"))
        answer("Por que nós?", "Produto")

        response = post(app, "/respostas/apagar", id="por-que-nos", version=saved("por-que-nos").version)

        assert redirect_query(response) == {"apagada": ["por que nós"], "voltaram": ["1"]}
        assert saved("por-que-nos") is None
        page = get(app, "/respostas", apagada="por que nós", voltaram="1")
        assert "1 vaga voltou a esperar" in page

    def test_a_change_in_another_tab_stops_it(self, app, answer, saved):
        answer("Possui CNH?", "Sim")
        seen = saved("possui-cnh").version
        post(app, "/respostas/editar", id="possui-cnh", version=seen, answer="Não")

        response = post(app, "/respostas/apagar", id="possui-cnh", version=seen)

        assert response.status == 409 and saved("possui-cnh")

    def test_a_ready_answer_has_no_page_to_delete(self, app, saved):
        assert app(Request("GET", "/respostas/apagar", query={"id": "inicio"})).status == 404
        post(app, "/respostas/apagar", id="inicio", version=saved("inicio").version)
        assert saved("inicio")

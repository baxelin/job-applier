from urllib.parse import parse_qs, urlsplit

from job_applier.models.answer_book import AnswerBook
from job_applier.web.http import Request
from tests.web.conftest import question


def html(response) -> str:
    return response.body.decode("utf-8")


def redirect_query(response) -> dict[str, list[str]]:
    location = dict(response.headers)["Location"]
    return parse_qs(urlsplit(location).query)


class TestDashboard:
    def test_shows_the_day_and_the_profile(self, make_app):
        page = html(make_app()(Request("GET", "/")))

        assert "Painel de 15/12/2026" in page
        assert "Dados base válidos" in page
        assert "1 prontas para enviar" in page

    def test_points_to_the_onboarding_when_there_is_no_profile(self, make_app):
        page = html(make_app(base_data=None)(Request("GET", "/")))

        assert 'class="card alert"' in page and "Arquivo não encontrado" in page

    def test_links_to_the_blocking_questions(self, make_app):
        page = html(make_app(questions=(question("Possui CNH?"),))(Request("GET", "/")))

        assert '<span class="badge">1</span>' in page
        assert '1 travadas por pergunta: <a href="/perguntas">' in page


class TestQuestions:
    def test_lists_each_blocking_question_with_a_form(self, make_app):
        page = html(make_app(questions=(question("Possui CNH?", "Petz"),))(Request("GET", "/perguntas")))

        assert "<h2>Possui CNH?</h2>" in page
        assert "Apareceu 2x, última vez em Petz (Analista de RH)" in page
        assert 'name="question" value="Possui CNH?"' in page

    def test_escapes_question_text(self, make_app):
        page = html(make_app(questions=(question("<script>alert(1)</script>"),))(Request("GET", "/perguntas")))

        assert "<script>alert(1)</script>" not in page
        assert "&lt;script&gt;" in page

    def test_saves_the_answer_and_confirms(self, make_app, answers_path):
        response = make_app()(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": "Sim"}))

        assert response.status == 303
        assert redirect_query(response) == {"salva": ["Possui CNH?"]}
        saved = AnswerBook.model_validate_json(answers_path.read_text(encoding="utf-8")).answers[-1]
        assert (saved.patterns, saved.answer.pt) == (["possui cnh"], "Sim")

    def test_explains_why_the_answer_was_not_saved(self, make_app):
        response = make_app()(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": " "}))

        assert redirect_query(response)["erro"] == ["Escreva a resposta antes de salvar."]

    def test_asks_for_the_onboarding_without_answers_file(self, make_app, answers_path):
        answers_path.unlink()

        response = make_app()(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": "Sim"}))

        assert "faça o onboarding" in redirect_query(response)["erro"][0]

    def test_shows_messages_from_the_redirect(self, make_app):
        page = html(make_app()(Request("GET", "/perguntas", query={"salva": "Possui CNH?"})))

        assert 'Resposta salva para "Possui CNH?".' in page


class TestOtherRoutes:
    def test_serves_the_stylesheet(self, make_app):
        response = make_app()(Request("GET", "/estilo.css"))

        assert response.content_type.startswith("text/css") and b".card" in response.body

    def test_unknown_page(self, make_app):
        assert make_app()(Request("GET", "/nada")).status == 404

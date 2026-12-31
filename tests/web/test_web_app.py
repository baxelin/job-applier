import json
from urllib.parse import parse_qs, urlsplit

import pytest

from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind
from job_applier.storage.database_backups import DatabaseUpdateError
from job_applier.web.http import Request
from tests.storage.conftest import application
from tests.web.conftest import FakeSummaryBuilder, question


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
        assert "Pasta dos dados: " in page and "jhenyfer" in page
        assert "1 prontas para enviar" in page

    def test_points_to_the_onboarding_when_there_is_no_profile(self, make_app):
        page = html(make_app(base_data=None)(Request("GET", "/")))

        assert 'class="card alert"' in page and "Arquivo não encontrado" in page

    def test_links_to_the_blocking_questions(self, make_app):
        page = html(make_app(questions=(question("Possui CNH?"),))(Request("GET", "/")))

        assert '<span class="badge">1</span>' in page
        assert '1 travadas por pergunta: <a href="/perguntas">' in page


    def test_links_to_the_jobs_with_an_unconfirmed_submission(self, make_app):
        page = html(make_app(unconfirmed=(application(company="Petz"),))(Request("GET", "/")))

        assert "1 com envio sem confirmação" in page
        assert '<a href="https://www.linkedin.com/jobs/view/1/"' in page and "Petz: Dev Júnior" in page

    def test_an_unconfirmed_inhire_submission_links_to_the_inhire_page(self, make_app):
        job = application(external_apply_url="https://exemplo.inhire.app/vagas/1", apply_type="site_externo")

        assert '<a href="https://exemplo.inhire.app/vagas/1"' in html(make_app(unconfirmed=(job,))(Request("GET", "/")))

    def test_inhire_jobs_lead_to_the_run_page(self, make_app):
        page = html(make_app(inhire_pending=2)(Request("GET", "/")))

        assert '2 na InHire: <a href="/executar">' in page

    def test_links_to_the_jobs_without_a_known_apply_button(self, make_app):
        page = html(make_app(to_check=(application(company="Petz"),))(Request("GET", "/")))

        assert "1 sem botão de candidatura reconhecido" in page
        assert '<a href="https://www.linkedin.com/jobs/view/1/"' in page and "Petz: Dev Júnior" in page


class TestDatabaseThatCannotBeUpdated:
    @pytest.mark.parametrize("path", ["/", "/perguntas", "/perfil", "/executar"])
    def test_every_page_explains_the_problem(self, make_app, monkeypatch, path):
        def fail(self, day):
            raise DatabaseUpdateError("Não consegui salvar a cópia <C:/dados>.")

        monkeypatch.setattr(FakeSummaryBuilder, "build", fail)

        response = make_app()(Request("GET", path))

        assert response.status == 503
        assert "Não consegui salvar a cópia &lt;C:/dados&gt;." in html(response)
        assert "Tentar de novo" in html(response)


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

        assert response.status == 400 and "Escreva a resposta antes de salvar." in html(response)

    def test_a_number_field_refuses_text(self, make_app, answers_path):
        before = answers_path.read_text(encoding="utf-8")
        app = make_app(questions=(question("Anos com Excel?", kind=FieldKind.NUMBER),))

        response = app(Request("POST", "/perguntas", form={"question": "Anos com Excel?", "answer": "3 anos"}))

        assert "só aceita número" in html(response) and 'value="3 anos"' in html(response)
        assert answers_path.read_text(encoding="utf-8") == before

    def test_an_answer_longer_than_the_field_is_refused_with_the_limit(self, make_app, answers_path):
        before = answers_path.read_text(encoding="utf-8")
        app = make_app(questions=(question("Nível de inglês?", kind=FieldKind.TEXT, max_length=20),))

        page = html(app(Request("GET", "/perguntas")))
        refused = app(Request("POST", "/perguntas", form={"question": "Nível de inglês?", "answer": "a" * 21}))

        assert "até 20 caracteres" in page and 'maxlength="20"' in page
        assert "a sua resposta tem 21" in html(refused) and "a" * 21 in html(refused)
        assert answers_path.read_text(encoding="utf-8") == before
        accepted = app(Request("POST", "/perguntas", form={"question": "Nível de inglês?", "answer": "a" * 20}))
        assert "salva" in redirect_query(accepted)

    def test_a_number_field_asks_only_for_the_number(self, make_app):
        app = make_app(questions=(question("Anos com Excel?", kind=FieldKind.NUMBER),))

        page = html(app(Request("GET", "/perguntas")))

        assert 'inputmode="decimal"' in page and '<textarea name="answer"' not in page

    def test_a_search_field_can_only_be_answered_on_linkedin(self, make_app):
        app = make_app(questions=(question("Cidade?", kind=FieldKind.TYPEAHEAD),))

        page = html(app(Request("GET", "/perguntas")))

        assert "direto no LinkedIn" in page and 'name="answer"' not in page

    def test_asks_for_the_onboarding_without_answers_file(self, make_app, answers_path):
        answers_path.unlink()

        response = make_app()(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": "Sim"}))

        assert "faça o onboarding" in html(response)

    def test_shows_messages_from_the_redirect(self, make_app):
        page = html(make_app()(Request("GET", "/perguntas", query={"salva": "Possui CNH?"})))

        assert 'Resposta salva para "Possui CNH?".' in page


class TestAnsweredQuestions:
    def test_they_leave_the_list_and_the_menu_number(self, make_app):
        done = question("Possui CNH?").model_copy(
            update={"reply": "Sim, <B>", "answer_id": "possui-cnh", "answer_version": "x"}
        )

        page = html(make_app(questions=(question("Tem hobby?"),), answered=(done,))(Request("GET", "/perguntas")))

        assert '<span class="badge">1</span>' in page
        waiting, answered = page.split("Já respondidas, esperando nova tentativa")
        assert "Possui CNH?" not in waiting and "Possui CNH?" in answered
        assert "Sim, &lt;B&gt;" in answered and 'href="/respostas/editar?id=possui-cnh"' in answered

    def test_an_answer_that_does_not_fit_shows_the_reason_and_the_current_text(self, make_app):
        asked = question("Nível de inglês?", kind=FieldKind.TEXT, max_length=5).model_copy(
            update={"reply": "Avançado", "answer_version": "abc", "misfits": ("Petz: aceita até 5 caracteres",)}
        )

        page = html(make_app(questions=(asked,))(Request("GET", "/perguntas")))

        assert "Petz: aceita até 5 caracteres" in page and ">Avançado</textarea>" in page
        assert 'name="version" value="abc"' in page

    def test_a_question_answered_in_another_tab_keeps_the_typed_text(self, make_app, answers_path):
        app = make_app()
        app(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": "Sim", "version": ""}))
        before = answers_path.read_text(encoding="utf-8")

        response = app(Request("POST", "/perguntas", form={"question": "Possui CNH?", "answer": "Outra coisa"}))

        assert response.status == 409 and "Outra coisa" in html(response)
        assert answers_path.read_text(encoding="utf-8") == before


class TestOtherRoutes:
    def test_serves_the_stylesheet(self, make_app):
        response = make_app()(Request("GET", "/estilo.css"))

        assert response.content_type.startswith("text/css") and b".card" in response.body

    def test_unknown_page(self, make_app):
        assert make_app()(Request("GET", "/nada")).status == 404


class TestChoiceQuestions:
    def test_a_single_choice_shows_one_button_per_option(self, make_app):
        asked = question("Tem CNH?", kind=FieldKind.RADIO, options=("Yes", "No"))

        page = html(make_app(questions=(asked,))(Request("GET", "/perguntas")))

        assert '<button type="submit" name="answer" value="Yes" class="option">Sim</button>' in page
        assert '<button type="submit" name="answer" value="No" class="option">Não</button>' in page
        assert '<textarea name="answer"' not in page

    def test_a_multiple_choice_shows_checkboxes(self, make_app):
        asked = question("Quais nuvens?", kind=FieldKind.CHECKBOX, options=("AWS", "Azure"))

        page = html(make_app(questions=(asked,))(Request("GET", "/perguntas")))

        assert '<input type="checkbox" value="AWS" class="many">' in page
        assert 'class="many-answer"' in page and '<textarea name="answer"' not in page

    def test_a_choice_without_known_options_asks_for_text(self, make_app):
        asked = question("Nível de inglês?", kind=FieldKind.SELECT)

        page = html(make_app(questions=(asked,))(Request("GET", "/perguntas")))

        assert '<textarea name="answer"' in page and 'class="option"' not in page


class TestProfile:
    def test_shows_the_interview_to_copy_escaped(self, make_app):
        page = html(make_app()(Request("GET", "/perfil")))

        assert "Você vai me entrevistar &lt;com calma&gt;." in page
        assert 'id="copy"' in page and 'action="/perfil"' in page

    def test_the_dashboard_points_to_the_profile_page_without_a_profile(self, make_app):
        assert '<a href="/perfil">Montar o perfil' in html(make_app(base_data=None)(Request("GET", "/")))

    def test_imports_the_pasted_profile_and_confirms(self, make_app, onboarding):
        app = make_app()
        response = app(Request("POST", "/perfil", form={"profile": '{"contact": {}}'}))

        assert onboarding.imported == ['{"contact": {}}']
        assert dict(response.headers)["Location"] == "/perfil?importado=1"
        assert "Perfil importado." in html(app(Request("GET", "/perfil", query={"importado": "1"})))

    def test_lists_the_problems_and_keeps_the_pasted_text(self, make_app, onboarding):
        onboarding.problems = ["Habilidades: o termo \"excell\" não existe no glossário."]

        response = make_app()(Request("POST", "/perfil", form={"profile": '{"skills": "excell"}'}))

        page = html(response)
        assert response.status == 200 and "O perfil não foi importado." in page
        assert "o termo &#34;excell&#34; não existe no glossário." in page
        assert "{&#34;skills&#34;: &#34;excell&#34;}</textarea>" in page

    def test_explains_a_missing_glossary(self, make_app, onboarding):
        onboarding.missing_glossary = True

        page = html(make_app()(Request("GET", "/perfil")))

        assert "Arquivo não encontrado" in page and 'id="copy"' not in page


class TestRunCommands:
    def test_shows_one_button_per_action_with_the_job_limit(self, make_app):
        page = html(make_app()(Request("GET", "/executar")))

        assert "Buscar vagas e se candidatar" in page and "Entrar no LinkedIn" in page
        assert page.count('name="max_jobs"') == 4
        assert page.count('value="1"') == 2 and "AGORA É COM VOCÊ" in page
        assert 'action="/executar/parar"' in page

    def test_starts_the_chosen_action(self, make_app, runner):
        response = make_app()(Request("POST", "/executar", form={"action": "buscar-e-aplicar", "max_jobs": " 15 "}))

        assert runner.started == [("buscar-e-aplicar", 15)]
        assert dict(response.headers)["Location"] == "/executar"

    def test_an_empty_limit_means_no_limit(self, make_app, runner):
        make_app()(Request("POST", "/executar", form={"action": "login"}))

        assert runner.started == [("login", None)]

    def test_explains_an_invalid_limit(self, make_app, runner):
        response = make_app()(Request("POST", "/executar", form={"action": "buscar", "max_jobs": "dez"}))

        assert runner.started == []
        assert redirect_query(response)["erro"] == ["O número de vagas precisa ser um número inteiro, como 20."]

    def test_shows_why_a_command_could_not_start(self, make_app, runner):
        runner.busy = True
        app = make_app()
        response = app(Request("POST", "/executar", form={"action": "buscar"}))

        page = html(app(Request("GET", "/executar", query={"erro": redirect_query(response)["erro"][0]})))
        assert "Já tem um comando rodando" in page

    def test_stop_asks_the_runner_to_stop(self, make_app, runner):
        make_app()(Request("POST", "/executar/parar"))

        assert runner.stopped

    def test_progress_comes_as_json_from_the_given_line(self, make_app):
        response = make_app()(Request("GET", "/executar/andamento", query={"desde": "1"}))

        assert response.content_type.startswith("application/json")
        assert json.loads(response.body) == {
            "label": "Buscar vagas e se candidatar", "lines": ["Vaga 1 de 20"], "next": 2, "running": True,
            "exit_code": None, "stopping": False,
        }

    def test_an_invalid_position_reads_from_the_start(self, make_app):
        response = make_app()(Request("GET", "/executar/andamento", query={"desde": "abc"}))

        assert len(json.loads(response.body)["lines"]) == 2

import json
from datetime import datetime

import pytest

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.answering.form_answerer import FormAnswerer
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.models.form_field import FieldKind, FormField
from job_applier.onboarding.profile_importer import ProfileImporter
from job_applier.onboarding.resume_builder import ProfileError
from job_applier.web.answer_book_editor import AnswerBookEditor
from tests.storage.conftest import application

DRIVER = "Possui CNH?"
SALARY = "Qual a sua pretensão salarial?"
ENGLISH = "Qual é o seu nível de inglês?"
START = "Qual a sua disponibilidade para início?"
YEARS = "Quantos anos de experiência você tem como Business Partner?"


@pytest.fixture
def import_profile(paths, profile_data):
    """Importa o perfil de exemplo, com as preferências trocadas."""

    def run(**preferences):
        profile = {**profile_data, "preferences": {**profile_data["preferences"], **preferences}}
        return ProfileImporter(paths, now=lambda: datetime(2026, 12, 29, 10, 0)).import_text(json.dumps(profile))

    return run


@pytest.fixture
def panel(paths, import_profile):
    """Responde perguntas no painel depois da primeira importação."""
    import_profile()
    editor = AnswerBookEditor(paths.answer_book, BaseDataLoader(paths))

    def answer(**answers):
        for question, text in answers.items():
            editor.add(globals()[question], text)

    return answer


@pytest.fixture
def reply(paths):
    def to(question: str) -> str | None:
        data = BaseDataLoader(paths).load()
        answerer = FormAnswerer(data.answer_book, data.resume, data.glossary)
        answer = answerer.answer(FormField(kind=FieldKind.TEXT, question=question, required=True), application())
        return answer.text if answer else None

    return to


class TestPanelAnswersOnReimport:
    def test_keeps_the_panel_answers_next_to_the_new_ones(self, panel, import_profile, reply):
        panel(DRIVER="Sim, categoria B", YEARS="3")

        import_profile(salary_expected=9000)

        assert reply(DRIVER) == "Sim, categoria B"
        assert reply(YEARS) == "3"
        assert reply(SALARY) == "9000"

    def test_the_new_interview_wins_over_an_old_panel_answer_about_the_same_thing(self, panel, import_profile, reply):
        panel(SALARY="6500", ENGLISH="Nenhum", START="Em 30 dias", DRIVER="Sim")

        import_profile(salary_expected=9000, english_level="Avançado", start_availability="15 dias")

        assert (reply(SALARY), reply(ENGLISH), reply(START)) == ("9000", "Avançado", "15 dias")
        assert reply(DRIVER) == "Sim"

    def test_the_panel_answer_stays_when_the_interview_says_the_same_as_before(self, panel, import_profile, reply):
        """Ela só existe porque a resposta da entrevista não servia para aquela pergunta."""
        panel(ENGLISH="Nenhum")

        import_profile(salary_expected=9000)

        assert reply(ENGLISH) == "Nenhum"

    def test_a_topic_the_interview_starts_to_cover_uses_the_interview(self, panel, import_profile, reply):
        panel(YEARS="3")

        import_profile(career={"names": ["business partner"], "years": 5})

        assert reply(YEARS) == "5"

    def test_a_topic_the_interview_leaves_blank_keeps_the_panel_answer(self, paths, import_profile, reply):
        import_profile(works_nights_or_weekends=False)
        AnswerBookEditor(paths.answer_book, BaseDataLoader(paths)).add("Pode trabalhar aos sábados?", "Às vezes")

        import_profile(works_nights_or_weekends=None)

        assert reply("Pode trabalhar aos sábados?") == "Às vezes"

    def test_ids_and_questions_do_not_conflict(self, paths, panel, import_profile):
        panel(DRIVER="Não")
        panel(DRIVER="Sim")
        book = json.loads(paths.answer_book.read_text(encoding="utf-8"))
        book["answers"].append({"id": "pcd-2", "patterns": ["pcd"], "answer": {"pt": "Nenhuma"}})
        paths.answer_book.write_text(json.dumps(book), encoding="utf-8")

        answers = import_profile().answer_book.answers

        ids = [answer.id for answer in answers]
        assert len(ids) == len(set(ids)) and "pcd-2" in ids
        assert [answer.answer.pt for answer in answers if answer.patterns == ["possui cnh"]] == ["Sim"]

    def test_the_interview_takes_back_an_id_used_by_the_panel(self, paths, panel, import_profile, profile_data):
        """O id "portfolio" só é da entrevista quando a pessoa informa um site."""
        editor = AnswerBookEditor(paths.answer_book, BaseDataLoader(paths))
        editor.add("Portfolio", "Não tenho")
        assert "portfolio" in [answer.id for answer in BaseDataLoader(paths).load().answer_book.answers]
        profile_data["contact"]["website_url"] = "https://ana.example.com/"

        answers = {answer.id: answer for answer in import_profile().answer_book.answers}

        assert answers["portfolio"].answer.pt == "https://ana.example.com/"
        assert "portfolio-2" not in answers

    def test_answers_saved_by_version_0_1_0_are_kept(self, paths, panel, import_profile, reply):
        """Aquela versão gravava só o português."""
        panel(DRIVER="Sim")
        book = json.loads(paths.answer_book.read_text(encoding="utf-8"))
        del book["answers"][-1]["answer"]["en"]
        paths.answer_book.write_text(json.dumps(book), encoding="utf-8")

        import_profile(salary_expected=9000)

        assert reply(DRIVER) == "Sim"

    def test_importing_twice_changes_nothing(self, paths, panel, import_profile):
        panel(DRIVER="Sim")
        import_profile()
        first = paths.answer_book.read_text(encoding="utf-8")

        import_profile()

        assert paths.answer_book.read_text(encoding="utf-8") == first

    def test_keeps_the_backup_of_the_previous_answers(self, paths, panel, import_profile):
        panel(SALARY="6500")
        before = paths.answer_book.read_text(encoding="utf-8")

        import_profile(salary_expected=9000)

        backup = paths.answer_book.with_name("respostas.antes-de-importar-2026-12-29_10-00-00.json")
        assert backup.read_text(encoding="utf-8") == before

    def test_an_unreadable_answer_book_stops_the_import_and_changes_nothing(self, paths, panel, import_profile):
        paths.answer_book.write_text('{"answers": [', encoding="utf-8")
        files = {path: path.read_bytes() for path in paths.resume.parent.iterdir()}

        with pytest.raises(ProfileError) as error:
            import_profile()

        assert "respostas.json" in error.value.problems[0]
        assert {path: path.read_bytes() for path in paths.resume.parent.iterdir()} == files

    def test_a_broken_resume_does_not_block_the_import(self, paths, panel, import_profile, reply):
        panel(DRIVER="Sim")
        paths.resume.write_text("cv antigo", encoding="utf-8")

        import_profile()

        assert reply(DRIVER) == "Sim"

    def test_no_interview_answer_looks_like_a_panel_answer(self, import_profile):
        assert not [answer.id for answer in import_profile().answer_book.answers if DirectAnswer.is_direct(answer)]

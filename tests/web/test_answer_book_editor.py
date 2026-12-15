import json

import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind, FormField
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor
from tests.storage.conftest import application


@pytest.fixture
def answers_path(tmp_path, answer_book_data):
    path = tmp_path / "respostas.json"
    path.write_text(json.dumps(answer_book_data, ensure_ascii=False), encoding="utf-8")
    return path


def load(path) -> AnswerBook:
    return AnswerBook.model_validate_json(path.read_text(encoding="utf-8"))


class TestAnswerBookEditor:
    def test_adds_the_question_as_a_direct_answer(self, answers_path):
        AnswerBookEditor(answers_path).add("  Qual a sua pretençao   salarial? ", " 8500 ")

        added = load(answers_path).answers[-1]
        assert added.id == "qual-a-sua-pretencao-salarial"
        assert added.patterns == ["qual a sua pretençao salarial"]
        assert added.answer.pt == "8500"

    def test_the_saved_answer_answers_the_same_question_next_time(self, answers_path, example_base_data):
        question = "Quantos anos de experiência você tem como Business Partner?"
        AnswerBookEditor(answers_path).add(question, "3")
        answerer = FormAnswerer(load(answers_path), example_base_data.resume, example_base_data.glossary)

        field = FormField(kind=FieldKind.NUMBER, question=question, control="_r_1_", required=True)

        assert answerer.answer(field, application()).text == "3"

    def test_keeps_ids_unique(self, answers_path):
        editor = AnswerBookEditor(answers_path)
        editor.add("Possui CNH?", "Sim")
        editor.add("Possui CNH!", "Sim")

        assert [answer.id for answer in load(answers_path).answers][-2:] == ["possui-cnh", "possui-cnh-2"]

    def test_refuses_empty_answers_without_touching_the_file(self, answers_path):
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="Escreva a resposta"):
            AnswerBookEditor(answers_path).add("Possui CNH?", "   ")

        assert answers_path.read_text(encoding="utf-8") == before
        assert not answers_path.with_suffix(".json.tmp").exists()

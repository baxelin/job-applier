import json

import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.models.answer_book import AnswerBook
from job_applier.models.base import Locale
from job_applier.models.form_field import FieldKind, FormField
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor
from tests.storage.conftest import application


@pytest.fixture
def paths(tmp_path, answer_book_data, example_base_data) -> BaseDataPaths:
    """Dados base completos, que aceitam vagas em português e em inglês."""
    paths = BaseDataPaths.from_project_root(tmp_path)
    paths.resume.parent.mkdir()
    paths.settings.parent.mkdir()
    paths.answer_book.write_text(json.dumps(answer_book_data, ensure_ascii=False), encoding="utf-8")
    paths.resume.write_text(example_base_data.resume.model_dump_json(), encoding="utf-8")
    paths.glossary.write_text(example_base_data.glossary.model_dump_json(), encoding="utf-8")
    paths.settings.write_text(example_base_data.settings.model_dump_json(), encoding="utf-8")
    return paths


@pytest.fixture
def answers_path(paths):
    return paths.answer_book


def editor_for(answers_path) -> AnswerBookEditor:
    root = answers_path.parent.parent
    return AnswerBookEditor(answers_path, BaseDataLoader(BaseDataPaths.from_project_root(root)))


def load(path) -> AnswerBook:
    return AnswerBook.model_validate_json(path.read_text(encoding="utf-8"))


class TestAnswerBookEditor:
    def test_adds_the_question_as_a_direct_answer(self, answers_path):
        editor_for(answers_path).add("  Qual a sua pretençao   salarial? ", " 8500 ")

        added = load(answers_path).answers[-1]
        assert added.id == "qual-a-sua-pretencao-salarial"
        assert added.patterns == ["qual a sua pretençao salarial"]
        assert added.answer.pt == "8500"

    def test_the_saved_answer_answers_the_same_question_next_time(self, answers_path, example_base_data):
        question = "Quantos anos de experiência você tem como Business Partner?"
        editor_for(answers_path).add(question, "3")
        answerer = FormAnswerer(load(answers_path), example_base_data.resume, example_base_data.glossary)

        field = FormField(kind=FieldKind.NUMBER, question=question, control="_r_1_", required=True)

        assert answerer.answer(field, application()).text == "3"

    def test_the_base_data_stays_valid_when_english_jobs_are_accepted(self, paths):
        editor_for(paths.answer_book).add("Do you have a driver's license?", "Yes")

        base_data = BaseDataLoader(paths).load()
        assert Locale.EN in base_data.settings.filters.job_languages
        assert base_data.answer_book.answers[-1].answer.en == "Yes"

    def test_refuses_to_save_when_the_base_data_would_be_invalid(self, paths):
        paths.resume.unlink()
        before = paths.answer_book.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="não foi salva"):
            editor_for(paths.answer_book).add("Possui CNH?", "Sim")

        assert paths.answer_book.read_text(encoding="utf-8") == before

    @pytest.mark.parametrize("answer", ["3 anos", "2,5", "três"])
    def test_a_number_field_accepts_only_the_number(self, answers_path, answer):
        with pytest.raises(AnswerBookEditError, match="só aceita número"):
            editor_for(answers_path).add("Anos com Excel?", answer, FieldKind.NUMBER)

    def test_a_number_field_accepts_decimals(self, answers_path):
        editor_for(answers_path).add("Anos com Excel?", "2.5", FieldKind.NUMBER)

        assert load(answers_path).answers[-1].answer.pt == "2.5"

    def test_refuses_a_field_that_the_robot_never_fills(self, answers_path):
        with pytest.raises(AnswerBookEditError, match="direto no LinkedIn"):
            editor_for(answers_path).add("Cidade?", "São Paulo", FieldKind.TYPEAHEAD)

    def test_refuses_a_question_without_any_word(self, answers_path):
        with pytest.raises(AnswerBookEditError, match="não foi salva"):
            editor_for(answers_path).add("???", "Sim")

    def test_keeps_ids_unique(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        editor.add("Possui CNH!", "Sim")

        assert [answer.id for answer in load(answers_path).answers][-2:] == ["possui-cnh", "possui-cnh-2"]

    def test_refuses_empty_answers_without_touching_the_file(self, answers_path):
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="Escreva a resposta"):
            editor_for(answers_path).add("Possui CNH?", "   ")

        assert answers_path.read_text(encoding="utf-8") == before
        assert not answers_path.with_suffix(".json.tmp").exists()

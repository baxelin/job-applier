import json

import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.models.answer_book import AnswerBook
from job_applier.models.base import Locale
from job_applier.models.form_field import FieldKind, FormField
from job_applier.web.answer_book_editor import AnswerBookEditError, AnswerBookEditor, AnswerChangedError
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
        editor.add("Possui: CNH?", "Sim")

        assert [answer.id for answer in load(answers_path).answers][-2:] == ["possui-cnh", "possui-cnh-2"]

    def test_answering_again_replaces_the_answer(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        editor.add("Possui CNH!", "Não")

        assert [(answer.id, answer.answer.pt) for answer in load(answers_path).answers[2:]] == [("possui-cnh", "Não")]

    def test_refuses_empty_answers_without_touching_the_file(self, answers_path):
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="Escreva a resposta"):
            editor_for(answers_path).add("Possui CNH?", "   ")

        assert answers_path.read_text(encoding="utf-8") == before
        assert not answers_path.with_suffix(".json.tmp").exists()


def backups(answers_path) -> list:
    return sorted((answers_path.parent / "copias-das-respostas").glob("*.json"))


def saved(answers_path, answer_id: str):
    return next((answer for answer in load(answers_path).answers if answer.id == answer_id), None)


@pytest.fixture
def add_raw(answers_path):
    """Acrescenta ao arquivo uma resposta como outra versão ou a própria pessoa escreveria."""

    def run(answer_id: str, pattern: str, answer: dict) -> None:
        data = json.loads(answers_path.read_text(encoding="utf-8"))
        data["answers"].append({"id": answer_id, "patterns": [pattern], "answer": answer})
        answers_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    return run


class TestEditing:
    def test_a_panel_answer_changes_in_both_languages(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        version = saved(answers_path, "possui-cnh").version

        editor.edit("possui-cnh", version, "Não")

        assert saved(answers_path, "possui-cnh").answer.model_dump() == {"pt": "Não", "en": "Não"}
        assert saved(answers_path, "possui-cnh").patterns == ["possui cnh"]

    def test_a_panel_answer_of_version_0_1_0_gains_the_english(self, answers_path, add_raw):
        """Aquela versão gravava só o português, o que impede quem aceita vagas em inglês de rodar."""
        add_raw("possui-cnh", "possui cnh", {"pt": "Sim"})

        editor_for(answers_path).edit("possui-cnh", saved(answers_path, "possui-cnh").version, "Não")

        assert saved(answers_path, "possui-cnh").answer.en == "Não"

    def test_a_ready_answer_keeps_each_language_and_its_patterns(self, answers_path):
        editor_for(answers_path).edit("inicio", saved(answers_path, "inicio").version, "Em 30 dias", "In 30 days")

        edited = saved(answers_path, "inicio")
        assert edited.answer.model_dump() == {"pt": "Em 30 dias", "en": "In 30 days"}
        assert edited.patterns == ["start date"]

    def test_a_choice_without_an_english_field_fills_both_languages(self, answers_path, add_raw):
        add_raw("tem-cnh", "tem cnh", {"pt": "Sim", "en": "Yes"})

        editor_for(answers_path).edit("tem-cnh", saved(answers_path, "tem-cnh").version, "No", kind=FieldKind.RADIO)

        assert saved(answers_path, "tem-cnh").answer.model_dump() == {"pt": "No", "en": "No"}

    def test_a_null_answer_can_be_filled(self, answers_path):
        editor_for(answers_path).edit("pcd", saved(answers_path, "pcd").version, "Não", "No")

        assert saved(answers_path, "pcd").answer.pt == "Não"

    def test_the_older_answer_to_the_same_question_goes_away(self, answers_path, add_raw):
        """Numa pergunta maior, que contém esta, a antiga venceria a nova."""
        add_raw("possui-cnh", "possui cnh", {"pt": "Sim", "en": "Sim"})
        add_raw("possui-cnh-2", "possui cnh", {"pt": "Sim", "en": "Sim"})

        editor_for(answers_path).edit("possui-cnh-2", saved(answers_path, "possui-cnh-2").version, "Não")

        assert saved(answers_path, "possui-cnh") is None

    def test_what_was_not_edited_stays_exactly_as_it_was(self, answers_path):
        before = json.loads(answers_path.read_text(encoding="utf-8"))

        editor_for(answers_path).edit("inicio", saved(answers_path, "inicio").version, "Amanhã", "Tomorrow")

        after = json.loads(answers_path.read_text(encoding="utf-8"))
        assert after["answers"][1:] == before["answers"][1:]
        assert (after["salary"], after["skill_years"]) == (before["salary"], before["skill_years"])

    def test_respects_the_field(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Anos com Excel?", "3")
        version = saved(answers_path, "anos-com-excel").version

        with pytest.raises(AnswerBookEditError, match="só aceita número"):
            editor.edit("anos-com-excel", version, "três", kind=FieldKind.NUMBER)
        with pytest.raises(AnswerBookEditError, match="até 2 caracteres"):
            editor.edit("anos-com-excel", version, "três", kind=FieldKind.TEXT, max_length=2)
        with pytest.raises(AnswerBookEditError, match="Escreva a resposta"):
            editor.edit("anos-com-excel", version, " ")

    def test_a_missing_english_text_is_refused_when_english_jobs_are_accepted(self, answers_path):
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="não foi salva"):
            editor_for(answers_path).edit("inicio", saved(answers_path, "inicio").version, "Amanhã", "")

        assert answers_path.read_text(encoding="utf-8") == before and not backups(answers_path)


class TestDeleting:
    def test_removes_every_answer_to_the_question(self, answers_path, add_raw):
        """Sem isso, a resposta antiga voltaria a valer."""
        add_raw("possui-cnh", "possui cnh", {"pt": "Sim", "en": "Sim"})
        add_raw("possui-cnh-2", "possui cnh", {"pt": "Não", "en": "Não"})

        editor_for(answers_path).delete("possui-cnh-2", saved(answers_path, "possui-cnh-2").version)

        assert [answer.id for answer in load(answers_path).answers] == ["inicio", "pcd"]

    @pytest.mark.parametrize("answer_id", ["inicio", "pcd"])
    def test_only_panel_answers_can_be_deleted(self, answers_path, answer_id):
        with pytest.raises(AnswerBookEditError, match="só dá para apagar"):
            editor_for(answers_path).delete(answer_id, saved(answers_path, answer_id).version)

        assert saved(answers_path, answer_id)


class TestConcurrentChanges:
    @pytest.mark.parametrize("change", ["edit", "delete", "add"])
    def test_nothing_is_saved_over_a_change_the_person_did_not_see(self, answers_path, change):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        seen = saved(answers_path, "possui-cnh").version
        editor.edit("possui-cnh", seen, "Não")
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerChangedError):
            if change == "edit":
                editor.edit("possui-cnh", seen, "Talvez")
            elif change == "delete":
                editor.delete("possui-cnh", seen)
            else:
                editor.add("Possui CNH?", "Talvez", version="")

        assert answers_path.read_text(encoding="utf-8") == before

    def test_an_answer_that_is_gone_counts_as_changed(self, answers_path):
        with pytest.raises(AnswerChangedError):
            editor_for(answers_path).edit("sumiu", "x", "Sim")

    def test_a_change_to_another_answer_does_not_get_in_the_way(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        seen = saved(answers_path, "possui-cnh").version
        editor.add("Tem hobby?", "Ler")

        editor.edit("possui-cnh", seen, "Não")

        assert saved(answers_path, "tem-hobby") and saved(answers_path, "possui-cnh").answer.pt == "Não"

    def test_a_file_changed_during_the_check_is_not_overwritten(self, answers_path, monkeypatch):
        changed = answers_path.read_text(encoding="utf-8") + "\n"
        validate = BaseDataLoader.load_with

        def slow(loader, book):
            answers_path.write_text(changed, encoding="utf-8")
            return validate(loader, book)

        monkeypatch.setattr(BaseDataLoader, "load_with", slow)

        with pytest.raises(AnswerChangedError):
            editor_for(answers_path).add("Possui CNH?", "Sim")
        assert answers_path.read_text(encoding="utf-8") == changed


class TestBackups:
    def test_keeps_a_copy_before_editing_or_deleting(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        assert not backups(answers_path)
        first = answers_path.read_text(encoding="utf-8")
        editor.edit("possui-cnh", saved(answers_path, "possui-cnh").version, "Não")
        second = answers_path.read_text(encoding="utf-8")
        editor.delete("possui-cnh", saved(answers_path, "possui-cnh").version)

        assert [copy.read_text(encoding="utf-8") for copy in backups(answers_path)] == [first, second]

    def test_keeps_only_the_newest_and_never_touches_other_files(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "0")
        folder = answers_path.parent / "copias-das-respostas"
        folder.mkdir()
        (folder / "minha-copia.json").write_text("{}", encoding="utf-8")
        for number in range(1, 13):
            editor.edit("possui-cnh", saved(answers_path, "possui-cnh").version, str(number))

        kept = [copy for copy in backups(answers_path) if copy.name != "minha-copia.json"]
        assert len(kept) == 10 and len(backups(answers_path)) == 11
        assert load(kept[-1]).answers[-1].answer.pt == "11"

    def test_without_the_copy_nothing_changes(self, answers_path):
        editor = editor_for(answers_path)
        editor.add("Possui CNH?", "Sim")
        (answers_path.parent / "copias-das-respostas").write_text("não é uma pasta", encoding="utf-8")
        before = answers_path.read_text(encoding="utf-8")

        with pytest.raises(AnswerBookEditError, match="não foi salva"):
            editor.edit("possui-cnh", saved(answers_path, "possui-cnh").version, "Não")
        assert answers_path.read_text(encoding="utf-8") == before

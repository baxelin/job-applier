from job_applier.models.form_field import FieldKind
from job_applier.models.glossary import Glossary
from job_applier.regression.question_corpus import QuestionCorpus
from tests.linkedin.easy_apply_pages import modal, question_input


def corpus(glossary_data, modal_pages=(), databases=()) -> QuestionCorpus:
    return QuestionCorpus(modal_pages, databases, Glossary.model_validate(glossary_data))


class TestQuestionCorpus:
    def test_each_glossary_term_gets_years_and_experience_questions_in_both_languages(self, glossary_data):
        cases = corpus(glossary_data).cases()

        python = [case for case in cases if "Python" in case.field.question]
        assert len(python) == 4
        years = [case.field for case in python if case.field.kind is FieldKind.NUMBER]
        assert {field.question for field in years} == {
            "Quantos anos de experiência você tem com Python?",
            "How many years of experience do you have with Python?",
        }
        yes_no = [case.field for case in python if case.field.kind is FieldKind.RADIO]
        assert {tuple(option.label for option in field.options) for field in yes_no} == {("Sim", "Não"), ("Yes", "No")}

    def test_reads_fields_from_saved_form_pages(self, glossary_data, tmp_path):
        page = tmp_path / "modal" / "123_passo1.html"
        page.parent.mkdir()
        page.write_text(modal(question_input("Qual a sua pretensão salarial?")), encoding="utf-8")

        cases = corpus(glossary_data, modal_pages=[page]).cases()

        assert [case.field.question for case in cases if case.origin == "tela"] == ["Qual a sua pretensão salarial?"]

    def test_unknown_questions_become_text_and_yes_no_fields(self, glossary_data, legacy_database):
        legacy_database.add_questions("Tem CNH?")

        cases = [case for case in corpus(glossary_data, databases=[legacy_database.path]).cases()
                 if case.origin == "desconhecida"]

        assert sorted(case.field.kind for case in cases) == [FieldKind.RADIO, FieldKind.RADIO, FieldKind.TEXT]

    def test_ids_are_unique_and_sorted(self, glossary_data):
        ids = [case.id for case in corpus(glossary_data).cases()]

        assert ids == sorted(set(ids))

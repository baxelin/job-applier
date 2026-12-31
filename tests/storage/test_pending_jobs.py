import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.answering.form_answerer import FormAnswerer
from job_applier.answering.question_key import QuestionKey
from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind, FieldOption, FormField
from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.storage.blocking_question_repository import SqliteBlockingQuestionRepository
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.pending_jobs import PendingJobs
from job_applier.storage.pending_question_notes import PendingQuestionNotes
from job_applier.storage.report_refresher import ReportRefresher
from tests.factories import text_field, tracker_for
from tests.storage.conftest import application

NOW = datetime(2026, 12, 30, 10, 0)
PENDING = ApplicationStatus.UNKNOWN_QUESTION_PENDING
SALARY = "Qual a sua pretensão salarial?"


def choice(question: str, *labels: str) -> FormField:
    options = tuple(FieldOption(label=label, control=label) for label in labels)
    return FormField(kind=FieldKind.RADIO, question=question, options=options)


@pytest.fixture
def save(applications):
    def run(key: str = "1", **changes):
        values = {"job_key": key, "company": key, "apply_type": "candidatura_simplificada", **changes}
        return applications.save(application(**values))

    return run


@pytest.fixture
def block(tmp_path):
    def run(job, *fields, at: datetime = NOW) -> None:
        tracker_for(tmp_path, now=lambda: at).record_unknown_questions(job, fields)

    return run


@pytest.fixture
def block_in_old_version(applications, questions):
    """O que a v0.1.0 grava: a pergunta (com tipo e opções) e a observação, sem a ligação nem o limite."""

    def run(job, *fields, with_kind: bool = True, at: datetime = NOW) -> None:
        for field in fields:
            labels = [option.label for option in field.options] if with_kind else []
            questions.register(field.question, job.id, at, field.kind if with_kind else None, labels)
        notes = "Sem resposta para: " + " | ".join(field.question for field in fields)
        applications.update_status(job.job_key, PENDING, notes, at)

    return run


@pytest.fixture
def ready(applications, database, example_base_data):
    """As vagas que podem ser tentadas de novo, com respostas dadas à pergunta inteira."""

    def run(**answers: str) -> list[str]:
        data = example_base_data
        book = data.answer_book.model_dump(mode="json")
        for number, (question, text) in enumerate(answers.items()):
            text = {"pt": text, "en": text}
            book["answers"].append({"id": f"direta-{number}", "patterns": [question.casefold().rstrip("?")], "answer": text})
        answerer = FormAnswerer(AnswerBook.model_validate(book), data.resume, data.glossary)
        jobs = PendingJobs(SqliteBlockingQuestionRepository(database), lambda: answerer)
        return sorted(job.job_key for job in jobs.with_answers_checked(applications.list_all()) if job.can_be_retried)

    return run


class TestReadiness:
    def test_needs_an_answer_for_every_question(self, save, block, ready):
        block(save(), text_field("Por que nós?"), text_field("Qual o seu hobby?"))

        assert ready() == ready(**{"Por que nós?": "Produto"}) == []
        assert ready(**{"Por que nós?": "Produto", "Qual o seu hobby?": "Ler"}) == ["1"]

    def test_a_question_that_blocks_two_jobs_releases_both(self, save, block, ready):
        block(save("1"), text_field("Por que nós?"))
        block(save("2"), text_field("por que  NÓS?"), at=NOW + timedelta(minutes=5))

        assert ready(**{"Por que nós?": "Produto"}) == ["1", "2"]

    def test_the_answer_must_fit_the_field(self, save, block, ready):
        field = FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=5)
        block(save(), field)

        assert ready(**{"Por que nós?": "Produto"}) == []
        assert ready(**{"Por que nós?": "Time"}) == ["1"]

    def test_the_answer_must_be_one_of_the_options(self, save, block, ready):
        block(save(), choice("Tem hobby?", "Yes", "No"))

        assert ready(**{"Tem hobby?": "Talvez"}) == []
        assert ready(**{"Tem hobby?": "Yes"}) == ["1"]

    def test_a_search_field_never_has_an_answer(self, save, block, ready):
        block(save(), FormField(kind=FieldKind.TYPEAHEAD, question="Cidade?"))

        assert ready(**{"Cidade?": "São Paulo"}) == []

    def test_the_answer_depends_on_the_job(self, save, block, ready):
        """Pretensão em reais só vale para vaga no Brasil; no exterior a moeda não foi definida."""
        block(save("brasil", locale="en", location="Brasil"), text_field(SALARY))
        block(save("exterior", locale="en", location="Lisbon, Portugal"), text_field(SALARY))

        assert ready() == ["brasil"]

    def test_only_the_last_attempt_counts(self, save, block, ready):
        job = save()
        block(job, text_field("Por que nós?"))
        block(job, text_field("Qual o seu hobby?"), at=NOW + timedelta(days=1))

        assert ready(**{"Por que nós?": "Produto"}) == []
        assert ready(**{"Qual o seu hobby?": "Ler"}) == ["1"]

    def test_a_job_without_a_resume_is_in_no_queue(self, save, block, ready):
        block(save(resume_path=None), text_field(SALARY))

        assert ready() == []

    def test_an_attempt_that_did_not_load_keeps_the_questions(self, save, block, ready, applications, tmp_path):
        block(save(), text_field("Por que nós?"))
        [job] = applications.list_all()
        tracker_for(tmp_path).record_attempt(job, "A página não carregou.")

        assert ready(**{"Por que nós?": "Produto"}) == ["1"]

    def test_undoing_a_marking_brings_the_questions_back(self, save, block, ready, applications, database):
        block(save(), text_field("Por que nós?"))
        report = ReportRefresher(lambda: None, is_busy=lambda: False)
        marker = JobMarker(SqliteJobMarkingRepository(database), applications, report, is_busy=lambda: False)
        [job] = applications.list_all()
        marker.mark(str(job.id), job.version, MarkingAction.DISCARDED)
        discarded = ready(**{"Por que nós?": "Produto"})
        [job] = applications.list_all()
        marker.undo(str(job.id), job.version)

        assert discarded == []
        assert ready(**{"Por que nós?": "Produto"}) == ["1"]

    def test_without_valid_answers_every_job_waits(self, save, block, applications, database):
        block(save(), text_field(SALARY))

        def missing():
            raise DataFileNotFoundError("personal/respostas.json")

        jobs = PendingJobs(SqliteBlockingQuestionRepository(database), missing)
        assert [job.can_be_retried for job in jobs.with_answers_checked(applications.list_all())] == [False]


class TestOldPendingJobs:
    def test_reads_the_questions_from_the_notes(self, save, block_in_old_version, ready):
        block_in_old_version(save(), text_field("Por que nós?"), choice("Tem hobby?", "Yes", "No"))

        assert ready(**{"Por que nós?": "Produto"}) == []
        assert ready(**{"Por que nós?": "Produto", "Tem hobby?": "Yes"}) == ["1"]
        assert ready(**{"Por que nós?": "Produto", "Tem hobby?": "Talvez"}) == []

    def test_a_general_rule_is_not_enough_when_the_limit_is_unknown(self, save, block_in_old_version, ready):
        """A resposta geral já existia quando a vaga travou: o campo pode ter recusado o tamanho dela."""
        block_in_old_version(save(), text_field(SALARY))

        assert ready() == []
        assert ready(**{SALARY: "2400"}) == ["1"]

    def test_without_the_kind_only_the_answer_to_the_whole_question_counts(self, save, block_in_old_version, ready):
        block_in_old_version(save(), choice("Tem experiência com Python?", "Yes", "No"), with_kind=False)

        assert ready() == []
        assert ready(**{"Tem experiência com Python?": "Sim"}) == ["1"]

    def test_a_retry_that_blocks_again_records_the_whole_field(self, save, block_in_old_version, block, ready):
        job, answer = save(), {"Por que nós?": "Um texto comprido"}
        block_in_old_version(job, text_field("Por que nós?"))
        before = ready(**answer)
        field = FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=5)
        block(job, field, at=NOW + timedelta(hours=1))

        assert (before, ready(**answer)) == (["1"], [])

    def test_an_attempt_of_the_old_version_wins_over_the_older_link(self, save, block, block_in_old_version, ready):
        job = save()
        block(job, text_field("Por que nós?"))
        block_in_old_version(job, text_field("Qual o seu hobby?"), at=NOW + timedelta(days=1))

        assert ready(**{"Por que nós?": "Produto"}) == []
        assert ready(**{"Qual o seu hobby?": "Ler"}) == ["1"]

    @pytest.mark.parametrize("notes", [None, "Outra observação", "Sem resposta para: Pergunta que o banco não tem"])
    def test_waits_when_the_questions_are_unknown(self, save, applications, ready, notes):
        save()
        applications.update_status("1", PENDING, notes, NOW)

        assert ready() == []

    def test_a_question_with_the_separator_is_read_only_from_the_link(self, save, block, block_in_old_version, ready):
        question = "Prefere React | Vue?"
        block(save("nova"), text_field(question))
        block_in_old_version(save("antiga"), text_field(question))

        assert ready(**{question: "React"}) == ["nova"]

    def test_notes_round_trip(self):
        notes = f"{PendingQuestionNotes.write(['A?', 'B?'])} {PendingQuestionNotes.ATTEMPT_LABEL} 30/12: caiu"

        assert PendingQuestionNotes.read(notes) == ["A?", "B?"]


class TestOpenQuestions:
    def test_a_question_stays_open_while_it_blocks_any_job(
        self, save, block, applications, questions, pending_jobs
    ):
        first, second = save("1"), save("2")
        block(first, FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=30))
        block(second, FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=20), at=NOW + timedelta(hours=1))

        def opened() -> list[tuple[str, int | None]]:
            listed = pending_jobs.question_progress(questions.list_all(), applications.list_all()).waiting
            return [(question.question, question.max_length) for question in listed]

        both = opened()
        applications.mark_applied("2", "enviada", NOW)
        only_first = opened()
        applications.mark_applied("1", "enviada", NOW)

        assert (both, only_first, opened()) == ([("Por que nós?", 20)], [("Por que nós?", 30)], [])


class TestAnsweredQuestions:
    """A pergunta só sai da lista de espera quando a resposta serve para todas as vagas que ela trava."""

    @pytest.fixture
    def progress(self, applications, questions, database, example_base_data):
        def run(**answers: str):
            data = example_base_data
            given = [DirectAnswer.create(question, text, set()) for question, text in answers.items()]
            book = data.answer_book.model_copy(update={"answers": [*data.answer_book.answers, *given]})
            answerer = FormAnswerer(book, data.resume, data.glossary)
            jobs = PendingJobs(SqliteBlockingQuestionRepository(database), lambda: answerer)
            return jobs.question_progress(questions.list_all(), jobs.with_answers_checked(applications.list_all()))

        return run

    def test_an_answered_question_waits_for_the_retry_and_not_for_the_person(self, save, block, progress):
        block(save(), text_field("Por que nós?"), text_field("Qual o seu hobby?"))

        found = progress(**{"Por que nós?": "Produto"})

        assert [question.question for question in found.waiting] == ["Qual o seu hobby?"]
        [answered] = found.answered
        assert (answered.question, answered.reply, answered.answer_id) == ("Por que nós?", "Produto", "por-que-nos")
        assert answered.answer_version

    def test_an_answer_that_does_not_fit_one_job_keeps_the_question_waiting(self, save, block, progress):
        block(save("Folga"), FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=30))
        block(save("Curta"), FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=5))

        found = progress(**{"Por que nós?": "Produto"})

        assert found.answered == ()
        [waiting] = found.waiting
        assert waiting.reply == "Produto"
        [misfit] = waiting.misfits
        assert "Curta" in misfit and "até 5 caracteres" in misfit and "tem 7" in misfit

    @pytest.mark.parametrize(
        ("field", "reason"),
        [
            (FormField(kind=FieldKind.NUMBER, question="Por que nós?"), "só aceita número"),
            (choice("Por que nós?", "Yes", "No"), "opções"),
        ],
    )
    def test_explains_why_the_answer_does_not_fit(self, save, block, progress, field, reason):
        block(save(), field)

        assert reason in progress(**{"Por que nós?": "Produto"}).waiting[0].misfits[0]

    def test_a_general_rule_also_answers(self, save, block, progress):
        block(save(), text_field(SALARY))

        [answered] = progress().answered
        assert (answered.reply, answered.answer_id) == ("3500", None)

    def test_a_search_field_always_waits(self, save, block, progress):
        block(save(), FormField(kind=FieldKind.TYPEAHEAD, question="Cidade?"))

        assert [question.question for question in progress(**{"Cidade?": "São Paulo"}).waiting] == ["Cidade?"]

    def test_every_waiting_job_has_a_question_on_the_list(
        self, save, block, block_in_old_version, progress, applications, database, ready
    ):
        answers = {"Por que nós?": "Produto", "Qual o seu hobby?": "Ler"}
        block(save("pronta"), text_field("Por que nós?"))
        block(save("curta"), FormField(kind=FieldKind.TEXT, question="Por que nós?", max_length=5))
        block(save("mista"), text_field("Qual o seu hobby?"), text_field("Outra?"))
        block_in_old_version(save("antiga"), text_field(SALARY))

        waiting = {QuestionKey.of(question.question) for question in progress(**answers).waiting}
        blocking = SqliteBlockingQuestionRepository(database).of_pending(applications.list_all())
        released = ready(**answers)

        assert released == ["pronta"]
        for job in applications.list_all():
            has_waiting = any(QuestionKey.of(item.question) in waiting for item in blocking[job.id])
            assert has_waiting or job.job_key in released

    def test_an_old_record_that_cannot_be_checked_explains_itself(self, save, block_in_old_version, progress):
        question = "Prefere React | Vue?"
        block_in_old_version(save("Antiga"), text_field(question))

        [waiting] = progress(**{question: "React"}).waiting

        assert waiting.reply == "React" and "não dá para conferir" in waiting.misfits[0]

    def test_an_unreadable_answer_book_keeps_everything_waiting(self, save, block, applications, questions, database):
        block(save(), text_field(SALARY))

        def missing():
            raise DataFileNotFoundError("personal/respostas.json")

        jobs = PendingJobs(SqliteBlockingQuestionRepository(database), missing)
        found = jobs.question_progress(questions.list_all(), applications.list_all())
        assert (len(found.waiting), found.answered) == (1, ())


def test_the_table_of_the_vacancies_did_not_gain_columns(database, applications):
    """A v0.1.0 recusa coluna desconhecida em job_applications."""
    applications.list_all()
    with closing(sqlite3.connect(database._path)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(job_applications)")}

    assert "can_be_retried" not in columns and len(columns) == 23

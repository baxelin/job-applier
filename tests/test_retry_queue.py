import shutil
from datetime import datetime

import pytest

from job_applier.cli import CommandLine
from job_applier.config.base_data_loader import BaseDataLoader, BaseDataPaths
from job_applier.models.form_field import FieldKind, FormField
from job_applier.models.job_application import ApplicationStatus
from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.web.answer_book_editor import AnswerBookEditor
from tests.conftest import PROJECT_ROOT
from tests.factories import database_for, text_field, tracker_for
from tests.storage.conftest import application

NOW = datetime(2026, 12, 30, 10, 0)
PENDING = ApplicationStatus.UNKNOWN_QUESTION_PENDING
QUESTION = "Por que você quer trabalhar aqui?"
INHIRE = {"apply_type": "site_externo", "external_apply_url": "https://exemplo.inhire.app/vagas/1/dev"}


@pytest.fixture
def root(tmp_path):
    """Pasta de uma pessoa fictícia, com os dados de exemplo e a configuração versionada."""
    shutil.copytree(PROJECT_ROOT / "config", tmp_path / "config")
    (tmp_path / "personal").mkdir()
    for name in ("cv_base", "respostas"):
        shutil.copy(PROJECT_ROOT / "personal" / f"{name}.example.json", tmp_path / "personal" / f"{name}.json")
    return tmp_path


@pytest.fixture
def loader(root) -> BaseDataLoader:
    return BaseDataLoader(BaseDataPaths.from_project_root(root))


@pytest.fixture
def save(root):
    applications = SqliteApplicationRepository(database_for(root))

    def run(key: str, status=ApplicationStatus.CV_GENERATED, asked: tuple[FormField, ...] = (), **changes):
        """Uma vaga na situação pedida; com asked, ela travou antes nessas perguntas."""
        values = {"job_key": key, "url": f"https://www.linkedin.com/jobs/view/{key}/", "company": key,
                  "apply_type": "candidatura_simplificada", **changes}
        job = applications.save(application(**values))
        if asked:
            tracker_for(root, now=lambda: NOW).record_unknown_questions(job, asked)
        if status is not ApplicationStatus.CV_GENERATED and not (asked and status is PENDING):
            applications.update_status(key, status, None, NOW)
        return job

    return run


@pytest.fixture
def answer(root, loader):
    def run(question: str = QUESTION, text: str = "Gosto do produto") -> None:
        AnswerBookEditor(root / "personal" / "respostas.json", loader).add(question, text)

    return run


@pytest.fixture
def queue(root, loader):
    """As vagas que o comando abriria, na ordem, lidas pelo mesmo caminho do programa."""

    def run(*arguments: str) -> list[str]:
        line = CommandLine(project_root=root)
        parsed = line._parser().parse_args(arguments)
        command = {
            "aplicar": lambda: line._submission_command(parsed.max_jobs, parsed.retry),
            "ensaiar": lambda: line._rehearsal_command(parsed.max_jobs, parsed.retry),
            "inhire": lambda: line._inhire_command(parsed.max_jobs, parsed.rehearsal, parsed.retry),
        }[parsed.command]()
        return [job.job_key for job in command._scanner_factory(loader.load(), object())._jobs()]

    return run


NEVER_SENT = [
    ApplicationStatus.MANUAL_APPLICATION_PENDING,
    ApplicationStatus.SUBMISSION_STARTED,
    ApplicationStatus.APPLIED,
    ApplicationStatus.SKIPPED,
    ApplicationStatus.FAILED,
]


class TestSubmissionQueue:
    @pytest.mark.parametrize("option", ["--repetir-pendentes", "--repetir-todas"])
    @pytest.mark.parametrize("status", NEVER_SENT)
    def test_no_other_situation_enters_even_with_every_question_answered(self, save, answer, queue, status, option):
        """Descartada pela pessoa também é "ignorada" no banco."""
        save("vaga", status, asked=(text_field(QUESTION),))
        answer()

        assert queue("aplicar", option) == []

    def test_every_status_was_considered(self):
        sendable = {ApplicationStatus.CV_GENERATED, ApplicationStatus.REHEARSED, PENDING}
        assert {*NEVER_SENT, *sendable} == set(ApplicationStatus)

    def test_retries_only_the_jobs_whose_questions_have_an_answer(self, save, answer, queue):
        save("nova", fit_percentage=10)
        save("ensaiada", ApplicationStatus.REHEARSED, fit_percentage=5)
        save("respondida", PENDING, asked=(text_field(QUESTION),))
        save("meio-respondida", PENDING, asked=(text_field(QUESTION), text_field("Outra pergunta sem resposta?")))
        save("sem-saber", PENDING)
        answer()

        assert queue("aplicar") == ["ensaiada", "nova"]
        assert queue("aplicar", "--repetir-pendentes") == ["ensaiada", "nova", "respondida"]
        assert set(queue("aplicar", "--repetir-todas")[2:]) == {"respondida", "meio-respondida", "sem-saber"}

    def test_deleting_the_answer_takes_the_job_out_of_the_queue(self, root, loader, save, answer, queue):
        for status in NEVER_SENT:
            save(status.value, status, asked=(text_field(QUESTION),))
        save("respondida", PENDING, asked=(text_field(QUESTION),))
        answer()
        editor = AnswerBookEditor(root / "personal" / "respostas.json", loader)
        given = editor.read().answers[-1]
        editor.edit(given.id, given.version, "Outro motivo")
        edited = queue("aplicar", "--repetir-pendentes")
        given = editor.read().answers[-1]

        editor.delete(given.id, given.version)

        assert (edited, queue("aplicar", "--repetir-pendentes")) == (["respondida"], [])

    def test_the_limit_counts_only_the_jobs_that_will_open(self, save, answer, queue):
        save("travada", PENDING, asked=(text_field("Outra pergunta sem resposta?"),), fit_percentage=99)
        save("respondida", PENDING, asked=(text_field(QUESTION),), fit_percentage=10)
        answer()

        assert queue("aplicar", "--repetir-pendentes", "--max-vagas", "1") == ["respondida"]
        assert queue("ensaiar", "--repetir-pendentes", "--max-vagas", "1") == ["respondida"]


class TestRehearsalQueue:
    def test_keeps_the_failed_jobs_and_leaves_out_the_ones_still_waiting(self, save, answer, queue):
        save("travada", PENDING, asked=(text_field("Outra pergunta sem resposta?"),))
        save("respondida", PENDING, asked=(text_field(QUESTION),))
        save("erro", ApplicationStatus.FAILED)
        for status in (ApplicationStatus.SUBMISSION_STARTED, ApplicationStatus.APPLIED, ApplicationStatus.SKIPPED):
            save(status.value, status)
        answer()

        assert queue("ensaiar") == []
        assert set(queue("ensaiar", "--repetir-pendentes")) == {"respondida", "erro"}
        assert set(queue("ensaiar", "--repetir-todas")) == {"travada", "respondida", "erro"}


class TestInHireQueue:
    def test_a_blocked_job_comes_back_only_with_an_answer(self, save, answer, queue):
        save("nova", ApplicationStatus.MANUAL_APPLICATION_PENDING, **INHIRE)
        contract = FormField(kind=FieldKind.TEXT, question="Outra pergunta sem resposta?")
        save("travada", PENDING, asked=(contract,), **INHIRE)
        save("respondida", PENDING, asked=(text_field(QUESTION),), **INHIRE)
        answer()

        assert queue("inhire", "--max-vagas", "5") == ["nova", "respondida"]
        assert set(queue("inhire", "--max-vagas", "5", "--repetir-todas")) == {"nova", "travada", "respondida"}
        assert queue("aplicar", "--repetir-todas") == []

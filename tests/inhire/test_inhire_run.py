from datetime import datetime
from pathlib import Path

import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.inhire.form_parser import InHireFormParser
from job_applier.inhire.inhire_browser import InHireFormError, SubmissionState
from job_applier.inhire.inhire_run import InHireAssistance, InHireRehearsal
from job_applier.linkedin.browser_window import BrowserClosedError, PageLoadError
from job_applier.linkedin.pacer import Pacer
from job_applier.linkedin.page_snapshot import PageSnapshot
from job_applier.models.answer_book import AnswerBook
from job_applier.models.job_application import ApplicationStatus, JobApplication, ScanStatus
from job_applier.models.job_posting import ApplyType
from job_applier.resume.resume_upload_file import ResumeUploadFileLoader
from job_applier.storage.application_repository import SqliteApplicationRepository
from job_applier.storage.unknown_question_repository import SqliteUnknownQuestionRepository
from tests.factories import database_for, tracker_for
from tests.inhire import pages

NOW = datetime(2026, 12, 30, 10, 0)


class FakeInHireBrowser:
    """Página em memória. states são as leituras do site enquanto a pessoa age; uma exceção é lançada."""

    def __init__(self, html: str = "", states=(SubmissionState.SENT,), load_fails=False, rejects=(), on_wait=None):
        self.html = html
        self.states = list(states)
        self.load_fails = load_fails
        self.rejects = rejects
        self.on_wait = on_wait or (lambda: None)
        self.opened: list[str] = []
        self.filled: dict[str, str] = {}

    def open_job(self, url: str) -> PageSnapshot:
        self.opened.append(url)
        if self.load_fails:
            raise PageLoadError(url, 2)
        return PageSnapshot(url=url, html=self.html, text="Confirme que você é humano" if "humano" in self.html else "Vaga")

    def read_form(self):
        fields = InHireFormParser().parse(self.html)
        if not fields:
            raise InHireFormError("A página não mostrou o formulário de candidatura.")
        return fields

    def fill(self, item, answer) -> bool:
        if item.name in self.rejects:
            return False
        self.filled[item.name] = answer.text
        return True

    def submission_state(self) -> SubmissionState:
        self.on_wait()
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return state

    def save_screenshot(self, path: Path) -> None:
        path.write_bytes(b"png")

    def save_snapshot(self, name: str) -> Path:
        return Path(f"{name}.html")

    def ensure_open(self) -> None:
        pass


@pytest.fixture
def applications(tmp_path):
    return SqliteApplicationRepository(database_for(tmp_path))


@pytest.fixture
def save_job(applications, tmp_path):
    def build(key: str = "1", fit: int = 50, **changes) -> JobApplication:
        resume = tmp_path / "data" / "cvs" / f"{key}.pdf"
        resume.parent.mkdir(parents=True, exist_ok=True)
        resume.write_bytes(b"%PDF-falso")
        values = {
            "job_key": key, "company": f"Empresa {key}", "title": "Desenvolvedor Júnior", "locale": "pt", "focus": "dev",
            "location": "São Paulo, SP", "url": f"https://www.linkedin.com/jobs/view/{key}/", "is_unwanted_role": False,
            "fit_percentage": fit, "resume_path": f"data/cvs/{key}.pdf", "apply_type": ApplyType.EXTERNAL,
            "external_apply_url": f"https://exemplo.inhire.app/vagas/{key}/dev", "created_at": NOW, "updated_at": NOW,
            "status": ApplicationStatus.MANUAL_APPLICATION_PENDING,
        }
        return applications.save(JobApplication(**{**values, **changes}))

    return build


@pytest.fixture
def make_run(example_base_data, applications, tmp_path):
    def build(browser, kind=InHireAssistance, **options):
        data = example_base_data
        return kind(
            browser=browser,
            answerer=FormAnswerer(data.answer_book, data.resume, data.glossary),
            contact=data.resume.contact,
            resumes=ResumeUploadFileLoader(tmp_path, data.resume.contact, generator=None),
            tracker=tracker_for(tmp_path, now=lambda: NOW),
            applications=applications,
            pacer=Pacer(data.settings, sleep=lambda seconds: None),
            evidence_dir=tmp_path / "data" / "evidencias",
            max_consecutive_failures=3,
            now=lambda: NOW,
            sleep=lambda seconds: None,
            **options,
        )

    return build


def job(applications, key="1"):
    return next(item for item in applications.list_all() if item.job_key == key)


def evidence_text(tmp_path) -> str:
    [answers] = (tmp_path / "data" / "evidencias").glob("*/respostas.txt")
    return answers.read_text(encoding="utf-8")


FULL = pages.job_page(pages.BASIC, pages.CPF, pages.salary(), pages.RESUME, pages.REFERRAL)


class TestInHireAssistance:
    def test_fills_safe_fields_and_records_the_application_the_person_sent(
        self, make_run, save_job, applications, tmp_path
    ):
        save_job()
        browser = FakeInHireBrowser(FULL, [SubmissionState.WAITING, SubmissionState.SENT])

        result = make_run(browser).run()

        assert browser.opened == ["https://exemplo.inhire.app/vagas/1/dev"]
        assert browser.filled == {
            "name": "Maria Exemplo",
            "email": "maria.exemplo@example.com",
            "phone": "+5511900000000",
            "linkedinUsername": "https://www.linkedin.com/in/maria-exemplo",
            "salaryExpectation": "3500",
        }
        assert job(applications).status is ApplicationStatus.APPLIED
        assert job(applications).applied_at == NOW
        assert (result.status, result.jobs_recorded) == (ScanStatus.COMPLETED, 1)

    def test_tells_the_person_what_is_left_and_which_file_to_attach(self, make_run, save_job, caplog, tmp_path):
        save_job()

        with caplog.at_level("INFO"):
            make_run(FakeInHireBrowser(FULL)).run()

        [resume] = (tmp_path / "data" / "evidencias").glob("*/Curriculo_Maria_Exemplo.pdf")
        assert resume.read_bytes() == b"%PDF-falso"
        assert "AGORA É COM VOCÊ" in caplog.text
        assert "CPF" in caplog.text and str(resume) in caplog.text

    def test_submission_is_recorded_before_the_person_can_send(self, make_run, save_job, applications):
        save_job()
        seen = []
        browser = FakeInHireBrowser(FULL, on_wait=lambda: seen.append(job(applications).status))

        make_run(browser).run()

        assert seen == [ApplicationStatus.SUBMISSION_STARTED]

    def test_window_closed_without_confirmation_leaves_every_queue(self, make_run, save_job, applications):
        save_job("1", fit=90)
        save_job("2", fit=10)
        browser = FakeInHireBrowser(FULL, [SubmissionState.WAITING, BrowserClosedError()])

        result = make_run(browser).run()

        assert job(applications).status is ApplicationStatus.SUBMISSION_STARTED
        assert "InHire" in job(applications).notes and "LinkedIn" not in job(applications).notes
        assert result.status is ScanStatus.STOPPED
        assert [item.job_key for item in applications.list_ready_for_inhire()] == ["2"]
        assert applications.list_ready_for_submission(retry_pending=True) == []

    def test_stops_waiting_after_the_time_limit(self, make_run, save_job, applications):
        save_job()

        result = make_run(FakeInHireBrowser(FULL, [SubmissionState.WAITING]), wait_seconds=5).run()

        assert result.status is ScanStatus.STOPPED
        assert job(applications).status is ApplicationStatus.SUBMISSION_STARTED

    def test_previous_application_is_recorded_without_counting_as_sent_today(self, make_run, save_job, applications):
        save_job()

        make_run(FakeInHireBrowser(FULL, [SubmissionState.ALREADY_APPLIED])).run()

        assert job(applications).status is ApplicationStatus.APPLIED
        assert job(applications).applied_at is None

    def test_unknown_question_leaves_the_job_pending_with_nothing_filled(
        self, make_run, save_job, applications, tmp_path
    ):
        save_job()
        browser = FakeInHireBrowser(pages.job_page(pages.BASIC, pages.CONTRACT_TYPE, pages.CPF))

        make_run(browser).run()

        [question] = SqliteUnknownQuestionRepository(database_for(tmp_path)).list_all()
        assert (question.question, question.options) == ("Tipo de contrato", ("CLT", "PJ"))
        assert job(applications).status is ApplicationStatus.UNKNOWN_QUESTION_PENDING
        assert browser.filled == {}

    def test_job_pending_on_a_question_comes_back_after_the_new_ones(self, make_run, save_job, applications):
        save_job("1", fit=90, status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        save_job("2", fit=10)

        assert [item.job_key for item in applications.list_ready_for_inhire()] == ["2", "1"]

    def test_field_that_did_not_keep_the_value_is_left_to_the_person(self, make_run, save_job, caplog):
        save_job()

        with caplog.at_level("INFO"):
            make_run(FakeInHireBrowser(FULL, rejects=("salaryExpectation",))).run()

        assert "Pretensão salarial" in caplog.text.partition("AGORA É COM VOCÊ")[2]

    def test_page_that_does_not_load_keeps_the_job_in_the_queue(self, make_run, save_job, applications):
        save_job()

        make_run(FakeInHireBrowser(load_fails=True)).run()

        assert job(applications).status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert "não carregou" in job(applications).notes

    def test_page_without_the_form_keeps_the_job_with_the_person(self, make_run, save_job, applications):
        save_job()

        make_run(FakeInHireBrowser(pages.CLOSED_PAGE)).run()

        assert job(applications).status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert "formulário" in job(applications).notes

    def test_captcha_page_stops_the_whole_run(self, make_run, save_job, applications):
        save_job("1")
        save_job("2")
        browser = FakeInHireBrowser(pages.CAPTCHA_PAGE)

        result = make_run(browser).run()

        assert len(browser.opened) == 1
        assert result.status is ScanStatus.STOPPED
        assert job(applications).status is ApplicationStatus.MANUAL_APPLICATION_PENDING

    def test_opens_at_most_the_requested_number_of_jobs(self, make_run, save_job):
        for key in "123":
            save_job(key)
        browser = FakeInHireBrowser(FULL)

        make_run(browser, max_jobs=1).run()

        assert len(browser.opened) == 1

    def test_queue_has_only_external_inhire_jobs_with_a_resume(self, save_job, applications):
        save_job("certa")
        save_job("gupy", external_apply_url="https://exemplo.gupy.io/jobs/1")
        save_job("falsa", external_apply_url="https://inhire.app.exemplo.com/vagas/1")
        save_job("sem-cv", resume_path=None)
        save_job("simples", apply_type=ApplyType.EASY_APPLY)
        for status in (ApplicationStatus.APPLIED, ApplicationStatus.SUBMISSION_STARTED, ApplicationStatus.SKIPPED):
            save_job(status.value, status=status)

        assert [item.job_key for item in applications.list_ready_for_inhire()] == ["certa"]


class TestInHireRehearsal:
    def test_fills_and_stops_without_handing_over_to_the_person(self, make_run, save_job, applications, tmp_path):
        save_job()
        browser = FakeInHireBrowser(FULL, on_wait=lambda: pytest.fail("o ensaio não espera envio"))

        result = make_run(browser, InHireRehearsal).run()

        assert job(applications).status is ApplicationStatus.MANUAL_APPLICATION_PENDING
        assert "nada foi enviado" in evidence_text(tmp_path)
        assert result.status is ScanStatus.COMPLETED

    def test_answered_question_returns_the_job_to_the_manual_queue(self, make_run, save_job, applications):
        save_job(status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)

        make_run(FakeInHireBrowser(FULL), InHireRehearsal).run()

        assert job(applications).status is ApplicationStatus.MANUAL_APPLICATION_PENDING


def test_salary_follows_the_contract_type_answered_in_the_form(make_run, save_job, example_base_data):
    """Com o tipo de contrato na mesma tela, PJ usa o valor de PJ, mesmo que a pergunta do salário não cite o regime."""
    save_job()
    browser = FakeInHireBrowser(pages.job_page(pages.salary(), pages.CONTRACT_TYPE))
    run = make_run(browser)
    data = example_base_data.answer_book.model_dump()
    contract = {"id": "contrato", "patterns": ["Tipo de contrato"], "answer": {"pt": "PJ", "en": "PJ"}}
    book = AnswerBook.model_validate({**data, "answers": [contract]})
    run._answerer = FormAnswerer(book, example_base_data.resume, example_base_data.glossary)

    run.run()

    assert browser.filled == {"salaryExpectation": "5250", "contractType": "PJ"}


class TestMarkedDuringTheRun:
    def test_a_job_marked_before_its_turn_is_not_opened(self, make_run, save_job, applications):
        save_job("1", fit=90)
        save_job("2", fit=10)
        browser = FakeInHireBrowser(
            FULL, on_wait=lambda: applications.update_status("2", ApplicationStatus.SKIPPED, "Marcada", NOW)
        )

        result = make_run(browser).run()

        assert len(browser.opened) == 1
        assert "1 mudaram durante a execução" in result.reason
        assert job(applications, "2").notes == "Marcada"

    def test_a_job_marked_while_the_page_is_filled_is_not_handed_over(self, make_run, save_job, applications):
        save_job()
        browser = FakeInHireBrowser(FULL)
        fill = browser.fill

        def fill_and_mark(item, answer) -> bool:
            applications.update_status("1", ApplicationStatus.SKIPPED, "Marcada", NOW)
            return fill(item, answer)

        browser.fill = fill_and_mark

        make_run(browser).run()

        assert (job(applications).status, job(applications).notes) == (ApplicationStatus.SKIPPED, "Marcada")

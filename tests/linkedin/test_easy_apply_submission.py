from datetime import date, datetime

import pytest
from playwright.sync_api import Error as PlaywrightError

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.linkedin.easy_apply_filler import EasyApplyFiller
from job_applier.linkedin.easy_apply_form import EasyApplyFormError
from job_applier.linkedin.easy_apply_submission import EasyApplySubmission
from job_applier.linkedin.linkedin_browser import ApplicationBrowser
from job_applier.linkedin.pacer import Pacer
from job_applier.matching.location_policy import LocationPolicy
from job_applier.models.job_application import ApplicationStatus, JobApplication, ScanStatus
from job_applier.termination import TerminationRequested
from tests.factories import tracker_for
from tests.linkedin.fake_application_form import FakeApplicationForm
from tests.linkedin.test_easy_apply_rehearsal import (  # noqa: F401 (fixtures)
    NOW,
    REVIEW,
    UNKNOWN_QUESTION,
    FakeApplicationBrowser,
    applications,
    job_key,
    make_loader,
    make_rehearsal,
    raise_keyboard_interrupt,
    save_job,
    status_of,
)

TODAY = date(2026, 10, 30)


@pytest.fixture
def make_submission(example_base_data, applications, tmp_path, make_loader):  # noqa: F811
    def build(
        browser: ApplicationBrowser,
        daily_limit: int | None = 5,
        max_failures: int = 3,
        location_policy: LocationPolicy | None = None,
        retry_pending: bool = False,
        broken_exporter: bool = False,
    ) -> EasyApplySubmission:
        data = example_base_data
        pacer = Pacer(data.settings, sleep=lambda seconds: None)
        return EasyApplySubmission(
            browser,
            EasyApplyFiller(FormAnswerer(data.answer_book, data.resume, data.glossary), pacer),
            make_loader(broken_exporter),
            tracker_for(tmp_path),
            applications,
            pacer,
            tmp_path / "data" / "envios",
            max_failures,
            now=lambda: NOW,
            daily_limit=daily_limit,
            today=lambda: TODAY,
            location_policy=location_policy,
            retry_pending=retry_pending,
        )

    return build


def recorded(applications, job_id: str):  # noqa: F811
    return next(item for item in applications.list_all() if item.job_key == job_key(job_id))


class TestEasyApplySubmission:
    def test_sends_the_application_and_records_when_it_was_sent(
        self, make_submission, save_job, applications, tmp_path  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW])

        result = make_submission(FakeApplicationBrowser({"1": form})).run()

        job = recorded(applications, "1")
        assert form.submitted and form.closed_after_sending and not form.closed
        assert job.status is ApplicationStatus.APPLIED
        assert job.applied_at is not None
        assert (result.status, result.jobs_recorded) == (ScanStatus.COMPLETED, 1)
        assert "1 enviadas" in result.reason
        [evidence] = (tmp_path / "data" / "envios").iterdir()
        assert "Resultado: candidatura enviada" in (evidence / "respostas.txt").read_text(encoding="utf-8")

    def test_rehearsed_jobs_go_first(self, make_submission, save_job, applications):  # noqa: F811
        save_job("1", fit=90)
        save_job("2", fit=10)
        applications.update_status(job_key("2"), ApplicationStatus.REHEARSED, "Ensaio ok", NOW)
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW]), "2": FakeApplicationForm([REVIEW])})

        make_submission(browser).run()

        assert browser.opened_jobs == ["2", "1"]

    def test_stops_at_the_daily_limit(self, make_submission, save_job):  # noqa: F811
        save_job("1", fit=90)
        save_job("2", fit=80)
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW]), "2": FakeApplicationForm([REVIEW])})

        result = make_submission(browser, daily_limit=1).run()

        assert browser.opened_jobs == ["1"]
        assert result.status is ScanStatus.COMPLETED
        assert "Limite diário de envios atingido (1)" in result.reason

    def test_without_a_daily_limit_sends_the_whole_queue(self, make_submission, save_job, applications):  # noqa: F811
        for job_id in ("1", "2", "3"):
            save_job(job_id)
        applications.mark_applied(job_key("3"), "Enviada", datetime(2026, 10, 30, 9, 0))
        browser = FakeApplicationBrowser({job_id: FakeApplicationForm([REVIEW]) for job_id in ("1", "2")})

        result = make_submission(browser, daily_limit=None).run()

        assert sorted(browser.opened_jobs) == ["1", "2"]
        assert "2 enviadas" in result.reason

    def test_daily_limit_counts_what_was_sent_earlier_today(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        save_job("1")
        save_job("2")
        applications.mark_applied(job_key("1"), "Enviada", datetime(2026, 10, 30, 9, 0))
        browser = FakeApplicationBrowser({"2": FakeApplicationForm([REVIEW])})

        make_submission(browser, daily_limit=1).run()

        assert browser.opened_jobs == []

    def test_unknown_question_is_not_sent(self, make_submission, save_job, applications):  # noqa: F811
        save_job("1")
        form = FakeApplicationForm([UNKNOWN_QUESTION])

        make_submission(FakeApplicationBrowser({"1": form})).run()

        assert not form.submitted and form.closed
        assert status_of(applications, "1") is ApplicationStatus.UNKNOWN_QUESTION_PENDING

    def test_unconfirmed_submission_stops_everything_for_a_manual_check(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        save_job("1", fit=90)
        save_job("2", fit=80)
        browser = FakeApplicationBrowser(
            {"1": FakeApplicationForm([REVIEW], submission="unconfirmed"), "2": FakeApplicationForm([REVIEW])}
        )

        result = make_submission(browser).run()

        assert result.status is ScanStatus.STOPPED
        assert "não mostrou a confirmação" in result.reason
        assert browser.opened_jobs == ["1"]
        assert browser.snapshots == ["envio-1"]
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED
        assert "envio-1.html" in recorded(applications, "1").notes

    def test_failed_click_discards_the_form_and_goes_on(self, make_submission, save_job, applications):  # noqa: F811
        save_job("1", fit=90)
        save_job("2", fit=80)
        failing = FakeApplicationForm([REVIEW], submission="error")
        browser = FakeApplicationBrowser({"1": failing, "2": FakeApplicationForm([REVIEW])})

        make_submission(browser).run()

        assert failing.closed and not failing.submitted
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED
        assert status_of(applications, "2") is ApplicationStatus.APPLIED

    def test_refused_click_is_a_common_error_because_nothing_was_sent(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW], submission="refused")

        make_submission(FakeApplicationBrowser({"1": form})).run()

        assert form.closed and not form.submitted
        assert status_of(applications, "1") is ApplicationStatus.FAILED

    def test_queued_job_outside_the_accepted_cities_is_skipped_unless_remote(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        save_job("1", location="Rio de Janeiro e Região")
        form = FakeApplicationForm([REVIEW])

        result = make_submission(
            FakeApplicationBrowser({"1": form}), location_policy=LocationPolicy(["São Paulo"])
        ).run()

        assert not form.submitted
        assert status_of(applications, "1") is ApplicationStatus.SKIPPED
        assert "1 fora do local aceito" in result.reason

    def test_already_sent_jobs_are_not_opened_again(self, make_submission, save_job):  # noqa: F811
        save_job("1")
        make_submission(FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW])})).run()
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW])})

        make_submission(browser).run()

        assert browser.opened_jobs == []


class TestMarkedDuringTheRun:
    """O painel e o robô podem estar em ambientes que não se enxergam (Windows e Docker)."""

    def test_a_job_marked_before_its_turn_is_not_opened(self, make_submission, save_job, applications):  # noqa: F811
        save_job("1", fit=90)
        save_job("2", fit=80)

        def mark_the_second() -> None:
            applications.update_status(job_key("2"), ApplicationStatus.SKIPPED, "Marcada", NOW)

        browser = FakeApplicationBrowser(
            {"1": FakeApplicationForm([REVIEW], after_click=mark_the_second), "2": FakeApplicationForm([REVIEW])}
        )

        result = make_submission(browser).run()

        assert browser.opened_jobs == ["1"]
        assert "1 mudaram durante a execução" in result.reason
        assert recorded(applications, "2").notes == "Marcada"

    def test_a_job_marked_while_the_form_is_filled_is_not_sent(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW])
        browser = FakeApplicationBrowser({"1": form})

        def open_and_mark():
            applications.mark_applied(job_key("1"), "Marcada", NOW)
            return form

        browser.open_application_form = open_and_mark

        make_submission(browser).run()

        assert form.closed and not form.submitted
        assert (recorded(applications, "1").status, recorded(applications, "1").notes) == (
            ApplicationStatus.APPLIED, "Marcada",
        )


def raising(error: BaseException):
    def interrupt() -> None:
        raise error

    return interrupt


STOPS = [KeyboardInterrupt(), TerminationRequested()]


class TestInterruptedSubmission:
    """Parar entre o clique em enviar e o registro não pode devolver a vaga para nenhuma fila."""

    @pytest.fixture
    def reopened_jobs(self, applications):  # noqa: F811
        """As vagas que qualquer comando de envio ou ensaio, com ou sem --repetir-pendentes, abriria de novo."""

        def listed() -> list[JobApplication]:
            return [
                job
                for retry in (False, True)
                for queue in (applications.list_ready_for_submission, applications.list_ready_for_easy_apply)
                for job in queue(retry_pending=retry)
            ]

        return listed

    def test_the_start_is_already_saved_when_the_button_is_clicked(
        self, make_submission, save_job, applications  # noqa: F811
    ):
        """Quem encerra o programa à força não deixa nada rodar depois: só vale o que já está no banco."""
        save_job("1")
        seen = []
        form = FakeApplicationForm([REVIEW], before_click=lambda: seen.append(status_of(applications, "1")))

        make_submission(FakeApplicationBrowser({"1": form})).run()

        assert seen == [ApplicationStatus.SUBMISSION_STARTED]
        assert status_of(applications, "1") is ApplicationStatus.APPLIED

    @pytest.mark.parametrize("stop", STOPS, ids=repr)
    def test_stop_before_the_submission_starts_keeps_the_job_in_the_queue(
        self, make_submission, save_job, applications, reopened_jobs, monkeypatch, stop  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW])
        monkeypatch.setattr(form, "save_screenshot", lambda path: raising(stop)())

        with pytest.raises(type(stop)):
            make_submission(FakeApplicationBrowser({"1": form})).run()

        assert not form.submitted
        assert status_of(applications, "1") is ApplicationStatus.CV_GENERATED
        assert reopened_jobs()

    @pytest.mark.parametrize("stop", STOPS, ids=repr)
    @pytest.mark.parametrize("moment", ["before_click", "after_click"])
    def test_stop_around_the_click_never_sends_again(
        self, make_submission, make_rehearsal, save_job, applications, reopened_jobs, moment, stop  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW], **{moment: raising(stop)})
        with pytest.raises(type(stop)):
            make_submission(FakeApplicationBrowser({"1": form})).run()

        rehearsal_browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW])})
        make_rehearsal(rehearsal_browser, retry_pending=True).run()
        next_browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW])})
        make_submission(next_browser, retry_pending=True).run()

        assert rehearsal_browser.opened_jobs == next_browser.opened_jobs == []
        assert reopened_jobs() == []
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED

    def test_interrupted_run_counts_the_jobs_already_done(self, make_submission, save_job, monkeypatch):  # noqa: F811
        save_job("1", fit=90)
        save_job("2", fit=80)
        interrupted = FakeApplicationForm([REVIEW])
        monkeypatch.setattr(interrupted, "save_screenshot", raise_keyboard_interrupt)
        run = make_submission(FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW]), "2": interrupted}))
        with pytest.raises(KeyboardInterrupt):
            run.run()

        result = run.stopped("Interrompida.")

        assert (result.status, result.jobs_seen, result.jobs_recorded) == (ScanStatus.STOPPED, 1, 1)
        assert result.reason.startswith("Interrompida. Resultado: 1 enviadas")

    def test_browser_failure_after_the_click_never_sends_again(
        self, make_submission, save_job, applications, reopened_jobs  # noqa: F811
    ):
        save_job("1")
        form = FakeApplicationForm([REVIEW], after_click=raising(PlaywrightError("Target closed")))

        result = make_submission(FakeApplicationBrowser({"1": form})).run()

        assert result.status is ScanStatus.STOPPED
        assert reopened_jobs() == []
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED

    def test_unconfirmed_submission_is_kept_even_when_the_page_cannot_be_saved(
        self, make_submission, save_job, applications, monkeypatch  # noqa: F811
    ):
        save_job("1")
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW], submission="unconfirmed")})
        monkeypatch.setattr(browser, "save_snapshot", lambda name: raising(PlaywrightError("Target closed"))())

        result = make_submission(browser).run()

        assert "não mostrou a confirmação" in result.reason
        assert "não mostrou a confirmação" in recorded(applications, "1").notes
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED


class TestIsolatedFailures:
    """Uma vaga que falha fica registrada e a fila continua; navegador fechado para sem gastar a fila."""

    @pytest.fixture
    def two_jobs(self, save_job):  # noqa: F811
        save_job("1", fit=90, description="Vaga com Python e Docker.")
        save_job("2", fit=80)

    def test_form_that_does_not_open_is_recorded_and_the_queue_goes_on(
        self, make_submission, two_jobs, applications  # noqa: F811
    ):
        browser = FakeApplicationBrowser(
            {"1": EasyApplyFormError("Não consegui abrir o formulário."), "2": FakeApplicationForm([REVIEW])}
        )

        result = make_submission(browser).run()

        assert result.status is ScanStatus.COMPLETED
        assert status_of(applications, "1") is ApplicationStatus.FAILED
        assert recorded(applications, "1").notes == "Não consegui abrir o formulário."
        assert status_of(applications, "2") is ApplicationStatus.APPLIED

    def test_forms_that_do_not_open_still_count_for_the_consecutive_limit(
        self, make_submission, two_jobs, save_job  # noqa: F811
    ):
        save_job("3", fit=70)
        browser = FakeApplicationBrowser({job_id: EasyApplyFormError("Não abriu.") for job_id in ("1", "2", "3")})

        result = make_submission(browser, max_failures=2).run()

        assert result.status is ScanStatus.STOPPED
        assert "2 vagas seguidas falharam" in result.reason
        assert browser.opened_jobs == ["1", "2"]

    def test_job_that_did_not_load_keeps_its_place_and_says_why(
        self, make_submission, two_jobs, applications  # noqa: F811
    ):
        before = recorded(applications, "1")
        browser = FakeApplicationBrowser({"2": FakeApplicationForm([REVIEW])}, not_loading=frozenset({"1"}))

        make_submission(browser).run()

        after = recorded(applications, "1")
        assert "não carregou" in after.notes
        assert (after.status, after.updated_at) == (before.status, before.updated_at)

    def test_resume_that_disappeared_is_generated_again_and_sent(
        self, make_submission, two_jobs, applications, tmp_path  # noqa: F811
    ):
        (tmp_path / "data" / "cvs" / "cv-1.pdf").unlink()
        form = FakeApplicationForm([REVIEW])

        result = make_submission(FakeApplicationBrowser({"1": form, "2": FakeApplicationForm([REVIEW])})).run()

        job = recorded(applications, "1")
        assert form.submitted and "2 enviadas" in result.reason
        assert job.status is ApplicationStatus.APPLIED
        assert (tmp_path / job.resume_path).read_bytes() == b"%PDF-novo"

    def test_resume_that_cannot_be_rebuilt_is_an_error_and_the_queue_goes_on(
        self, make_submission, save_job, applications, tmp_path  # noqa: F811
    ):
        save_job("1", fit=90, description=None)
        save_job("2", fit=80)
        (tmp_path / "data" / "cvs" / "cv-1.pdf").unlink()
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW]), "2": FakeApplicationForm([REVIEW])})

        make_submission(browser).run()

        assert status_of(applications, "1") is ApplicationStatus.FAILED
        assert "sumiu" in recorded(applications, "1").notes
        assert status_of(applications, "2") is ApplicationStatus.APPLIED

    def test_machine_that_cannot_make_the_pdf_keeps_the_job_in_the_queue(
        self, make_submission, two_jobs, applications, tmp_path  # noqa: F811
    ):
        (tmp_path / "data" / "cvs" / "cv-1.pdf").unlink()
        browser = FakeApplicationBrowser({"1": FakeApplicationForm([REVIEW]), "2": FakeApplicationForm([REVIEW])})

        make_submission(browser, broken_exporter=True).run()

        assert status_of(applications, "1") is ApplicationStatus.CV_GENERATED
        assert "Nenhum navegador" in recorded(applications, "1").notes
        assert status_of(applications, "2") is ApplicationStatus.APPLIED

    @pytest.mark.parametrize("moment", ["open_job", "open_form", "filling", "last_screen"])
    def test_closed_browser_stops_without_spending_the_queue(
        self, make_submission, two_jobs, applications, monkeypatch, moment  # noqa: F811
    ):
        form = FakeApplicationForm([REVIEW])
        browser = FakeApplicationBrowser({"1": form, "2": FakeApplicationForm([REVIEW])})

        def close(*args):
            browser.is_open = False
            raise EasyApplyFormError("Target page, context or browser has been closed")

        if moment == "open_job":
            browser.is_open = False
        elif moment == "open_form":
            monkeypatch.setattr(browser, "open_application_form", close)
        elif moment == "filling":
            monkeypatch.setattr(form, "page_snapshot", close)
        else:
            monkeypatch.setattr(form, "save_screenshot", lambda path: monkeypatch.setattr(form, "read_step", close))

        result = make_submission(browser).run()

        assert result.status is ScanStatus.STOPPED
        assert "navegador foi fechado" in result.reason
        assert "2" not in browser.opened_jobs and not form.submitted
        assert {status_of(applications, job) for job in ("1", "2")} == {ApplicationStatus.CV_GENERATED}

    def test_browser_closed_during_the_click_never_sends_again(
        self, make_submission, two_jobs, applications  # noqa: F811
    ):
        browser = FakeApplicationBrowser({"2": FakeApplicationForm([REVIEW])})
        browser._forms["1"] = FakeApplicationForm(
            [REVIEW], submission="error", close_fails=True, before_click=lambda: setattr(browser, "is_open", False)
        )

        result = make_submission(browser).run()

        assert result.status is ScanStatus.STOPPED
        assert browser.opened_jobs == ["1"]
        assert status_of(applications, "1") is ApplicationStatus.SUBMISSION_STARTED
        assert status_of(applications, "2") is ApplicationStatus.CV_GENERATED

    def test_a_print_that_fails_does_not_lose_the_application(
        self, make_submission, two_jobs, applications, monkeypatch  # noqa: F811
    ):
        form = FakeApplicationForm([REVIEW])
        monkeypatch.setattr(form, "save_screenshot", raising_form_error)

        make_submission(FakeApplicationBrowser({"1": form, "2": FakeApplicationForm([REVIEW])})).run()

        assert status_of(applications, "1") is ApplicationStatus.APPLIED


def raising_form_error(path) -> None:
    raise EasyApplyFormError("Não consegui salvar o print.")

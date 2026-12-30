from datetime import date, datetime, timedelta

import pytest

from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.storage.excel_report_writer import SpreadsheetLockedError
from job_applier.storage.job_marker import CommandRunningError, JobMarker, SentDateError
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.report_refresher import ReportRefresher
from job_applier.storage.saved_job_errors import JobChangedError, JobNotFoundError
from tests.factories import tracker_for
from tests.storage.conftest import MOMENT, application

NOW = datetime(2026, 12, 30, 14, 10, 20, 999)
TODAY = NOW.date()
EASY, EXTERNAL = "candidatura_simplificada", "site_externo"
INHIRE = "https://a.inhire.app/1"
STARTED = ApplicationStatus.SUBMISSION_STARTED


class Clock:
    """Cada marcação acontece um minuto depois da anterior."""

    def __init__(self) -> None:
        self.moment = NOW

    def __call__(self) -> datetime:
        moment, self.moment = self.moment, self.moment + timedelta(minutes=1)
        return moment


@pytest.fixture
def report():
    return []


@pytest.fixture
def make_marker(database, applications, report):
    def build(busy=False, refresh=lambda: None) -> JobMarker:
        def refresh_report() -> None:
            refresh()
            report.append("planilha")

        return JobMarker(
            SqliteJobMarkingRepository(database), applications,
            ReportRefresher(refresh_report, is_busy=lambda: busy), is_busy=lambda: busy, now=Clock(),
        )

    return build


@pytest.fixture
def marker(make_marker) -> JobMarker:
    return make_marker()


@pytest.fixture
def current(applications):
    def read(job):
        return next(item for item in applications.list_all() if item.id == job.id)

    return read


@pytest.fixture
def mark(marker, current):
    def run(job, action, sent_on=None):
        marker.mark(str(job.id), current(job).version, action, sent_on)
        return current(job)

    return run


def in_any_queue(applications) -> bool:
    return bool(
        applications.list_ready_for_easy_apply(retry_pending=True)
        or applications.list_ready_for_submission(retry_pending=True)
        or applications.list_ready_for_inhire()
    )


class TestActions:
    @pytest.mark.parametrize(
        "status",
        [
            ApplicationStatus.MANUAL_APPLICATION_PENDING, ApplicationStatus.UNKNOWN_QUESTION_PENDING,
            ApplicationStatus.CV_GENERATED, ApplicationStatus.REHEARSED,
        ],
    )
    def test_a_job_waiting_for_the_person(self, status):
        assert JobMarker.actions_for(application(status=status)) == (MarkingAction.APPLIED, MarkingAction.DISCARDED)

    def test_a_job_that_may_have_been_sent_cannot_be_discarded_before_the_check(self):
        sent, not_sent = MarkingAction.CONFIRMED_SENT, MarkingAction.CONFIRMED_NOT_SENT

        assert JobMarker.actions_for(application(status=STARTED)) == (sent, not_sent)
        assert JobMarker.actions_for(application(status=ApplicationStatus.FAILED)) == (
            sent, not_sent, MarkingAction.DISCARDED,
        )

    def test_finished_jobs(self):
        assert JobMarker.actions_for(application(status=ApplicationStatus.APPLIED)) == ()
        assert JobMarker.actions_for(application(status=ApplicationStatus.SKIPPED)) == (MarkingAction.APPLIED,)

    def test_no_marking_puts_a_job_in_a_queue_that_sends_by_itself(self, applications, marker, mark):
        """Todas as situações, em todas as marcações oferecidas, inclusive uma depois da outra."""
        for index, status in enumerate(ApplicationStatus):
            for action in JobMarker.actions_for(application(status=status)):
                job = applications.save(application(job_key=f"{index}-{action}", status=status, apply_type=EASY))
                marked = mark(job, action, TODAY)
                assert not in_any_queue(applications), (status, action)
                for following in JobMarker.actions_for(marked):
                    again = mark(job, following, TODAY)
                    assert not in_any_queue(applications), (status, action, following)
                    marker.undo(str(job.id), again.version)


class TestMark:
    def test_applied_by_the_person(self, applications, mark, report):
        job = applications.save(application(status=ApplicationStatus.MANUAL_APPLICATION_PENDING, notes="Exige SQL"))

        marked = mark(job, MarkingAction.APPLIED, TODAY)

        assert marked.status is ApplicationStatus.APPLIED
        assert marked.applied_at.date() == TODAY
        assert marked.created_at == job.created_at
        assert "30/12/2026 14:10" in marked.notes and marked.notes.endswith("Exige SQL")
        assert marked.marking is MarkingAction.APPLIED
        assert report == ["planilha"]

    def test_another_day_and_an_unknown_day(self, applications, mark):
        first = applications.save(application(job_key="1"))
        second = applications.save(application(job_key="2"))

        assert mark(first, MarkingAction.APPLIED, date(2026, 12, 3)).applied_at == datetime(2026, 12, 3)
        assert mark(second, MarkingAction.APPLIED, None).applied_at is None

    def test_an_existing_sent_date_is_never_replaced(self, applications, mark):
        job = applications.save(application(status=ApplicationStatus.FAILED, applied_at=MOMENT))

        assert mark(job, MarkingAction.CONFIRMED_SENT, TODAY).applied_at == MOMENT

    def test_a_future_day_is_refused(self, applications, mark, current):
        job = applications.save(application())

        with pytest.raises(SentDateError):
            mark(job, MarkingAction.APPLIED, TODAY + timedelta(days=1))
        assert current(job) == job

    def test_the_suggested_day_is_the_one_of_the_attempt(self, marker):
        job = application(status=STARTED)

        assert marker.suggested_day(job, MarkingAction.CONFIRMED_SENT) == MOMENT.date()
        assert marker.suggested_day(job, MarkingAction.APPLIED) == TODAY

    def test_checked_and_not_sent_is_left_for_the_person(self, applications, mark):
        job = applications.save(application(status=STARTED, apply_type=EASY))

        marked = mark(job, MarkingAction.CONFIRMED_NOT_SENT)

        assert marked.status is ApplicationStatus.MANUAL_APPLICATION_PENDING and marked.applied_at is None

    def test_an_inhire_job_not_sent_goes_back_to_the_assisted_list(self, applications, mark):
        job = applications.save(application(status=STARTED, apply_type=EXTERNAL, external_apply_url=INHIRE))

        mark(job, MarkingAction.CONFIRMED_NOT_SENT)

        assert [item.id for item in applications.list_ready_for_inhire()] == [job.id]
        assert applications.list_ready_for_submission(retry_pending=True) == []

    def test_a_discarded_job_is_different_from_a_filtered_one(self, applications, mark):
        filtered = applications.save(application(job_key="1", status=ApplicationStatus.SKIPPED))
        job = applications.save(application(job_key="2"))

        assert mark(job, MarkingAction.DISCARDED).is_discarded
        assert not filtered.is_discarded

    def test_the_robot_note_of_a_later_attempt_keeps_the_marking(self, applications, mark, current, tmp_path):
        job = applications.save(application(status=STARTED, notes="Sem confirmação."))
        marked = mark(job, MarkingAction.CONFIRMED_NOT_SENT)

        for _ in range(2):
            tracker_for(tmp_path).record_attempt(current(job), "A página não abriu.")

        assert current(job).notes.startswith(marked.notes)


class TestRefusals:
    def test_a_job_that_changed_after_the_page_was_opened(self, applications, marker, current):
        job = applications.save(application())
        applications.update_status(job.job_key, STARTED, "Enviando", NOW)

        with pytest.raises(JobChangedError):
            marker.mark(str(job.id), job.version, MarkingAction.DISCARDED)
        assert (current(job).status, current(job).notes) == (STARTED, "Enviando")

    def test_a_change_between_the_check_and_the_writing(self, database, applications, current):
        job = applications.save(application())
        applications.update_status(job.job_key, STARTED, None, NOW)

        marked = SqliteJobMarkingRepository(database).mark(
            job, MarkingAction.DISCARDED, ApplicationStatus.SKIPPED, "x", None, NOW
        )

        assert not marked and current(job).status is STARTED

    def test_an_action_the_situation_does_not_offer(self, applications, marker):
        job = applications.save(application(status=STARTED))

        with pytest.raises(JobChangedError):
            marker.mark(str(job.id), job.version, MarkingAction.DISCARDED)

    def test_while_a_command_runs(self, applications, make_marker, current):
        job = applications.save(application())

        with pytest.raises(CommandRunningError):
            make_marker(busy=True).mark(str(job.id), job.version, MarkingAction.DISCARDED)
        assert current(job) == job

    def test_an_unknown_job(self, marker):
        with pytest.raises(JobNotFoundError):
            marker.mark("99", "", MarkingAction.DISCARDED)

    @pytest.mark.parametrize("error", [SpreadsheetLockedError("aberta"), PermissionError("em uso")])
    def test_a_locked_spreadsheet_does_not_lose_the_marking(self, applications, make_marker, current, error):
        def refresh() -> None:
            raise error

        job = applications.save(application())

        assert make_marker(refresh=refresh).mark(str(job.id), job.version, MarkingAction.DISCARDED) is False
        assert current(job).is_discarded


class TestUndo:
    @pytest.mark.parametrize("status", [status for status in ApplicationStatus if status is not ApplicationStatus.APPLIED])
    def test_everything_goes_back_as_it_was(self, applications, marker, mark, current, status):
        for index, action in enumerate(JobMarker.actions_for(application(status=status))):
            job = applications.save(application(job_key=str(index), status=status, notes="Motivo original"))
            marked = mark(job, action, TODAY)

            marker.undo(str(job.id), marked.version)

            assert current(job) == job

    def test_two_markings_are_undone_one_at_a_time(self, applications, marker, mark, current):
        job = applications.save(application(status=STARTED))
        first = mark(job, MarkingAction.CONFIRMED_NOT_SENT)
        second = mark(job, MarkingAction.DISCARDED)

        marker.undo(str(job.id), second.version)
        assert current(job) == first
        marker.undo(str(job.id), first.version)
        assert current(job) == job

    def test_the_previous_state_can_be_seen_before_undoing(self, applications, marker, mark):
        job = applications.save(application(apply_type=EASY))
        marked = mark(job, MarkingAction.APPLIED, TODAY)

        assert marker.before(marked) == job
        assert marker.before(marked).may_be_sent_by_the_robot
        assert marker.before(job) is None

    def test_a_job_the_robot_changed_later_cannot_be_undone(self, applications, marker, mark, current):
        job = applications.save(application(status=STARTED, apply_type=EXTERNAL, external_apply_url=INHIRE))
        mark(job, MarkingAction.CONFIRMED_NOT_SENT)
        applications.mark_applied(job.job_key, "Enviada pela InHire", NOW + timedelta(hours=1))

        assert current(job).marking is None
        with pytest.raises(JobChangedError):
            marker.undo(str(job.id), current(job).version)
        assert current(job).status is ApplicationStatus.APPLIED

    def test_while_a_command_runs(self, applications, make_marker, mark, current):
        marked = mark(applications.save(application()), MarkingAction.DISCARDED)

        with pytest.raises(CommandRunningError):
            make_marker(busy=True).undo(str(marked.id), marked.version)
        assert current(marked) == marked

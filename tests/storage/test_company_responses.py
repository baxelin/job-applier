import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta

import pytest

from job_applier.models.company_response import ResponseStage
from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.company_responses import CompanyResponses, InvalidResponseError, ResponseDraft
from job_applier.storage.database import Database
from job_applier.storage.excel_report_writer import SpreadsheetLockedError
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.report_refresher import ReportRefresher
from job_applier.storage.saved_job_errors import JobChangedError, JobHasResponsesError, JobNotFoundError
from tests.storage.conftest import MOMENT, application
from tests.storage.test_job_marker import Clock, in_any_queue

TODAY = date(2026, 12, 30)
SENT = datetime(2026, 12, 1, 15)
REVIEW, INTERVIEW = ResponseStage.UNDER_REVIEW, ResponseStage.INTERVIEW
OFFER, REJECTED = ResponseStage.OFFER, ResponseStage.REJECTED


@pytest.fixture
def report():
    return []


@pytest.fixture
def make_responses(database, applications, report):
    def build(busy=False, refresh=None) -> CompanyResponses:
        refresher = ReportRefresher(refresh or (lambda: report.append("planilha")), is_busy=lambda: busy)
        return CompanyResponses(SqliteCompanyResponseRepository(database), applications, refresher, now=Clock())

    return build


@pytest.fixture
def responses(make_responses) -> CompanyResponses:
    return make_responses()


@pytest.fixture
def sent(applications):
    return applications.save(application(status=ApplicationStatus.APPLIED, applied_at=SENT))


@pytest.fixture
def add(responses):
    def run(job, stage, day=TODAY, notes=""):
        responses.add(str(job.id), responses.open(str(job.id)).version, ResponseDraft(stage, day, notes))
        return responses.open(str(job.id))

    return run


def stages(history) -> list[ResponseStage]:
    return [item.stage for item in history.responses]


class TestAdd:
    def test_keeps_the_whole_history(self, sent, add, applications, report):
        add(sent, INTERVIEW, date(2026, 12, 10), "Com o RH")
        add(sent, INTERVIEW, date(2026, 12, 15), "Com o gestor")
        history = add(sent, REJECTED, date(2026, 12, 20))

        assert stages(history) == [INTERVIEW, INTERVIEW, REJECTED]
        assert [item.notes for item in history.responses] == ["Com o RH", "Com o gestor", None]
        assert applications.list_all()[0].response == history.responses[-1]
        assert report == ["planilha"] * 3

    def test_the_latest_day_is_the_current_one_whatever_the_order(self, sent, add, applications):
        add(sent, OFFER, date(2026, 12, 20))
        add(sent, REVIEW, date(2026, 12, 5))
        assert applications.list_all()[0].response.stage is OFFER

        add(sent, REJECTED, date(2026, 12, 20))
        assert applications.list_all()[0].response.stage is REJECTED

    def test_changes_nothing_in_the_job(self, sent, add, applications):
        add(sent, OFFER)

        [job] = applications.list_all()
        assert job.model_copy(update={"response": None, "response_stages": ()}) == sent
        assert not in_any_queue(applications)

    @pytest.mark.parametrize("status", [item for item in ApplicationStatus if item is not ApplicationStatus.APPLIED])
    def test_only_jobs_already_applied_to(self, applications, responses, add, status):
        job = applications.save(application(status=status))

        with pytest.raises(JobChangedError):
            add(job, INTERVIEW)

        assert responses.open(str(job.id)).responses == ()

    @pytest.mark.parametrize("day", [TODAY + timedelta(days=1), SENT.date() - timedelta(days=1)])
    def test_refuses_an_impossible_day(self, sent, add, responses, day):
        with pytest.raises(InvalidResponseError):
            add(sent, INTERVIEW, day)

        assert responses.open(str(sent.id)).responses == ()

    def test_the_day_of_the_application_and_any_past_day_without_it(self, applications, sent, add):
        undated = applications.save(application(job_key="2", status=ApplicationStatus.APPLIED))

        assert stages(add(sent, REVIEW, SENT.date())) == [REVIEW]
        assert stages(add(undated, REVIEW, date(2025, 1, 1))) == [REVIEW]

    def test_cleans_the_notes(self, sent, add):
        [saved] = add(sent, REVIEW, notes="  Linha 1\r\nLinha 2\x00\x0b  ").responses
        assert saved.notes == "Linha 1\nLinha 2"

    def test_refuses_notes_that_are_too_long(self, sent, add):
        with pytest.raises(InvalidResponseError, match="5000"):
            add(sent, REVIEW, notes="a" * 5001)

    def test_an_unknown_job(self, responses):
        with pytest.raises(JobNotFoundError):
            responses.open("99")


class TestCorrectAndRemove:
    def test_corrects_only_the_chosen_one(self, sent, add, responses):
        first = add(sent, REVIEW, date(2026, 12, 5)).responses[0]
        seen = add(sent, INTERVIEW, date(2026, 12, 10))

        responses.correct(str(sent.id), str(first.id), seen.version, ResponseDraft(OFFER, date(2026, 12, 12), "Errei"))

        history = responses.open(str(sent.id))
        assert stages(history) == [INTERVIEW, OFFER]
        assert history.responses[1].id == first.id and history.responses[1].created_at == first.created_at

    def test_removes_only_the_chosen_one(self, sent, add, responses, applications):
        add(sent, REVIEW, date(2026, 12, 5))
        seen = add(sent, INTERVIEW, date(2026, 12, 10))

        responses.remove(str(sent.id), str(seen.responses[1].id), seen.version)

        assert stages(responses.open(str(sent.id))) == [REVIEW]
        assert applications.list_all()[0].response.stage is REVIEW

    def test_the_response_of_another_job_is_out_of_reach(self, applications, sent, add, responses):
        other = applications.save(application(job_key="2", status=ApplicationStatus.APPLIED))
        response = add(other, OFFER).responses[0]
        seen = responses.open(str(sent.id))

        with pytest.raises(JobChangedError):
            responses.remove(str(sent.id), str(response.id), seen.version)

        assert stages(responses.open(str(other.id))) == [OFFER]


class TestChangedMeanwhile:
    def test_another_tab_changed_the_history(self, sent, add, responses):
        old = responses.open(str(sent.id)).version
        seen = add(sent, INTERVIEW)
        draft = ResponseDraft(INTERVIEW, TODAY, "")

        for change in (
            lambda: responses.add(str(sent.id), old, draft),
            lambda: responses.correct(str(sent.id), str(seen.responses[0].id), old, draft),
            lambda: responses.remove(str(sent.id), str(seen.responses[0].id), old),
        ):
            with pytest.raises(JobChangedError):
                change()

        assert responses.open(str(sent.id)).responses == seen.responses

    def test_every_change_gives_the_history_another_version(self, sent, add, responses):
        versions = [responses.open(str(sent.id)).version, add(sent, REVIEW).version]
        seen = add(sent, OFFER)
        first = str(seen.responses[0].id)
        responses.correct(str(sent.id), first, seen.version, ResponseDraft(REJECTED, TODAY, ""))
        versions += [seen.version, responses.open(str(sent.id)).version]
        responses.remove(str(sent.id), first, versions[-1])
        versions.append(responses.open(str(sent.id)).version)

        assert len(set(versions)) == len(versions)

    def test_the_repository_checks_again_when_writing(self, database, sent, add, responses, applications):
        repository = SqliteCompanyResponseRepository(database)
        seen = responses.open(str(sent.id))
        saved = add(sent, INTERVIEW)

        assert not repository.add(seen, saved.responses[0])
        applications.update_status(sent.job_key, ApplicationStatus.SKIPPED, None, MOMENT)
        assert not repository.delete(saved, saved.responses[0])
        assert len(repository.list_all()) == 1


class TestReport:
    def test_a_running_command_only_delays_the_spreadsheet(self, sent, make_responses, report):
        responses = make_responses(busy=True)
        seen = responses.open(str(sent.id))

        assert responses.add(str(sent.id), seen.version, ResponseDraft(OFFER, TODAY, "")) is False

        assert stages(responses.open(str(sent.id))) == [OFFER] and report == []

    def test_an_open_spreadsheet_does_not_lose_the_response(self, sent, make_responses):
        def locked():
            raise SpreadsheetLockedError("aberta")

        responses = make_responses(refresh=locked)
        seen = responses.open(str(sent.id))

        assert responses.add(str(sent.id), seen.version, ResponseDraft(OFFER, TODAY, "")) is False
        assert stages(responses.open(str(sent.id))) == [OFFER]


class TestUndoingTheMarking:
    @pytest.fixture
    def marker(self, database, applications):
        return JobMarker(
            SqliteJobMarkingRepository(database), applications,
            ReportRefresher(lambda: None, is_busy=lambda: False), is_busy=lambda: False, now=Clock(),
        )

    def test_waits_until_the_responses_are_removed(self, database, applications, marker, add, responses):
        job = applications.save(application(apply_type="candidatura_simplificada"))
        marker.mark(str(job.id), job.version, MarkingAction.APPLIED, TODAY)
        before_the_response = applications.list_all()[0]
        seen = add(job, INTERVIEW)

        with pytest.raises(JobHasResponsesError):
            marker.undo(str(job.id), seen.job.version)
        assert not SqliteJobMarkingRepository(database).undo(before_the_response)
        assert not in_any_queue(applications)

        responses.remove(str(job.id), str(seen.responses[0].id), seen.version)
        marker.undo(str(job.id), seen.job.version)
        assert applications.list_all() == [job]


class TestMigration:
    def test_version_11_gains_only_new_tables(self, tmp_path):
        path = tmp_path / "versao-11.db"
        with closing(sqlite3.connect(path)) as connection:
            for script in Database._MIGRATIONS[:11]:
                connection.executescript(script)
            connection.execute("PRAGMA user_version = 11")
            before = self._schema(connection)

        with Database(path).connect() as connection:
            after = self._schema(connection)

        new = {name for name in after if name not in before}
        assert {"company_responses", "company_responses_by_application"} <= new
        assert {name: after[name] for name in before} == before

    @staticmethod
    def _schema(connection) -> dict[str, str]:
        return {row[0]: row[1] for row in connection.execute("SELECT name, sql FROM sqlite_master")}

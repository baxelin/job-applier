from datetime import date, datetime, timedelta

import pytest

from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.models.job_posting import JobPosting
from job_applier.models.skip_reason import SkipReason
from job_applier.reporting.statistics import StatisticsBuilder
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.database import Database
from job_applier.storage.job_discovery_repository import JobFound, JobSkipped, SqliteJobDiscoveryRepository
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from tests.storage.conftest import application

TODAY = date(2026, 12, 30)
OLD = datetime(2026, 12, 1, 9)
SEARCH, OTHER = "Dev (Brasil)", "DevOps (Brasil)"


@pytest.fixture
def discoveries(database: Database) -> SqliteJobDiscoveryRepository:
    return SqliteJobDiscoveryRepository(database)


@pytest.fixture
def build(applications, discoveries):
    return lambda: StatisticsBuilder(applications, discoveries).build(TODAY)


@pytest.fixture
def add(applications, discoveries):
    count = 0

    def save(searches=(), **changes):
        nonlocal count
        count += 1
        url = JobPosting.url_for(str(count))
        for order, search in enumerate(searches):
            discoveries.record([JobFound(str(count), search, OLD + timedelta(minutes=order))])
        return applications.save(application(**{"job_key": url, "url": url, **changes}))

    return save


@pytest.fixture
def send(add, database):
    responses = SqliteCompanyResponseRepository(database)

    def save(sent_at: datetime | None = OLD, stages=(), **changes):
        moment = sent_at or OLD
        job = add(**{
            "status": ApplicationStatus.APPLIED, "applied_at": sent_at, "updated_at": moment,
            "apply_type": "candidatura_simplificada", **changes,
        })
        for stage in stages:
            response = CompanyResponse(
                application_id=job.id, stage=stage, responded_on=TODAY, created_at=OLD, updated_at=OLD
            )
            assert responses.add(responses.history_of(job), response)
        return job

    return save


class TestWeeks:
    def test_count_from_monday_showing_the_weeks_without_sends(self, build, send):
        for day in (13, 14, 20, 29):
            send(datetime(2026, 12, day, 23, 59))

        weeks = build().weeks

        assert [(week.start, week.count) for week in weeks.rows] == [
            (date(2026, 12, 7), 1), (date(2026, 12, 14), 2), (date(2026, 12, 21), 0), (date(2026, 12, 28), 1),
        ]
        assert [week.is_current for week in weeks.rows] == [False, False, False, True]

    def test_shows_twelve_weeks_and_adds_up_the_earlier_ones(self, build, send):
        send(datetime(2026, 1, 5))
        send(datetime(2026, 10, 11))
        send(datetime(2026, 10, 12))

        weeks = build().weeks

        assert (len(weeks.rows), weeks.rows[0].start, weeks.rows[0].count) == (12, date(2026, 10, 12), 1)
        assert weeks.earlier.count == 2

    def test_a_send_without_a_day_gets_its_own_line(self, build, send):
        send(None)

        assert (build().weeks.undated, build().weeks.rows) == (1, ())

    def test_without_sends(self, build, add):
        add()

        assert not build().has_sends


class TestResponseRate:
    def test_counts_each_job_once_and_not_only_the_latest_response(self, build, send):
        send(stages=[ResponseStage.INTERVIEW, ResponseStage.INTERVIEW, ResponseStage.REJECTED])
        send(stages=[ResponseStage.REJECTED])
        send(stages=[ResponseStage.OFFER])
        send()

        rate = build().overall

        assert (rate.sent, rate.evaluated, rate.answered, rate.invited) == (4, 4, 3, 2)

    def test_under_review_is_not_an_answer(self, build, send):
        send(stages=[ResponseStage.UNDER_REVIEW])

        assert build().overall.answered == 0

    @pytest.mark.parametrize(("days", "evaluated"), [(13, 0), (14, 1)])
    def test_a_recent_send_waits_even_when_already_answered(self, build, send, days, evaluated):
        send(datetime.combine(TODAY - timedelta(days=days), datetime.max.time()), stages=[ResponseStage.INTERVIEW])

        rate = build().overall

        assert (rate.sent, rate.evaluated, rate.recent, rate.answered) == (1, evaluated, 1 - evaluated, evaluated)

    def test_a_send_without_a_day_uses_the_last_change_of_the_job(self, build, send):
        send(None, updated_at=OLD)
        send(None, updated_at=datetime(2026, 12, 29))

        assert (build().overall.evaluated, build().overall.recent) == (1, 1)

    def test_a_percentage_needs_ten_sends(self, build, send):
        for _ in range(9):
            send(stages=[ResponseStage.REJECTED])
        assert build().overall.answered_percentage is None

        send()
        assert (build().overall.answered_percentage, build().overall.invited_percentage) == (90, 0)

    def test_groups_add_up_to_the_total(self, build, send):
        send()
        send(searches=[SEARCH, OTHER], focus="dev")
        send(searches=[OTHER], focus="dev + devops", apply_type="site_externo", external_apply_url="https://a.gupy.io/1")
        send(focus="dev", apply_type="site_externo")

        result = build()

        assert sum(row.sent for row in result.by_area) == sum(row.sent for row in result.by_platform) == 4
        assert sum(row.rate.sent for row in result.by_search) == 4


class TestSearches:
    def test_the_job_belongs_to_the_first_search_that_found_it(self, build, add, send):
        send(searches=[SEARCH, OTHER])
        add(searches=[OTHER])
        add()

        rows = {row.rate.name: (row.found, row.also_found, row.rate.sent) for row in build().by_search}

        assert rows == {SEARCH: (1, 0, 1), OTHER: (1, 1, 0), None: (1, 0, 0)}


class TestSkipReasons:
    def test_adds_up_opened_and_listed_jobs(self, build, add, discoveries):
        add(status=ApplicationStatus.SKIPPED, notes="Título contém 'pleno'")
        add(status=ApplicationStatus.SKIPPED, notes=None)
        add(notes="Título contém 'pleno'")
        discoveries.record([
            JobSkipped("91", "título contém 'pleno'", OLD), JobSkipped("92", "empresa bloqueada: X", OLD),
            JobSkipped("93", "empresa bloqueada: X", OLD), JobSkipped("94", "empresa bloqueada: X", OLD),
        ])

        reasons = build().reasons

        assert [(row.reason, row.opened, row.listed) for row in reasons] == [
            (SkipReason.BLOCKED_COMPANY, 0, 3), (SkipReason.TITLE, 1, 1), (SkipReason.UNKNOWN, 1, 0),
        ]

    def test_a_listed_job_opened_later_counts_only_once(self, build, add, discoveries):
        discoveries.record([JobSkipped("1", "empresa bloqueada: X", OLD)])
        add(status=ApplicationStatus.SKIPPED, notes="Vaga de suporte")

        assert [(row.reason, row.total) for row in build().reasons] == [(SkipReason.UNWANTED_AREA, 1)]

    def test_what_the_person_discarded_is_apart(self, build, add, database):
        job = add()
        moment = datetime(2026, 12, 2)
        SqliteJobMarkingRepository(database).mark(
            job, MarkingAction.DISCARDED, ApplicationStatus.SKIPPED, "Descartada", None, moment
        )

        assert (build().discarded, build().reasons) == (1, ())

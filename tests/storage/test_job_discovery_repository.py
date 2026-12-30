import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from job_applier.models.job_posting import JobPosting
from job_applier.storage.database import Database
from job_applier.storage.job_discovery_repository import JobFound, JobSkipped, SqliteJobDiscoveryRepository
from tests.storage.conftest import MOMENT, application


@pytest.fixture
def discoveries(database) -> SqliteJobDiscoveryRepository:
    return SqliteJobDiscoveryRepository(database)


class TestJobDiscoveryRepository:
    def test_a_job_lists_its_searches_from_the_first_to_find_it(self, discoveries, applications):
        applications.save(application(job_key=JobPosting.url_for("1"), url=JobPosting.url_for("1")))
        discoveries.record([JobFound("1", "Segunda (Brasil)", MOMENT + timedelta(hours=1))])
        discoveries.record([JobFound("1", "Primeira (Brasil)", MOMENT)])

        assert applications.list_all()[0].searches == ("Primeira (Brasil)", "Segunda (Brasil)")

    def test_a_job_no_search_registered(self, applications):
        applications.save(application())

        assert applications.list_all()[0].searches == ()

    def test_finding_again_changes_nothing(self, discoveries, applications):
        applications.save(application(job_key=JobPosting.url_for("1"), url=JobPosting.url_for("1")))
        for days in (0, 0, 5):
            discoveries.record([JobFound("1", "Busca (Brasil)", MOMENT + timedelta(days=days))])

        assert applications.list_all()[0].searches == ("Busca (Brasil)",)

    def test_a_skipped_card_counts_once(self, discoveries):
        first = JobSkipped("9", "empresa bloqueada: Jobbol", MOMENT)
        discoveries.record([first, JobSkipped("9", "outro", MOMENT + timedelta(days=1))])

        assert discoveries.list_skipped() == [first]

    def test_saving_a_job_that_has_searches_keeps_working(self, discoveries, applications):
        job = applications.save(application(job_key=JobPosting.url_for("1"), url=JobPosting.url_for("1")))
        discoveries.record([JobFound("1", "Busca (Brasil)", MOMENT)])

        applications.save(applications.list_all()[0])

        assert applications.list_all()[0] == job.model_copy(update={"searches": ("Busca (Brasil)",)})


class TestMigration:
    def test_version_12_gains_only_the_new_tables(self, tmp_path):
        path = tmp_path / "versao-12.db"
        with closing(sqlite3.connect(path)) as connection:
            for script in Database._MIGRATIONS[:12]:
                connection.executescript(script)
            connection.execute("PRAGMA user_version = 12")
            before = self._schema(connection)

        with Database(path).connect() as connection:
            after = self._schema(connection)

        assert set(after) - set(before) == {"job_searches", "skipped_cards", "blocking_questions"}
        assert {name: after[name] for name in before} == before

    @staticmethod
    def _schema(connection) -> dict[str, str]:
        rows = connection.execute("SELECT name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex%'")
        return {row[0]: row[1] for row in rows}

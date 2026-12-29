from datetime import date

from job_applier.storage.unreadable_job_repository import SqliteUnreadableJobRepository


class TestSqliteUnreadableJobRepository:
    def test_counts_the_days_and_not_the_attempts(self, database):
        jobs = SqliteUnreadableJobRepository(database)

        jobs.record_failure("7", date(2026, 12, 28))
        jobs.record_failure("7", date(2026, 12, 28))
        jobs.record_failure("7", date(2026, 12, 29))

        assert jobs.failed_days("7") == 2
        assert jobs.failed_days("8") == 0

from job_applier.regression.job_corpus import JobCorpus
from tests.factories import LegacyDatabaseFile, job_row


class TestJobCorpus:
    def test_reads_jobs_sorted_by_key_and_skips_those_without_description(self, legacy_database):
        legacy_database.add_jobs(
            job_row("Empresa B", "Dev", "Python e Docker", "https://www.linkedin.com/jobs/view/2/"),
            job_row("Empresa A", "Dev", "Java", "https://www.linkedin.com/jobs/view/1/"),
            job_row("Empresa C", "Dev", None),
        )

        jobs = JobCorpus([legacy_database.path]).jobs()

        assert [job.company for job in jobs] == ["Empresa A", "Empresa B"]
        assert jobs[0].location == "São Paulo, SP"

    def test_job_repeated_in_two_databases_counts_once_from_the_first_file(self, tmp_path):
        url = "https://www.linkedin.com/jobs/view/1/"
        backup = LegacyDatabaseFile(tmp_path / "a" / "backup.db").add_jobs(job_row("X", "Dev", "Texto antigo", url))
        current = LegacyDatabaseFile(tmp_path / "b" / "atual.db").add_jobs(job_row("X", "Dev", "Texto novo", url))

        jobs = JobCorpus([current.path, backup.path]).jobs()

        assert [job.text for job in jobs] == ["Texto antigo"]

    def test_job_without_link_is_kept_by_company_and_title(self, legacy_database):
        legacy_database.add_jobs(job_row("Empresa", "Analista", "Descrição", None))

        assert JobCorpus([legacy_database.path]).jobs()[0].key() == "empresa|analista"

    def test_reading_does_not_migrate_the_file(self, legacy_database):
        legacy_database.add_jobs(job_row("Empresa", "Dev", "Python"))

        JobCorpus([legacy_database.path]).jobs()

        assert legacy_database.user_version() == 0

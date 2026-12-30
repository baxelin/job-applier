from datetime import datetime, timedelta

import pytest

from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.models.job_application import ApplicationStatus
from job_applier.reporting.study_guide import StudyGuideBuilder
from tests.storage.conftest import application

FIRST_DAY = datetime(2026, 12, 1, 9)


class Loader:
    def __init__(self, base_data) -> None:
        self.base_data = base_data

    def load(self):
        if self.base_data is None:
            raise DataFileNotFoundError("personal/cv_base.json")
        return self.base_data


@pytest.fixture
def loader(example_base_data):
    return Loader(example_base_data)


@pytest.fixture
def builder(applications, loader):
    return StudyGuideBuilder(applications, loader)


@pytest.fixture
def add(applications):
    count = 0

    def save(text: str, times: int = 1, **changes):
        nonlocal count
        for _ in range(times):
            count += 1
            data = {
                "job_key": f"vaga {count}", "company": f"Empresa {count}", "title": f"Vaga {count}",
                "description": f"{text}\nVaga número {count}", "focus": "dev", "is_unwanted_role": False,
                "created_at": FIRST_DAY + timedelta(minutes=count), "matched_terms": (), "missing_terms": (),
            }
            job = applications.save(application(**{**data, **changes}))
        return job

    return save


def counts(terms) -> dict[str, int]:
    return {term.name: term.jobs for term in terms}


class TestWhichJobsCount:
    def test_ignored_jobs_count_too(self, add, builder):
        add("Kotlin", status=ApplicationStatus.SKIPPED, notes="Presencial fora de São Paulo")
        add("Kotlin")

        assert counts(builder.build().knowledge) == {"Kotlin": 2}

    def test_the_same_text_from_one_company_counts_once(self, add, builder):
        for title in ("Dev Kotlin", "Dev Swift", "Dev Go"):
            add("", company="Acme", title=title, description="Pedimos Kotlin")
        add("Kotlin")

        guide = builder.build()

        assert guide.total == 2
        assert counts(guide.knowledge) == {"Kotlin": 2}

    def test_the_same_title_from_one_company_counts_once(self, add, builder):
        add("Kotlin", times=2, company="Acme", title="Dev")

        assert builder.build().total == 1

    def test_the_same_text_from_two_companies_counts_twice(self, add, builder):
        add("", times=2, description="Kotlin")

        assert builder.build().total == 2

    def test_refused_areas_other_languages_and_empty_jobs_stay_out(self, add, builder):
        add("Kotlin", is_unwanted_role=True)
        add("Kotlin", status=ApplicationStatus.SKIPPED, notes="Vaga em alemão, idioma não aceito")
        add("", description=None)

        guide = builder.build()

        assert (guide.total, guide.is_empty) == (0, False)

    def test_an_empty_database(self, builder):
        assert builder.build().is_empty


class TestMissingTerms:
    def test_uses_the_current_resume_and_glossary_not_what_was_recorded(self, add, builder):
        add("Kotlin e Python", times=2, missing_terms=("Python", "Cobol"))

        assert counts(builder.build().knowledge) == {"Kotlin": 2}

    def test_a_change_in_the_resume_is_seen_at_once(self, add, builder, loader):
        add("Kotlin", times=2)
        assert counts(builder.build().knowledge) == {"Kotlin": 2}

        resume = loader.base_data.resume
        skill = resume.skills[0].model_copy(update={"term": "kotlin"})
        resume = resume.model_copy(update={"skills": [*resume.skills, skill]})
        loader.base_data = loader.base_data.model_copy(update={"resume": resume})

        assert builder.build().knowledge == ()

    def test_a_change_in_the_glossary_is_seen_at_once(self, add, builder, loader):
        add("Kotlin", times=2)
        builder.build()

        glossary = loader.base_data.glossary
        glossary = glossary.model_copy(update={"terms": [term for term in glossary.terms if term.id != "kotlin"]})
        loader.base_data = loader.base_data.model_copy(update={"glossary": glossary})

        assert builder.build().knowledge == ()

    def test_tools_and_practices_are_apart(self, add, builder):
        add("Kotlin e Jira", times=2)

        guide = builder.build()

        assert (counts(guide.knowledge), counts(guide.tools)) == ({"Kotlin": 2}, {"Jira": 2})

    def test_says_what_the_person_knows_that_is_close(self, add, builder):
        add("Django e Kotlin", times=2)

        close = {term.name: term.close_to for term in builder.build().knowledge}

        assert close == {"Django": ("Python",), "Kotlin": ()}

    def test_most_wanted_come_first(self, add, builder):
        add("Kotlin", times=2)
        add("PHP", times=3)

        assert [term.name for term in builder.build().knowledge] == ["PHP", "Kotlin"]


class TestFewJobs:
    def test_with_few_jobs_there_is_no_percentage(self, add, builder):
        add("Kotlin", times=2)
        add("PHP")

        guide = builder.build()

        assert guide.has_few_jobs
        assert counts(guide.knowledge) == {"Kotlin": 2}
        assert guide.percentage(guide.knowledge[0]) is None

    def test_with_enough_jobs_a_term_needs_three(self, add, builder):
        add("Kotlin", times=3)
        add("PHP", times=2)
        add("Nada", times=25)

        guide = builder.build()

        assert not guide.has_few_jobs
        assert counts(guide.knowledge) == {"Kotlin": 3}
        assert guide.percentage(guide.knowledge[0]) == 10

    def test_unknown_words_need_enough_jobs(self, add, builder):
        add("Kotlin com Metabase", times=29)
        assert builder.build().unknown_words == ()

        add("Kotlin com Metabase")
        assert counts(builder.build().unknown_words) == {"Metabase": 30}


class TestAreas:
    def test_a_job_of_two_areas_counts_in_both(self, add, builder):
        add("Kotlin", times=2)
        add("PHP", times=2, focus="dev + devops")

        assert [(area.id, area.jobs) for area in builder.build().areas] == [("dev", 4), ("devops", 2)]
        assert counts(builder.build("devops").knowledge) == {"PHP": 2}

    def test_an_unknown_area_means_all(self, add, builder):
        add("Kotlin", times=2)

        guide = builder.build("xx")

        assert (guide.area, guide.total) == ("", 2)


class TestJobsAsking:
    def test_are_the_counted_ones(self, add, builder):
        first = add("Kotlin", company="Acme", title="Dev")
        add("Kotlin", company="Acme", title="Dev")
        devops = add("Kotlin", focus="devops")
        add("PHP")

        assert builder.jobs_asking(term="kotlin") == {first.job_key, devops.job_key}
        assert builder.jobs_asking(term="kotlin", area="devops") == {devops.job_key}

    def test_by_word(self, add, builder):
        job = add("Kotlin com Metabase")
        add("Kotlin")

        assert builder.jobs_asking(word="metabase") == {job.job_key}

    def test_none_when_there_is_nothing_to_select(self, add, builder, loader):
        add("Kotlin")
        assert builder.jobs_asking() is None
        assert builder.jobs_asking(term="nao-existe") is None

        loader.base_data = None
        assert builder.jobs_asking(term="kotlin") is None

import json
from datetime import date, datetime, time
from pathlib import Path

import pytest

from job_applier.answering.form_answerer import FormAnswerer
from job_applier.config.json_model_loader import DataFileNotFoundError
from job_applier.models.company_response import ResponseStage
from job_applier.models.form_field import FieldKind
from job_applier.models.job_application import JobApplication, UnknownQuestion
from job_applier.reporting.daily_summary import DailySummary
from job_applier.onboarding.resume_builder import ProfileError
from job_applier.resume.saved_resumes import SavedResumes
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.company_responses import CompanyResponses
from job_applier.reporting.statistics import StatisticsBuilder
from job_applier.reporting.study_guide import StudyGuideBuilder
from job_applier.storage.blocking_question_repository import SqliteBlockingQuestionRepository
from job_applier.storage.question_fields import QuestionFields
from job_applier.storage.unknown_question_repository import SqliteUnknownQuestionRepository
from job_applier.storage.job_discovery_repository import SqliteJobDiscoveryRepository
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.report_refresher import ReportRefresher
from job_applier.storage.saved_job_search import SavedJobSearch
from job_applier.web.answer_book_editor import AnswerBookEditor
from job_applier.web.answer_effects import AnswerEffects
from job_applier.web.command_runner import RunnerError, RunProgress
from job_applier.web.web_app import WebApp
from tests.cover_letter.conftest import exporter, letters, make_letters  # noqa: F401 (fixtures)
from tests.storage.conftest import applications, database, pending_jobs, questions  # noqa: F401 (fixtures)

TODAY = date(2026, 12, 15)


def question(
    text: str, company: str = "Empresa X", kind: FieldKind | None = None, options: tuple[str, ...] = (),
    max_length: int | None = None,
) -> UnknownQuestion:
    moment = datetime(2026, 12, 15, 10)
    return UnknownQuestion(
        question=text, occurrences=2, last_company=company, last_title="Analista de RH", first_seen_at=moment,
        last_seen_at=moment, field_kind=kind, options=options, max_length=max_length,
    )


class FakeSummaryBuilder:
    def __init__(
        self, questions: tuple[UnknownQuestion, ...] = (), unconfirmed: tuple[JobApplication, ...] = (),
        to_check: tuple[JobApplication, ...] = (), inhire_pending: int = 0,
        manual_pending: int = 0, failed: tuple[JobApplication, ...] = (), without_response: int = 0, interviews: int = 0,
        answered: tuple[UnknownQuestion, ...] = (),
    ) -> None:
        self._answered = answered
        self._without_response = without_response
        self._interviews = interviews
        self._manual_pending = manual_pending
        self._failed = failed
        self._to_check = to_check
        self._inhire_pending = inhire_pending
        self._questions = questions
        self._unconfirmed = unconfirmed

    def build(self, day: date) -> DailySummary:
        return DailySummary(
            day=day, sent=(), seen=5, skipped=2, ready_to_send=1, manual_pending=self._manual_pending, inhire_pending=self._inhire_pending,
            inhire_question_pending=0, to_check=self._to_check, question_pending=len(self._questions), question_answered=0,
            inhire_question_answered=0,
            unconfirmed=self._unconfirmed, failed=self._failed, open_questions=self._questions,
            answered_questions=self._answered,
            without_response=self._without_response, responses={ResponseStage.INTERVIEW: self._interviews},
            responses_of_the_day=(),
        )


class FakeBaseDataLoader:
    def __init__(self, base_data=None) -> None:
        self._base_data = base_data

    def load(self):
        if self._base_data is None:
            raise DataFileNotFoundError("personal/cv_base.json")
        return self._base_data

    def load_with(self, answer_book):
        return self.load()


class FakeRunner:
    def __init__(self) -> None:
        self.started: list[tuple[str, int | None]] = []
        self.stopped = False
        self.busy = False

    def start(self, action_id: str, max_jobs: int | None = None) -> None:
        if self.busy:
            raise RunnerError("Já tem um comando rodando (Entrar no LinkedIn). Espere terminar ou aperte Parar.")
        self.started.append((action_id, max_jobs))

    def stop(self) -> None:
        self.stopped = True

    def progress(self, since: int = 0) -> RunProgress:
        lines = ("Abrindo o Firefox", "Vaga 1 de 20")
        return RunProgress(
            label="Buscar vagas e se candidatar", lines=lines[since:], next_line=2, running=True, exit_code=None,
            stopping=False,
        )


class FakeOnboarding:
    def __init__(self) -> None:
        self.imported: list[str] = []
        self.problems: list[str] = []
        self.missing_glossary = False

    def interview_text(self) -> str:
        if self.missing_glossary:
            raise DataFileNotFoundError("config/termos.json")
        return "Você vai me entrevistar <com calma>."

    def import_profile(self, content: str):
        if self.problems:
            raise ProfileError(self.problems)
        self.imported.append(content)


@pytest.fixture
def onboarding() -> FakeOnboarding:
    return FakeOnboarding()


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def answers_path(tmp_path, answer_book_data):
    path = tmp_path / "respostas.json"
    path.write_text(json.dumps(answer_book_data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def make_app(
    answers_path, example_base_data, runner, onboarding, letters, applications, database, pending_jobs, tmp_path,
):  # noqa: F811
    default_letters = letters
    questions_repository = SqliteUnknownQuestionRepository(database)

    def answerer_for(book) -> FormAnswerer:
        return FormAnswerer(book, example_base_data.resume, example_base_data.glossary)

    def make(
        questions=(), base_data=example_base_data, unconfirmed=(), to_check=(), letters=default_letters,
        inhire_pending=0, manual_pending=0, failed=(), busy=False, without_response=0, interviews=0,
        answered=(),
    ) -> WebApp:
        loader = FakeBaseDataLoader(base_data)
        report = ReportRefresher(lambda: None, is_busy=lambda: busy)

        def now() -> datetime:
            return datetime.combine(TODAY, time(9))

        return WebApp(
            loader,
            FakeSummaryBuilder(
                questions, unconfirmed, to_check, inhire_pending, manual_pending, failed, without_response, interviews,
                answered,
            ),
            AnswerBookEditor(answers_path, loader), runner, onboarding, Path("D:/dados/jhenyfer"), letters,
            SavedJobSearch(applications), applications, SavedResumes(tmp_path),
            JobMarker(SqliteJobMarkingRepository(database), applications, report, is_busy=lambda: busy, now=now),
            CompanyResponses(SqliteCompanyResponseRepository(database), applications, report, now=now),
            StatisticsBuilder(applications, SqliteJobDiscoveryRepository(database)),
            StudyGuideBuilder(applications, loader),
            pending_jobs,
            QuestionFields(questions_repository, SqliteBlockingQuestionRepository(database)),
            AnswerEffects(applications, pending_jobs, answerer_for),
            is_busy=lambda: busy,
            today=lambda: TODAY,
        )

    return make

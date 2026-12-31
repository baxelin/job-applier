from dataclasses import replace
from datetime import date, datetime

import pytest

from job_applier.models.company_response import ResponseStage
from job_applier.models.form_field import FieldKind
from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.reporting.daily_report_text import DailyReportText
from job_applier.reporting.daily_summary import DailySummaryBuilder
from job_applier.storage.company_responses import CompanyResponses, ResponseDraft
from job_applier.storage.company_response_repository import SqliteCompanyResponseRepository
from job_applier.storage.job_marker import JobMarker
from job_applier.storage.job_marking_repository import SqliteJobMarkingRepository
from job_applier.storage.report_refresher import ReportRefresher
from tests.factories import text_field, tracker_for
from tests.storage.conftest import application

DAY = date(2026, 11, 19)
TODAY = datetime(2026, 11, 19, 10, 0)
YESTERDAY = datetime(2026, 11, 18, 10, 0)


def save(applications, job_id: str, created_at: datetime = TODAY, **changes):
    url = f"https://www.linkedin.com/jobs/view/{job_id}/"
    return applications.save(
        application(
            job_key=url,
            url=url,
            company=f"Empresa {job_id}",
            created_at=created_at,
            updated_at=created_at,
            **{"apply_type": "candidatura_simplificada", **changes},
        )
    )


@pytest.fixture
def builder(applications, questions, database, pending_jobs) -> DailySummaryBuilder:
    return DailySummaryBuilder(applications, questions, SqliteCompanyResponseRepository(database), pending_jobs)


class TestDailySummaryBuilder:
    def test_counts_what_happened_on_the_day(self, builder, applications):
        save(applications, "1", status=ApplicationStatus.APPLIED, applied_at=TODAY)
        save(applications, "2", status=ApplicationStatus.SKIPPED, resume_path=None)
        save(applications, "3")
        save(applications, "4", created_at=YESTERDAY, status=ApplicationStatus.APPLIED, applied_at=YESTERDAY)

        summary = builder.build(DAY)

        assert [item.company for item in summary.sent] == ["Empresa 1"]
        assert (summary.seen, summary.with_resume, summary.skipped) == (3, 2, 1)

    def test_a_job_the_person_discarded_is_not_one_the_filters_skipped(self, builder, applications, database):
        job = save(applications, "1")
        marker = JobMarker(
            SqliteJobMarkingRepository(database), applications,
            ReportRefresher(lambda: None, is_busy=lambda: False), is_busy=lambda: False, now=lambda: TODAY,
        )

        marker.mark(str(job.id), job.version, MarkingAction.DISCARDED)

        summary = builder.build(DAY)
        assert (summary.seen, summary.with_resume, summary.skipped, summary.ready_to_send) == (1, 1, 0, 0)

    def test_pending_work_comes_from_every_day(self, builder, applications):
        save(applications, "1", created_at=YESTERDAY)
        save(applications, "2", created_at=YESTERDAY, status=ApplicationStatus.MANUAL_APPLICATION_PENDING)
        save(applications, "3", created_at=YESTERDAY, status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        save(applications, "4", created_at=YESTERDAY, status=ApplicationStatus.FAILED)

        summary = builder.build(DAY)

        assert (summary.ready_to_send, summary.manual_pending, summary.question_pending) == (1, 1, 1)
        assert [item.company for item in summary.failed] == ["Empresa 4"]

    def test_jobs_without_a_known_apply_button_are_apart_from_the_company_site_ones(self, builder, applications):
        manual = {"created_at": YESTERDAY, "status": ApplicationStatus.MANUAL_APPLICATION_PENDING}
        save(applications, "1", apply_type="desconhecido", **manual)
        save(applications, "2", apply_type="site_externo", **manual)

        summary = builder.build(DAY)

        assert [item.company for item in summary.to_check] == ["Empresa 1"]
        assert (summary.manual_pending, summary.ready_to_send) == (1, 0)

    def test_inhire_jobs_are_apart_because_the_robot_helps_with_them(self, builder, applications):
        inhire = {"apply_type": "site_externo", "external_apply_url": "https://exemplo.inhire.app/vagas/1"}
        save(applications, "1", status=ApplicationStatus.MANUAL_APPLICATION_PENDING, **inhire)
        save(applications, "2", status=ApplicationStatus.UNKNOWN_QUESTION_PENDING, **inhire)
        save(applications, "3", status=ApplicationStatus.MANUAL_APPLICATION_PENDING, apply_type="site_externo")

        summary = builder.build(DAY)

        assert (summary.inhire_pending, summary.manual_pending) == (1, 1)
        assert (summary.inhire_question_pending, summary.question_pending) == (1, 0)
        assert "1 na InHire" in DailyReportText().render(summary)

    def test_unconfirmed_submissions_wait_for_a_check_whatever_the_day(self, builder, applications):
        save(applications, "1", created_at=YESTERDAY, status=ApplicationStatus.SUBMISSION_STARTED)

        summary = builder.build(DAY)

        assert [item.company for item in summary.unconfirmed] == ["Empresa 1"]
        assert (summary.ready_to_send, summary.failed) == (0, ())

    def test_lists_only_the_questions_that_still_block_a_job(self, builder, applications, questions):
        pending = save(applications, "1", status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        sent = save(applications, "2", status=ApplicationStatus.APPLIED, applied_at=TODAY)
        questions.register("Ainda trava", pending.id, TODAY)
        questions.register("Já resolvida por uma regra", sent.id, TODAY)

        assert [question.question for question in builder.build(DAY).open_questions] == ["Ainda trava"]

    def test_questions_answered_in_the_latest_attempt_are_not_listed(self, builder, applications, questions, tmp_path):
        job = save(applications, "1")
        tracker = tracker_for(tmp_path, now=lambda: YESTERDAY)
        tracker.record_unknown_questions(
            job, [text_field("Respondida depois por uma regra"), text_field("Ainda sem resposta")]
        )
        tracker_for(tmp_path, now=lambda: TODAY).record_unknown_questions(job, [text_field("Ainda sem resposta")])

        assert [question.question for question in builder.build(DAY).open_questions] == ["Ainda sem resposta"]


    def test_an_answered_question_no_longer_waits_for_the_person(self, builder, applications, tmp_path):
        tracker = tracker_for(tmp_path, now=lambda: TODAY)
        tracker.record_unknown_questions(
            save(applications, "1"), [text_field("Qual a sua pretensão salarial?"), text_field("Ainda sem resposta")]
        )

        summary = builder.build(DAY)

        assert [question.question for question in summary.open_questions] == ["Ainda sem resposta"]
        assert [question.question for question in summary.answered_questions] == ["Qual a sua pretensão salarial?"]
        assert (summary.question_answered, summary.question_waiting) == (0, 1)
        text = DailyReportText().render(summary)
        assert "Perguntas já respondidas, esperando nova tentativa: 1" in text
        assert '"Qual a sua pretensão salarial?"' not in text and '"Ainda sem resposta"' in text


class TestDailyReportText:
    def test_shows_sent_jobs_pending_work_and_blocking_questions(self, builder, applications, questions):
        save(applications, "1", status=ApplicationStatus.APPLIED, applied_at=TODAY, title="Dev Python")
        save(applications, "2", status=ApplicationStatus.FAILED, title="Dev Java")
        pending = save(applications, "3", status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        questions.register("Você tem CNH?", pending.id, YESTERDAY)
        questions.register("Você tem CNH?", pending.id, TODAY)
        questions.register("Por que nós?", pending.id, TODAY)

        text = DailyReportText().render(builder.build(DAY))

        assert "Resumo de 19/11/2026" in text
        assert "Enviadas: 1\n  - Empresa 1: Dev Python" in text
        assert "Vagas novas: 3 (3 com CV, 0 ignoradas)" in text
        assert "1 com erro" in text and "Empresa 2: Dev Java" in text
        assert "1 pendentes de pergunta" in text
        assert '"Você tem CNH?" (2x, última: Empresa 3)\n' in text
        assert '"Por que nós?" (1x, última: Empresa 3) [nova]' in text
        assert "para você se candidatar" not in text

    def test_shows_where_to_check_an_unconfirmed_submission(self, builder, applications):
        save(applications, "1", status=ApplicationStatus.SUBMISSION_STARTED, title="Dev Python")

        text = DailyReportText().render(builder.build(DAY))

        assert "1 com envio sem confirmação: conferir no site" in text
        assert "Empresa 1: Dev Python (https://www.linkedin.com/jobs/view/1/)" in text
        assert "com erro" not in text

    def test_shows_where_to_check_a_job_without_a_known_apply_button(self, builder, applications):
        save(
            applications, "1", status=ApplicationStatus.MANUAL_APPLICATION_PENDING, apply_type="desconhecido",
            title="Dev Python",
        )

        text = DailyReportText().render(builder.build(DAY))

        assert "1 sem botão de candidatura reconhecido" in text
        assert "Empresa 1: Dev Python (https://www.linkedin.com/jobs/view/1/)" in text
        assert "para você se candidatar" not in text

    def test_marks_the_questions_that_can_only_be_answered_on_linkedin(self, builder, applications, questions):
        pending = save(applications, "1", status=ApplicationStatus.UNKNOWN_QUESTION_PENDING)
        questions.register("Cidade?", pending.id, TODAY, FieldKind.TYPEAHEAD)

        assert '"Cidade?" (1x, última: Empresa 1) [nova] [só no LinkedIn]' in DailyReportText().render(builder.build(DAY))

    def test_says_when_nothing_is_waiting(self, builder):
        text = DailyReportText().render(builder.build(DAY))

        assert "Enviadas: 0" in text
        assert "Nada esperando por você." in text
        assert "Perguntas" not in text


class TestCompanyResponses:
    @pytest.fixture
    def respond(self, applications, database):
        report = ReportRefresher(lambda: None, is_busy=lambda: False)
        responses = CompanyResponses(SqliteCompanyResponseRepository(database), applications, report, now=lambda: TODAY)

        def run(job, stage, day=DAY):
            responses.add(str(job.id), responses.open(str(job.id)).version, ResponseDraft(stage, day))

        return run

    def test_counts_each_job_once_by_its_latest_response(self, builder, applications, respond):
        sent = {"status": ApplicationStatus.APPLIED}
        save(applications, "1", **sent)
        job = save(applications, "2", **sent)
        save(applications, "3")
        before = builder.build(DAY)
        respond(job, ResponseStage.INTERVIEW, YESTERDAY.date())
        respond(job, ResponseStage.OFFER)

        summary = builder.build(DAY)

        assert (before.without_response, before.has_responses) == (2, False)
        assert "Retorno das empresas" not in DailyReportText().render(before)
        assert summary.without_response == 1
        assert {stage for stage, count in summary.responses.items() if count == 1} == {ResponseStage.OFFER}
        assert [item.stage for _, item in summary.responses_of_the_day] == [ResponseStage.OFFER]
        text = DailyReportText().render(summary)
        assert "  - Proposta: 1\n  - Sem retorno: 1" in text and "Empresa 2: Dev Júnior (Proposta)" in text
        assert replace(
            summary, without_response=2, responses=before.responses, responses_of_the_day=()
        ) == before

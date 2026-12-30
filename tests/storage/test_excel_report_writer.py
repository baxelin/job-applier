from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from job_applier.models.company_response import CompanyResponse
from job_applier.models.job_application import ApplicationStatus, MarkingAction, ScanRun, UnknownQuestion
from job_applier.storage.excel_report_writer import ExcelReportWriter, SpreadsheetLockedError
from tests.storage.conftest import MOMENT, application

QUESTION = UnknownQuestion(
    question="Você tem CNH?",
    occurrences=2,
    last_company="Empresa X",
    last_title="Dev Júnior",
    first_seen_at=MOMENT,
    last_seen_at=datetime(2026, 10, 30, 9, 0),
)


@pytest.fixture
def writer(tmp_path) -> ExcelReportWriter:
    return ExcelReportWriter(tmp_path / "data" / "candidaturas.xlsx", project_root=tmp_path)


class TestExcelReportWriter:
    def test_writes_applications_sheet_with_headers_and_values(self, writer, tmp_path):
        writer.write([application()], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert headers[:5] == ["Data", "Empresa", "Vaga", "Local", "Status"]
        assert row["Data"].value == MOMENT
        assert row["Status"].value == "CV gerado"
        assert row["Aderência"].value == 0.75 and row["Aderência"].number_format == "0%"
        assert row["Tem"].value == "Python, Docker"
        assert row["Área recusada"].value == "Não"

    def test_a_discarded_job_is_not_called_skipped(self, writer, tmp_path):
        writer.write([application(status=ApplicationStatus.SKIPPED, marking=MarkingAction.DISCARDED)], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        assert sheet["E2"].value == "Descartada por você"

    def test_links_resume_relative_to_the_spreadsheet_and_job_url(self, writer, tmp_path):
        writer.write([application()], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert row["CV"].value == "2026-10-29_Empresa-X_Dev-Junior.pdf"
        assert row["CV"].hyperlink.target == "cvs/2026-10-29_Empresa-X_Dev-Junior.pdf"
        assert row["Link da vaga"].hyperlink.target == "https://www.linkedin.com/jobs/view/1/"

    def test_writes_unknown_questions_sheet(self, writer, tmp_path):
        writer.write([], [QUESTION])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Perguntas"]
        assert [cell.value for cell in sheet[2]][:3] == ["Você tem CNH?", 2, "Empresa X - Dev Júnior"]

    def test_freezes_header_and_enables_filters(self, writer, tmp_path):
        writer.write([application()], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        assert sheet.freeze_panes == "A2"
        assert sheet.auto_filter.ref == "A1:V2"

    def test_shows_external_job_ready_to_apply(self, writer, tmp_path):
        pending = application(
            status="pendente_aplicar_manualmente",
            apply_type="site_externo",
            external_apply_url="https://empresa.example/vaga",
        )

        writer.write([pending], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert row["Status"].value == "Pendente – aplicar manualmente"
        assert row["Candidatura"].value == "Site da empresa"
        assert row["Link para aplicar"].value == "Abrir"
        assert row["Link para aplicar"].hyperlink.target == "https://empresa.example/vaga"
        assert row["CV"].hyperlink.target == "cvs/2026-10-29_Empresa-X_Dev-Junior.pdf"

    def test_leaves_the_apply_link_empty_for_other_jobs(self, writer, tmp_path):
        writer.write([application()], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert row["Link para aplicar"].value is None and row["Link para aplicar"].hyperlink is None

    @pytest.mark.parametrize(
        ("url", "platform"),
        [
            ("https://empresa.gupy.io/job/eyJqb2JJZCI6MX0=?jobBoardSource=linkedin", "Gupy"),
            ("https://empresa.inhire.app/vagas/0e98b2c5/dev-junior?source=linkedin", "InHire"),
        ],
    )
    def test_highlights_preferred_recruiting_platform(self, writer, tmp_path, url, platform):
        pending = application(
            status="pendente_aplicar_manualmente", apply_type="site_externo", external_apply_url=url
        )

        writer.write([pending], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert headers.index("Plataforma") == headers.index("Link para aplicar") + 1
        assert row["Plataforma"].value == platform
        assert row["Plataforma"].fill.fgColor.rgb.endswith("C6EFCE")

    @pytest.mark.parametrize(
        ("changes", "platform"),
        [
            ({"apply_type": "site_externo", "external_apply_url": "https://job-boards.greenhouse.io/x/1"}, "Greenhouse"),
            ({"apply_type": "site_externo", "external_apply_url": "https://careers.cargill.com/job/1"}, "careers.cargill.com"),
            ({"apply_type": "candidatura_simplificada"}, "LinkedIn"),
            ({"apply_type": "site_externo"}, None),
            ({}, None),
        ],
    )
    def test_shows_every_platform_without_highlighting_the_others(self, writer, tmp_path, changes, platform):
        writer.write([application(**changes)], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert row["Plataforma"].value == platform and row["Plataforma"].fill.fill_type is None

    def test_shows_linkedin_details_and_skipped_jobs_without_resume(self, writer, tmp_path):
        skipped = application(
            resume_path=None,
            status="ignorada",
            notes="Vaga de suporte",
            apply_type="candidatura_simplificada",
            applicants=120,
            posted_on=date(2026, 10, 27),
        )

        writer.write([skipped], [])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Vagas"]
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2], strict=True)}
        assert row["Status"].value == "Ignorada"
        assert row["Observação"].value == "Vaga de suporte"
        assert row["Candidatura"].value == "Candidatura simplificada"
        assert row["Candidatos"].value == 120
        assert row["Publicada em"].value == datetime(2026, 10, 27)
        assert row["CV"].value is None and row["CV"].hyperlink is None

    def test_writes_scan_runs_sheet(self, writer, tmp_path):
        run = ScanRun(
            started_at=MOMENT,
            finished_at=datetime(2026, 10, 29, 11, 0),
            status="interrompida",
            reason="Captcha",
            jobs_seen=4,
            jobs_recorded=3,
        )

        writer.write([], [], [run])

        sheet = load_workbook(tmp_path / "data" / "candidaturas.xlsx")["Execuções"]
        assert [cell.value for cell in sheet[2]][2:] == ["Interrompida", "Captcha", 4, 3]

    def test_reports_locked_spreadsheet_and_leaves_no_temporary_file(self, writer, tmp_path):
        (tmp_path / "data" / "candidaturas.xlsx").mkdir(parents=True)

        with pytest.raises(SpreadsheetLockedError, match="aberta no Excel"):
            writer.write([application()], [])

        assert list((tmp_path / "data").glob("~*")) == []


class TestCompanyResponses:
    def test_shows_the_current_one_and_the_whole_history(self, writer, tmp_path):
        first, last = (
            CompanyResponse(
                id=index, application_id=1, stage=stage, responded_on=date(2026, 12, index), notes=notes,
                created_at=MOMENT, updated_at=MOMENT,
            )
            for index, stage, notes in ((1, "entrevista", "=1+1"), (2, "recusa", None))
        )

        writer.write([application(id=1, response=last), application(id=2, company="=2+2")], [], (), [first, last])

        book = load_workbook(tmp_path / "data" / "candidaturas.xlsx")
        jobs, history = book["Vagas"], book["Retornos"]
        assert [cell.value for cell in jobs[1]][4:7] == ["Status", "Retorno", "Data do retorno"]
        assert (jobs["F2"].value, jobs["G2"].value) == ("Recusa", datetime(2026, 12, 2))
        assert (jobs["F3"].value, jobs["B3"].value, jobs["B3"].data_type) == (None, "=2+2", "s")
        assert [cell.value for cell in history[2]] == [
            datetime(2026, 12, 1), "Empresa X", "Dev Júnior", "Entrevista", "=1+1",
        ]
        assert history["E2"].data_type == "s" and history["D3"].value == "Recusa"

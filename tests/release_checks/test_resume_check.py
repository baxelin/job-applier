import re
from html import unescape

import pytest

from job_applier.config.job_file_reader import JobFileReader
from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator
from release_checks.release_check_error import ReleaseCheckError
from release_checks.resume_check import ResumeCheck
from tests.conftest import PROJECT_ROOT
from tests.release_checks.conftest import FakeProgram, pdf_with

RESUME_TEXT = "\n".join(ResumeCheck.EXPECTED_TEXTS)


def check_with(*pdfs: bytes) -> tuple[ResumeCheck, FakeProgram]:
    def save(folder):
        (folder / "data" / "cvs").mkdir(parents=True)
        for number, pdf in enumerate(pdfs):
            (folder / "data" / "cvs" / f"cv_{number}.pdf").write_bytes(pdf)

    program = FakeProgram(save)
    return ResumeCheck(program, PROJECT_ROOT), program


class TestResumeCheck:
    def test_accepts_the_expected_resume(self, workspace):
        check, program = check_with(pdf_with(RESUME_TEXT))

        assert "Skia/PDF" in check.run(workspace)
        [(command, job_file)] = program.commands
        assert command == "cv" and job_file.endswith("vaga.txt")

    def test_uses_only_the_example_data(self, workspace):
        check, _ = check_with(pdf_with(RESUME_TEXT))

        check.run(workspace)

        examples = PROJECT_ROOT / "personal"
        [folder] = workspace.iterdir()
        for name in ("cv_base", "respostas"):
            assert (folder / "personal" / f"{name}.json").read_bytes() == (examples / f"{name}.example.json").read_bytes()

    def test_line_breaks_and_ligatures_do_not_matter(self, workspace):
        check, _ = check_with(pdf_with(RESUME_TEXT.replace(" ", "\n")))

        check.run(workspace)

    def test_fails_without_a_pdf(self, workspace):
        with pytest.raises(ReleaseCheckError, match="exatamente um PDF.*0"):
            check_with()[0].run(workspace)

    @pytest.mark.parametrize("broken", [b"", b"<html>erro</html>", pdf_with(RESUME_TEXT)[:300]])
    def test_fails_when_the_pdf_does_not_open(self, workspace, broken):
        with pytest.raises(ReleaseCheckError, match="não abre"):
            check_with(broken)[0].run(workspace)

    def test_fails_with_a_blank_pdf(self, workspace):
        with pytest.raises(ReleaseCheckError, match="MARIA EXEMPLO"):
            check_with(pdf_with(""))[0].run(workspace)

    @pytest.mark.parametrize("missing", ResumeCheck.EXPECTED_TEXTS)
    def test_fails_naming_the_text_that_is_missing(self, workspace, missing):
        with pytest.raises(ReleaseCheckError, match=re.escape(missing)):
            check_with(pdf_with(RESUME_TEXT.replace(missing, "")))[0].run(workspace)

    def test_fails_when_the_pdf_did_not_come_from_a_browser(self, workspace):
        """No computador de quem usa o .exe não há Pango: um PDF do WeasyPrint não provaria nada."""
        with pytest.raises(ReleaseCheckError, match="WeasyPrint 70"):
            check_with(pdf_with(RESUME_TEXT, producer="WeasyPrint 70.0"))[0].run(workspace)

    def test_the_example_data_really_produces_the_expected_texts(self, example_base_data, tmp_path):
        """Mudança nos dados de exemplo aparece aqui, e não só na hora de publicar."""
        generator = ResumeGenerator(example_base_data, ResumeArchive(tmp_path))
        job = JobFileReader().read(PROJECT_ROOT / ResumeCheck.JOB_FILE)

        html = unescape(re.sub(r"<[^>]+>", "", generator.render(generator.evaluate(job))))

        assert ResumeCheck.missing_texts(html) == []

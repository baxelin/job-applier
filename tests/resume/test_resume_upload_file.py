import pytest

from job_applier.resume.resume_archive import ResumeArchive
from job_applier.resume.resume_generator import ResumeGenerator
from job_applier.resume.resume_upload_file import MissingResumeError, ResumeUploadFileLoader
from tests.storage.conftest import application


@pytest.fixture
def loader(example_base_data, tmp_path) -> ResumeUploadFileLoader:
    pdf = tmp_path / "data" / "cvs" / "2026-10-29_Empresa-X_Dev-Junior.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF-fake")
    generator = ResumeGenerator(
        example_base_data, ResumeArchive(tmp_path / "data" / "cvs"), exporter=FakePdfExporter()
    )
    return ResumeUploadFileLoader(tmp_path, example_base_data.resume.contact, generator)


class FakePdfExporter:
    def export(self, html: str) -> bytes:
        return b"%PDF-novo"


class TestResumeUploadFileLoader:
    def test_reads_the_pdf_of_the_job_with_the_neutral_name(self, loader):
        upload = loader.load(application(locale="pt"))

        assert upload.name.startswith("Curriculo_")
        assert "Empresa" not in upload.name
        assert upload.content == b"%PDF-fake"

    def test_name_follows_the_language_of_the_job(self, loader):
        assert loader.load(application(locale="en")).name.startswith("Resume_")

    def test_job_without_resume_is_an_error(self, loader):
        with pytest.raises(MissingResumeError):
            loader.load(application(resume_path=None))

    @pytest.mark.parametrize("path", ["data/cvs/apagado.pdf", "data/cvs"], ids=["sumiu", "nao-abre"])
    def test_pdf_that_cannot_be_read_is_reported(self, loader, path):
        with pytest.raises(MissingResumeError, match="sumiu ou não abre"):
            loader.load(application(resume_path=path))

    def test_regenerates_from_the_saved_description_without_overwriting(self, loader, tmp_path):
        path = loader.regenerate(application(description="Vaga com Python e Docker."))

        assert path.read_bytes() == b"%PDF-novo"
        assert len(list((tmp_path / "data" / "cvs").iterdir())) == 2

    def test_without_the_description_there_is_nothing_to_regenerate_from(self, loader):
        with pytest.raises(MissingResumeError, match="não tem a descrição"):
            loader.regenerate(application(description=None))

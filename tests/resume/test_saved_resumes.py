import pytest

from job_applier.resume.saved_resumes import SavedResumes
from job_applier.resume.resume_upload_file import MissingResumeError
from tests.storage.conftest import application

PDF = b"%PDF-1.7 curriculo"


@pytest.fixture
def resumes(tmp_path) -> SavedResumes:
    files = {
        "data/cvs/a.pdf": PDF,
        "data/cvs/texto.txt": PDF,
        "data/cvs/falso.pdf": b"<script>",
        "data/cvs-outra/a.pdf": PDF,
        "personal/cv_base.json": b"{}",
        "personal/segredo.pdf": PDF,
    }
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(content)
    return SavedResumes(tmp_path)


@pytest.mark.parametrize("path", ["data/cvs/a.pdf", r"data\cvs\a.pdf"])
def test_reads_a_pdf_from_the_history(resumes, path):
    job = application(resume_path=path)

    assert resumes.has(job) and resumes.read(job) == PDF


@pytest.mark.parametrize(
    "path",
    [
        None,
        "data/cvs/sumiu.pdf",
        "data/cvs",
        "data/cvs/texto.txt",
        "data/cvs/falso.pdf",
        "data/cvs/../../personal/segredo.pdf",
        "data/cvs-outra/a.pdf",
        "personal/segredo.pdf",
        "personal/cv_base.json",
        "//servidor/pasta/a.pdf",
        r"\\servidor\pasta\a.pdf",
        "C:/Windows/a.pdf",
        "/etc/a.pdf",
        "data/cvs/a\0.pdf",
    ],
)
def test_refuses_anything_else(resumes, path):
    job = application(resume_path=path)

    with pytest.raises(MissingResumeError):
        resumes.read(job)


def test_refuses_an_absolute_path_even_inside_the_folder(resumes, tmp_path):
    assert not resumes.has(application(resume_path=str(tmp_path / "data" / "cvs" / "a.pdf")))


def test_refuses_a_link_that_leaves_the_folder(resumes, tmp_path):
    try:
        (tmp_path / "data" / "cvs" / "atalho.pdf").symlink_to(tmp_path / "personal" / "segredo.pdf")
    except OSError:
        pytest.skip("O Windows não deixou criar o atalho.")

    assert not resumes.has(application(resume_path="data/cvs/atalho.pdf"))

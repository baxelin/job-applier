import pytest

from job_applier.models.recruiting_platform import RecruitingPlatform


class TestRecruitingPlatform:
    @pytest.mark.parametrize(
        ("url", "platform"),
        [
            (
                "https://viceri-vagas.gupy.io/job/eyJqb2JJZCI6MTI3ODU1MTl9?jobBoardSource=linkedin",
                RecruitingPlatform.GUPY,
            ),
            ("https://stefanini.gupy.io/jobs/12861027?jobBoardSource=linkedin", RecruitingPlatform.GUPY),
            (
                "https://sidia.inhire.app/sidia/vagas/03193d72/estagio-em-desenvolvimento?source=linkedin",
                RecruitingPlatform.INHIRE,
            ),
            ("https://WEBMOTORS.INHIRE.APP/vagas/c6f4b509/dev-jr", RecruitingPlatform.INHIRE),
        ],
    )
    def test_recognizes_platform_by_company_subdomain(self, url, platform):
        assert RecruitingPlatform.of(url) is platform

    @pytest.mark.parametrize(
        "url",
        [
            None,
            "",
            "https://job-boards.greenhouse.io/empresa/jobs/1",
            "https://www.linkedin.com/jobs/view/1/",
            "https://notgupy.io/vaga",
            "https://empresa.example/?ref=gupy.io",
        ],
    )
    def test_ignores_other_sites(self, url):
        assert RecruitingPlatform.of(url) is None

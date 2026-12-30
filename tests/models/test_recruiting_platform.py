import pytest

from job_applier.models.recruiting_platform import RecruitingPlatform, RecruitingPlatformCatalog


class TestRecruitingPlatformCatalog:
    @pytest.mark.parametrize(
        ("url", "name"),
        [
            ("https://viceri-vagas.gupy.io/job/eyJqb2JJZCI6MTI3ODU1MTl9?jobBoardSource=linkedin", "Gupy"),
            ("https://stefanini.gupy.io/jobs/12861027?jobBoardSource=linkedin", "Gupy"),
            ("https://sidia.inhire.app/sidia/vagas/03193d72/estagio?source=linkedin", "InHire"),
            ("https://WEBMOTORS.INHIRE.APP/vagas/c6f4b509/dev-jr", "InHire"),
            ("https://job-boards.greenhouse.io/empresa/jobs/1", "Greenhouse"),
            ("https://grnh.se/abc123", "Greenhouse"),
            ("https://hp.wd5.myworkdayjobs.com/pt-BR/ExternalCareerSite/job/1", "Workday"),
            ("https://ac2logistica.vagas.solides.com.br/vaga/1", "Sólides"),
            ("https://www.vagas.com.br/vagas/v1", "Vagas.com"),
            ("https://pulse.pandape.infojobs.com.br/Detail/1", "Pandapé"),
            ("https://www.linkedin.com/jobs/view/1/", "LinkedIn"),
        ],
    )
    def test_recognizes_known_platform_by_domain(self, url, name):
        assert RecruitingPlatformCatalog.of(url).name == name

    def test_only_gupy_and_inhire_are_preferred(self):
        preferred = [platform.name for platform in RecruitingPlatformCatalog.KNOWN if platform.preferred]

        assert preferred == ["Gupy", "InHire"]

    @pytest.mark.parametrize(
        ("url", "name"),
        [
            ("https://careers.cargill.com/pt/job/1", "careers.cargill.com"),
            ("https://www.amazon.jobs/pt/jobs/1", "amazon.jobs"),
            ("https://notgupy.io/vaga", "notgupy.io"),
            ("https://empresa.example/?ref=gupy.io", "empresa.example"),
        ],
    )
    def test_shows_the_domain_of_sites_outside_the_catalog(self, url, name):
        platform = RecruitingPlatformCatalog.of(url)

        assert platform.name == name and not platform.preferred

    @pytest.mark.parametrize("url", [None, "", "nao-e-um-link"])
    def test_has_no_platform_without_a_link(self, url):
        assert RecruitingPlatformCatalog.of(url) is None

    def test_matches_whole_domain_labels(self):
        platform = RecruitingPlatform(name="Gupy", domains=("gupy.io",))

        assert platform.hosts("gupy.io") and platform.hosts("empresa.gupy.io")
        assert not platform.hosts("notgupy.io")


def test_a_malformed_address_has_no_platform():
    assert RecruitingPlatformCatalog.of("http://[") is None

from typing import ClassVar
from urllib.parse import urlsplit

from job_applier.models.base import NonEmptyText, StrictModel


class RecruitingPlatform(StrictModel):
    """Plataforma onde a candidatura é feita, reconhecida pelo domínio do link de candidatura.

    Cada empresa costuma ter um subdomínio próprio (empresa.gupy.io, empresa.wd3.myworkdayjobs.com),
    então vale o final do domínio.
    """

    name: NonEmptyText
    domains: tuple[str, ...] = ()
    preferred: bool = False

    def hosts(self, host: str) -> bool:
        return any(host == domain or host.endswith(f".{domain}") for domain in self.domains)


class RecruitingPlatformCatalog:
    """Plataformas conhecidas. Um site fora da lista aparece pelo próprio domínio (sem "www.")."""

    LINKEDIN: ClassVar = RecruitingPlatform(name="LinkedIn", domains=("linkedin.com",))
    INHIRE: ClassVar = RecruitingPlatform(name="InHire", domains=("inhire.app",), preferred=True)
    KNOWN: ClassVar = (
        RecruitingPlatform(name="Gupy", domains=("gupy.io",), preferred=True),
        INHIRE,
        LINKEDIN,
        RecruitingPlatform(name="Sólides", domains=("solides.com.br",)),
        RecruitingPlatform(name="Greenhouse", domains=("greenhouse.io", "grnh.se")),
        RecruitingPlatform(name="Workday", domains=("myworkdayjobs.com",)),
        RecruitingPlatform(name="Ashby", domains=("ashbyhq.com",)),
        RecruitingPlatform(name="Lever", domains=("lever.co",)),
        RecruitingPlatform(name="SmartRecruiters", domains=("smartrecruiters.com",)),
        RecruitingPlatform(name="Workable", domains=("workable.com",)),
        RecruitingPlatform(name="Quickin", domains=("quickin.io",)),
        RecruitingPlatform(name="Abler", domains=("abler.in",)),
        RecruitingPlatform(name="Senior", domains=("senior.com.br",)),
        RecruitingPlatform(name="Pandapé", domains=("pandape.infojobs.com.br",)),
        RecruitingPlatform(name="Factorial", domains=("factorialhr.com", "factorialhr.com.br")),
        RecruitingPlatform(name="RH Gestor", domains=("rhgestor.com.br",)),
        RecruitingPlatform(name="Enlizt", domains=("enlizt.me", "enliztjob.app.link")),
        RecruitingPlatform(name="Recrut.ai", domains=("recrut.ai",)),
        RecruitingPlatform(name="Recruta Simples", domains=("recrutasimples.com.br",)),
        RecruitingPlatform(name="Reachr", domains=("reachr.com.br",)),
        RecruitingPlatform(name="Compleo", domains=("compleo.app",)),
        RecruitingPlatform(name="TOTVS", domains=("totvs.app",)),
        RecruitingPlatform(name="iziRH", domains=("izirh.io",)),
        RecruitingPlatform(name="Bizneo", domains=("bizneo.cloud",)),
        RecruitingPlatform(name="Pinpoint", domains=("pinpointhq.com",)),
        RecruitingPlatform(name="Talentsoft", domains=("talent-soft.com",)),
        RecruitingPlatform(name="Cornerstone", domains=("csod.com",)),
        RecruitingPlatform(name="Oracle", domains=("oraclecloud.com",)),
        RecruitingPlatform(name="Recruit CRM", domains=("recruitcrm.io",)),
        RecruitingPlatform(name="Pipefy", domains=("pipefy.com",)),
        RecruitingPlatform(name="GeekHunter", domains=("geekhunter.com",)),
        RecruitingPlatform(name="Vagas.com", domains=("vagas.com.br",)),
        RecruitingPlatform(name="Catho", domains=("catho.com.br",)),
        RecruitingPlatform(name="Empregos.com.br", domains=("empregos.com.br",)),
        RecruitingPlatform(name="Google Forms", domains=("forms.gle", "docs.google.com")),
    )
    _WWW_PREFIX = "www."

    @classmethod
    def of(cls, url: str | None) -> RecruitingPlatform | None:
        host = cls._host_of(url)
        if not host:
            return None
        known = next((platform for platform in cls.KNOWN if platform.hosts(host)), None)
        return known or RecruitingPlatform(name=host.removeprefix(cls._WWW_PREFIX), domains=(host,))

    @staticmethod
    def _host_of(url: str | None) -> str:
        """Vazio também para um endereço malformado, que veio da internet e não pode derrubar a planilha nem o painel."""
        try:
            return (urlsplit(url).hostname or "") if url else ""
        except ValueError:
            return ""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import ClassVar, Self
from urllib.parse import urlencode

from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.models.recruiting_platform import RecruitingPlatformCatalog
from job_applier.storage.saved_job_search import SavedJobSearch


@dataclass(frozen=True)
class Situation:
    """Uma opção do filtro de situação."""

    id: str
    label: str
    matches: Callable[[JobApplication], bool]


class Situations:
    """As situações do filtro. As que nenhuma vaga tem ficam de fora da tela."""

    DEFAULT = Situation("", "Todas menos as ignoradas e descartadas", lambda job: job.status is not ApplicationStatus.SKIPPED)
    EVERY = Situation("todas", "Todas", lambda job: True)
    READY = Situation("prontas_para_enviar", "Prontas para enviar", lambda job: job.is_ready_to_send)
    DISCARDED = Situation("descartada", ApplicationLabels.DISCARDED, lambda job: job.is_discarded)
    TO_CHECK = Situation("conferir_candidatura", ApplicationLabels.APPLY_CHECK, lambda job: job.needs_apply_check)

    @classmethod
    def all(cls) -> tuple[Situation, ...]:
        statuses = (cls._with_status(status, label) for status, label in ApplicationLabels.STATUS.items())
        return (cls.DEFAULT, cls.EVERY, cls.READY, cls.TO_CHECK, *statuses, cls.DISCARDED)

    @classmethod
    def by_id(cls, situation_id: str) -> Situation:
        return next((situation for situation in cls.all() if situation.id == situation_id), cls.DEFAULT)

    @staticmethod
    def _with_status(status: ApplicationStatus, label: str) -> Situation:
        """As vagas com nome próprio (conferir, descartada) ficam só na opção delas."""
        return Situation(
            status.value, label,
            lambda job: job.status is status and not job.needs_apply_check and not job.is_discarded,
        )


@dataclass(frozen=True)
class JobFilter:
    """O que a pessoa escolheu na tela. Vem do endereço da página, então valor desconhecido vira o padrão."""

    OUTSIDE_INHIRE: ClassVar = "fora_da_inhire"
    BY_FIT: ClassVar = "aderencia"

    text: str = ""
    situation: str = ""
    platform: str = ""
    order: str = ""
    page: int = 1

    @classmethod
    def from_query(cls, query: Mapping[str, str]) -> Self:
        return cls(
            text=query.get("busca", "").strip(),
            situation=Situations.by_id(query.get("situacao", "")).id,
            platform=query.get("onde", ""),
            order=cls.BY_FIT if query.get("ordem") == cls.BY_FIT else "",
            page=cls._page_number(query.get("pagina", "")),
        )

    def url_of_page(self, page: int) -> str:
        return replace(self, page=page).url

    @property
    def url(self) -> str:
        return f"/vagas?{self.query}"

    @property
    def query(self) -> str:
        chosen = {"busca": self.text, "situacao": self.situation, "onde": self.platform, "ordem": self.order}
        return urlencode({**{name: value for name, value in chosen.items() if value}, "pagina": self.page})

    def matches_text_and_platform(self, job: JobApplication) -> bool:
        return self._matches_platform(job) and (not self.text or SavedJobSearch.matches(self.text, job))

    def _matches_platform(self, job: JobApplication) -> bool:
        if self.platform == self.OUTSIDE_INHIRE:
            return not job.is_on_inhire
        return not self.platform or (job.platform is not None and job.platform.name == self.platform)

    @staticmethod
    def _page_number(text: str) -> int:
        try:
            return max(int(text), 1)
        except ValueError:
            return 1


@dataclass(frozen=True)
class Option:
    value: str
    label: str


class JobList:
    """As vagas que passam pelo filtro, uma página por vez, e as opções que cada filtro oferece."""

    PAGE_SIZE = 50

    def __init__(self, jobs: Sequence[JobApplication], chosen: JobFilter) -> None:
        self.chosen = chosen
        self.is_empty = not jobs
        self._platforms = {job.platform.name for job in jobs if job.platform}
        self._candidates = [job for job in jobs if chosen.matches_text_and_platform(job)]
        found = [job for job in self._candidates if Situations.by_id(chosen.situation).matches(job)]
        if chosen.order == JobFilter.BY_FIT:
            found.sort(key=lambda job: job.fit_percentage, reverse=True)
        self.total = len(found)
        self.page_count = max(1, -(-self.total // self.PAGE_SIZE))
        self.page = min(chosen.page, self.page_count)
        self.jobs = found[(self.page - 1) * self.PAGE_SIZE : self.page * self.PAGE_SIZE]

    @property
    def situations(self) -> list[Option]:
        """Cada situação com quantas vagas tem, já contando a busca e a plataforma escolhidas."""
        always = (Situations.DEFAULT.id, Situations.EVERY.id, self.chosen.situation)
        counts = [(item, sum(map(item.matches, self._candidates))) for item in Situations.all()]
        return [Option(item.id, f"{item.label} ({count})") for item, count in counts if count or item.id in always]

    @property
    def platforms(self) -> list[Option]:
        inhire = RecruitingPlatformCatalog.INHIRE.name
        names = self._platforms | ({self.chosen.platform} - {"", JobFilter.OUTSIDE_INHIRE})
        options = [Option("", "Qualquer lugar"), *(Option(name, name) for name in sorted(names, key=str.lower))]
        if inhire in names or self.chosen.platform == JobFilter.OUTSIDE_INHIRE:
            options.append(Option(JobFilter.OUTSIDE_INHIRE, f"Todos, menos a {inhire}"))
        return options

    @property
    def previous_url(self) -> str | None:
        return self.chosen.url_of_page(self.page - 1) if self.page > 1 else None

    @property
    def next_url(self) -> str | None:
        return self.chosen.url_of_page(self.page + 1) if self.page < self.page_count else None

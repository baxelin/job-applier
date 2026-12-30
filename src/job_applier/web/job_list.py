from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import ClassVar, Self
from urllib.parse import parse_qsl, urlencode

from job_applier.models.application_labels import ApplicationLabels
from job_applier.models.company_response import ResponseStage
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.models.recruiting_platform import RecruitingPlatformCatalog
from job_applier.storage.saved_job_search import SavedJobSearch
from job_applier.web.statistics_slice import StatisticsSlice
from job_applier.web.study_slice import StudySlice


@dataclass(frozen=True)
class Situation:
    """Uma opção do filtro de situação ou do de retorno."""

    id: str
    label: str
    matches: Callable[[JobApplication], bool]


class Situations:
    """As situações do filtro. As que nenhuma vaga tem ficam de fora da tela."""

    DEFAULT = Situation("", "Todas menos as ignoradas e descartadas", lambda job: job.status is not ApplicationStatus.SKIPPED)
    EVERY = Situation("todas", "Todas", lambda job: True)
    READY = Situation("prontas_para_enviar", "Prontas para enviar", lambda job: job.is_ready_to_send)
    DISCARDED = Situation("descartada", ApplicationLabels.DISCARDED, lambda job: job.is_discarded)
    ANSWERED = Situation("pergunta_respondida", ApplicationLabels.ANSWERED, lambda job: job.can_be_retried)
    WAITING_ANSWER = Situation(
        "pergunta_esperando", ApplicationLabels.WAITING_ANSWER,
        lambda job: job.status is ApplicationStatus.UNKNOWN_QUESTION_PENDING and not job.can_be_retried,
    )
    TO_CHECK = Situation("conferir_candidatura", ApplicationLabels.APPLY_CHECK, lambda job: job.needs_apply_check)

    @classmethod
    def all(cls) -> tuple[Situation, ...]:
        statuses = (cls._with_status(status, label) for status, label in ApplicationLabels.STATUS.items())
        return (cls.DEFAULT, cls.EVERY, cls.READY, cls.TO_CHECK, *statuses, cls.ANSWERED, cls.WAITING_ANSWER, cls.DISCARDED)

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


class ResponseSituations:
    """As opções do filtro de retorno da empresa; vale o mais recente de cada vaga."""

    ANY = Situation("", "Com ou sem retorno", lambda job: True)
    NONE = Situation("sem_retorno", "Sem retorno", lambda job: job.awaits_response)
    SOME = Situation("com_retorno", "Com algum retorno", lambda job: job.response is not None)

    @classmethod
    def all(cls) -> tuple[Situation, ...]:
        stages = (cls._with_stage(stage, label) for stage, label in ApplicationLabels.RESPONSE.items())
        return (cls.ANY, cls.NONE, cls.SOME, *stages)

    @classmethod
    def by_id(cls, situation_id: str) -> Situation:
        return next((situation for situation in cls.all() if situation.id == situation_id), cls.ANY)

    @staticmethod
    def _with_stage(stage: ResponseStage, label: str) -> Situation:
        return Situation(stage.value, label, lambda job: job.response is not None and job.response.stage is stage)


@dataclass(frozen=True)
class JobFilter:
    """O que a pessoa escolheu na tela. Vem do endereço da página, então valor desconhecido vira o padrão."""

    OUTSIDE_INHIRE: ClassVar = "fora_da_inhire"
    NO_PLATFORM: ClassVar = "nao_informado"
    NO_PLATFORM_LABEL: ClassVar = "Site não informado"
    BY_FIT: ClassVar = "aderencia"

    text: str = ""
    situation: str = ""
    response: str = ""
    platform: str = ""
    order: str = ""
    page: int = 1
    slice: StatisticsSlice = field(default_factory=StatisticsSlice)
    study: StudySlice = field(default_factory=StudySlice)

    @classmethod
    def from_query(cls, query: Mapping[str, str]) -> Self:
        return cls(
            text=query.get("busca", "").strip(),
            situation=Situations.by_id(query.get("situacao", "")).id,
            response=ResponseSituations.by_id(query.get("retorno", "")).id,
            platform=query.get("onde", ""),
            order=cls.BY_FIT if query.get("ordem") == cls.BY_FIT else "",
            page=cls._page_number(query.get("pagina", "")),
            slice=StatisticsSlice.from_query(query),
            study=StudySlice.from_query(query),
        )

    @classmethod
    def from_link(cls, data: Mapping[str, str]) -> Self:
        """Os filtros que outra página recebeu em "filters". Só os conhecidos passam: a volta nunca sai do painel."""
        return cls.from_query(dict(parse_qsl(data.get("filters", ""))))

    def url_of_page(self, page: int) -> str:
        return replace(self, page=page).url

    @property
    def url(self) -> str:
        return f"/vagas?{self.query}"

    @property
    def query(self) -> str:
        chosen = {
            "busca": self.text, "situacao": self.situation, "retorno": self.response, "onde": self.platform,
            "ordem": self.order, **self.hidden_params,
        }
        return urlencode({**{name: value for name, value in chosen.items() if value}, "pagina": self.page})

    @property
    def hidden_params(self) -> dict[str, str]:
        """O recorte que veio de outra tela e que o formulário de filtros não mostra."""
        return {**self.slice.params, **self.study.params}

    def matches_text_and_platform(self, job: JobApplication) -> bool:
        return self._matches_platform(job) and (not self.text or SavedJobSearch.matches(self.text, job))

    def _matches_platform(self, job: JobApplication) -> bool:
        if self.platform == self.OUTSIDE_INHIRE:
            return not job.is_on_inhire
        if self.platform == self.NO_PLATFORM:
            return job.platform is None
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
    """As vagas que passam pelo filtro, uma página por vez, e as opções que cada filtro oferece.

    only são as vagas (job_key) escolhidas em "O que estudar"; None = sem esse recorte.
    """

    PAGE_SIZE = 50

    def __init__(
        self, jobs: Sequence[JobApplication], chosen: JobFilter, today: date, only: Collection[str] | None = None
    ) -> None:
        self.chosen = chosen
        self.is_empty = not jobs
        self._platforms = {job.platform.name for job in jobs if job.platform}
        self._candidates = [
            job for job in jobs
            if (only is None or job.job_key in only)
            and chosen.matches_text_and_platform(job)
            and chosen.slice.matches(job, today)
        ]
        self._situation = Situations.by_id(chosen.situation)
        self._response = ResponseSituations.by_id(chosen.response)
        found = [job for job in self._candidates if self._situation.matches(job) and self._response.matches(job)]
        if chosen.order == JobFilter.BY_FIT:
            found.sort(key=lambda job: job.fit_percentage, reverse=True)
        self.total = len(found)
        self.page_count = max(1, -(-self.total // self.PAGE_SIZE))
        self.page = min(chosen.page, self.page_count)
        self.jobs = found[(self.page - 1) * self.PAGE_SIZE : self.page * self.PAGE_SIZE]

    @property
    def situations(self) -> list[Option]:
        """Cada situação com quantas vagas tem, já contando os outros filtros escolhidos."""
        jobs = list(filter(self._response.matches, self._candidates))
        return self._counted(Situations.all(), jobs, (Situations.DEFAULT.id, Situations.EVERY.id, self.chosen.situation))

    @property
    def responses(self) -> list[Option]:
        """Cada retorno com quantas vagas tem; vazio quando não há candidatura enviada para acompanhar."""
        jobs = list(filter(self._situation.matches, self._candidates))
        options = self._counted(ResponseSituations.all(), jobs, (ResponseSituations.ANY.id, self.chosen.response))
        return options if len(options) > 1 else []

    @staticmethod
    def _counted(items: Sequence[Situation], jobs: Sequence[JobApplication], always: Sequence[str]) -> list[Option]:
        counts = [(item, sum(map(item.matches, jobs))) for item in items]
        return [Option(item.id, f"{item.label} ({count})") for item, count in counts if count or item.id in always]

    @property
    def platforms(self) -> list[Option]:
        inhire = RecruitingPlatformCatalog.INHIRE.name
        names = self._platforms | ({self.chosen.platform} - {"", JobFilter.OUTSIDE_INHIRE, JobFilter.NO_PLATFORM})
        options = [Option("", "Qualquer lugar"), *(Option(name, name) for name in sorted(names, key=str.lower))]
        if inhire in names or self.chosen.platform == JobFilter.OUTSIDE_INHIRE:
            options.append(Option(JobFilter.OUTSIDE_INHIRE, f"Todos, menos a {inhire}"))
        if self.chosen.platform == JobFilter.NO_PLATFORM:
            options.append(Option(JobFilter.NO_PLATFORM, JobFilter.NO_PLATFORM_LABEL))
        return options

    @property
    def previous_url(self) -> str | None:
        return self.chosen.url_of_page(self.page - 1) if self.page > 1 else None

    @property
    def next_url(self) -> str | None:
        return self.chosen.url_of_page(self.page + 1) if self.page < self.page_count else None

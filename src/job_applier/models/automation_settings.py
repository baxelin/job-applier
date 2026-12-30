from enum import StrEnum
from typing import Self

from pydantic import Field, HttpUrl, model_validator

from job_applier.models.base import Locale, NonEmptyText, StrictModel


class NumberRange(StrictModel):
    minimum: float = Field(ge=0)
    maximum: float = Field(ge=0)

    @model_validator(mode="after")
    def _minimum_not_above_maximum(self) -> Self:
        if self.minimum > self.maximum:
            raise ValueError(f"mínimo ({self.minimum}) maior que o máximo ({self.maximum})")
        return self


class LongPause(StrictModel):
    """Pausa longa feita a cada N vagas, para simular o ritmo de uma pessoa. Sem ela no config, não há pausa."""

    every_applications: int = Field(ge=1)
    minutes: NumberRange


class ExperienceLevel(StrEnum):
    INTERNSHIP = "internship"
    ENTRY_LEVEL = "entry_level"
    ASSOCIATE = "associate"
    MID_SENIOR = "mid_senior"
    DIRECTOR = "director"
    EXECUTIVE = "executive"


class SearchOrder(StrEnum):
    RELEVANCE = "relevance"
    RECENT = "recent"


class WorkplaceType(StrEnum):
    ON_SITE = "on_site"
    HYBRID = "hybrid"
    REMOTE = "remote"


class JobFilters(StrictModel):
    experience_levels: list[ExperienceLevel] = []
    workplace_types: list[WorkplaceType] = Field(min_length=1)
    forbidden_title_words: list[NonEmptyText] = []
    blocked_companies: list[NonEmptyText] = []
    posted_within_hours: int | None = Field(default=None, ge=1)
    minimum_fit_percentage: int = Field(default=0, ge=0, le=100)
    minimum_terms_for_fit: int = Field(default=0, ge=0)
    on_site_cities: list[NonEmptyText] = []
    sort_by: SearchOrder = SearchOrder.RECENT
    job_languages: list[Locale] = Field(default=[Locale.PT, Locale.EN], min_length=1)


class SearchQuery(StrictModel):
    """Busca de vagas. Sem modalidades próprias, vale o filtro geral (filters.workplace_types).

    Com url, a busca usa essa URL do LinkedIn como está, ignorando os demais campos.
    """

    keywords: NonEmptyText
    location: NonEmptyText
    workplace_types: list[WorkplaceType] | None = Field(default=None, min_length=1)
    url: HttpUrl | None = None

    @property
    def name(self) -> str:
        """Como a pessoa vê a busca, no log e nas estatísticas."""
        return f"{self.keywords} ({self.location})"

    def key(self) -> str:
        """Identifica a busca entre execuções; mudar texto, local, modalidades ou URL faz dela outra busca."""
        workplaces = ",".join(sorted(self.workplace_types or []))
        return f"{self.keywords}|{self.location}|{workplaces}|{self.url or ''}"


class ScanSettings(StrictModel):
    """Varredura de vagas no LinkedIn."""

    max_pages_per_search: int = Field(ge=1)
    window_margin_hours: int = Field(default=24, ge=0)
    max_consecutive_extraction_errors: int = Field(ge=1)
    login_timeout_minutes: int = Field(ge=1)


class CountRange(StrictModel):
    minimum: int = Field(ge=0)
    maximum: int = Field(ge=1)

    @model_validator(mode="after")
    def _minimum_not_above_maximum(self) -> Self:
        if self.minimum > self.maximum:
            raise ValueError(f"mínimo ({self.minimum}) maior que o máximo ({self.maximum})")
        return self


class ScoringWeights(StrictModel):
    """Pesos da pontuação de bullets, skills e projetos em relação à vaga."""

    area_match: float = Field(ge=0)
    keyword_match: float = Field(ge=0)
    unwanted_area_penalty: float = Field(ge=0)
    keyword_occurrence_cap: int = Field(ge=1)


class ResumeSettings(StrictModel):
    """Regras de montagem do CV adaptado."""

    weights: ScoringWeights
    bullets_per_experience: CountRange
    bullets_per_project: CountRange
    max_projects: int = Field(ge=0)
    max_skills: int = Field(ge=1)
    summary_skill_count: int = Field(ge=1)


class AutomationSettings(StrictModel):
    """Configuração do robô (config.json): ritmo, limites, filtros, buscas em ordem de prioridade e CV."""

    daily_application_limit: int = Field(ge=1)
    daily_submission_limit: int | None = Field(default=None, ge=1)
    delay_between_actions_seconds: NumberRange
    delay_between_applications_seconds: NumberRange
    long_pause: LongPause | None = None
    filters: JobFilters
    searches: list[SearchQuery] = Field(min_length=1)
    resume: ResumeSettings
    scan: ScanSettings

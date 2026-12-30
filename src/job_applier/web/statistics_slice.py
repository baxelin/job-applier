from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import ClassVar, Self

from job_applier.models.job_application import JobApplication
from job_applier.models.skip_reason import SkipReason
from job_applier.reporting.response_rate import ResponseMeasure
from job_applier.reporting.sent_weeks import SentWeek


@dataclass(frozen=True)
class StatisticsSlice:
    """O recorte das Estatísticas que uma lista de vagas mostra. Vem do endereço: valor desconhecido é descartado."""

    NO_SEARCH: ClassVar = "nao_registrada"
    NO_SEARCH_LABEL: ClassVar = "Busca não registrada"

    search: str = ""
    area: str = ""
    week: SentWeek | None = None
    reason: SkipReason | None = None
    measure: ResponseMeasure | None = None

    @classmethod
    def from_query(cls, query: Mapping[str, str]) -> Self:
        reason, measure = query.get("motivo"), query.get("taxa")
        return cls(
            search=query.get("origem", ""),
            area=query.get("area", ""),
            week=SentWeek.by_id(query.get("semana", "")),
            reason=SkipReason(reason) if reason in list(SkipReason) else None,
            measure=ResponseMeasure(measure) if measure in list(ResponseMeasure) else None,
        )

    @property
    def params(self) -> dict[str, str]:
        values = {
            "origem": self.search,
            "area": self.area,
            "semana": self.week.id if self.week else "",
            "motivo": self.reason.value if self.reason else "",
            "taxa": self.measure.value if self.measure else "",
        }
        return {name: value for name, value in values.items() if value}

    @property
    def search_label(self) -> str:
        return self.NO_SEARCH_LABEL if self.search == self.NO_SEARCH else f"Busca: {self.search}"

    def matches(self, job: JobApplication, today: date) -> bool:
        return (
            (not self.search or (job.first_search or self.NO_SEARCH) == self.search)
            and (not self.area or job.focus == self.area)
            and (self.week is None or self.week.matches(job))
            and (self.reason is None or SkipReason.of(job) is self.reason)
            and (self.measure is None or self.measure.matches(job, today))
        )

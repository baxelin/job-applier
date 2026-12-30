from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.models.job_posting import JobPosting
from job_applier.models.skip_reason import SkipReason
from job_applier.reporting.response_rate import ResponseRate
from job_applier.reporting.sent_weeks import WeeklySends
from job_applier.storage.application_repository import ApplicationRepository
from job_applier.storage.job_discovery_repository import JobDiscoveryRepository


@dataclass(frozen=True)
class SearchResult:
    """Uma busca (name None = não registrada). A vaga é da primeira que a encontrou; also_found são as das outras."""

    rate: ResponseRate
    found: int
    also_found: int


@dataclass(frozen=True)
class SkipCount:
    """Vagas ignoradas por um motivo: as que o robô abriu e as que pulou na lista de resultados."""

    reason: SkipReason
    opened: int
    listed: int

    @property
    def total(self) -> int:
        return self.opened + self.listed


@dataclass(frozen=True)
class Statistics:
    weeks: WeeklySends
    overall: ResponseRate
    by_search: tuple[SearchResult, ...]
    by_area: tuple[ResponseRate, ...]
    by_platform: tuple[ResponseRate, ...]
    reasons: tuple[SkipCount, ...]
    discarded: int
    is_empty: bool

    @property
    def has_sends(self) -> bool:
        return self.overall.sent > 0

    @property
    def opened_skips(self) -> int:
        return sum(row.opened for row in self.reasons)

    @property
    def listed_skips(self) -> int:
        return sum(row.listed for row in self.reasons)


class StatisticsBuilder:
    """Calcula as estatísticas a partir do banco, sem gravar nada."""

    def __init__(self, applications: ApplicationRepository, discoveries: JobDiscoveryRepository) -> None:
        self._applications = applications
        self._discoveries = discoveries

    def build(self, today: date) -> Statistics:
        jobs = self._applications.list_all()
        sent = [job for job in jobs if job.status is ApplicationStatus.APPLIED]
        reasons = self._reasons(jobs)
        return Statistics(
            weeks=WeeklySends.of(sent, today),
            overall=ResponseRate.of(None, sent, today),
            by_search=self._searches(jobs, today),
            by_area=self._rates(sent, lambda job: job.focus, today),
            by_platform=self._rates(sent, lambda job: job.platform.name if job.platform else None, today),
            reasons=reasons,
            discarded=sum(job.is_discarded for job in jobs),
            is_empty=not jobs and not reasons,
        )

    @staticmethod
    def _rates(
        sent: Sequence[JobApplication], group_of: Callable[[JobApplication], str | None], today: date
    ) -> tuple[ResponseRate, ...]:
        groups: dict[str | None, list[JobApplication]] = defaultdict(list)
        for job in sent:
            groups[group_of(job)].append(job)
        rates = (ResponseRate.of(name, group, today) for name, group in groups.items())
        return tuple(sorted(rates, key=lambda rate: (-rate.sent, rate.name or "")))

    @staticmethod
    def _searches(jobs: Sequence[JobApplication], today: date) -> tuple[SearchResult, ...]:
        first: dict[str | None, list[JobApplication]] = defaultdict(list)
        also = Counter(search for job in jobs for search in job.searches[1:])
        for job in jobs:
            first[job.first_search].append(job)
        results = (
            SearchResult(
                ResponseRate.of(name, [job for job in first[name] if job.status is ApplicationStatus.APPLIED], today),
                found=len(first[name]),
                also_found=also[name],
            )
            for name in {*first, *also}
        )
        return tuple(sorted(results, key=lambda row: (row.rate.name is None, -row.rate.sent, -row.found, row.rate.name)))

    def _reasons(self, jobs: Sequence[JobApplication]) -> tuple[SkipCount, ...]:
        """A vaga pulada na lista que depois foi aberta (a pessoa mudou os filtros) conta só como aberta."""
        known = {job.job_key for job in jobs}
        opened = Counter(reason for job in jobs if (reason := SkipReason.of(job)))
        listed = Counter(
            SkipReason.of_text(card.reason)
            for card in self._discoveries.list_skipped()
            if JobPosting.url_for(card.linkedin_id) not in known
        )
        counts = (SkipCount(reason, opened[reason], listed[reason]) for reason in SkipReason)
        return tuple(sorted((row for row in counts if row.total), key=lambda row: -row.total))

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import ClassVar, Self

from job_applier.models.job_application import ApplicationStatus, JobApplication


@dataclass(frozen=True)
class SentWeek:
    """Um conjunto de envios pelo dia: uma semana, tudo antes de uma semana ou os que não têm dia registrado."""

    UNDATED: ClassVar = "sem_data"
    BEFORE: ClassVar = "antes_de_"

    start: date | None = None
    is_before: bool = False

    @staticmethod
    def monday_of(day: date) -> date:
        return day - timedelta(days=day.weekday())

    @classmethod
    def by_id(cls, week_id: str) -> Self | None:
        if week_id == cls.UNDATED:
            return cls()
        try:
            return cls(date.fromisoformat(week_id.removeprefix(cls.BEFORE)), week_id.startswith(cls.BEFORE))
        except ValueError:
            return None

    @property
    def id(self) -> str:
        if self.start is None:
            return self.UNDATED
        return f"{self.BEFORE if self.is_before else ''}{self.start.isoformat()}"

    @property
    def label(self) -> str:
        if self.start is None:
            return "Sem o dia registrado"
        return f"{'Antes de' if self.is_before else 'Semana de'} {self.start:%d/%m/%Y}"

    def matches(self, job: JobApplication) -> bool:
        if job.status is not ApplicationStatus.APPLIED:
            return False
        if self.start is None or job.applied_at is None:
            return self.start is None and job.applied_at is None
        sent_on = job.applied_at.date()
        return sent_on < self.start if self.is_before else self.start <= sent_on < self.start + timedelta(days=7)


@dataclass(frozen=True)
class WeekCount:
    week: SentWeek
    count: int
    is_current: bool = False

    @property
    def start(self) -> date | None:
        return self.week.start


@dataclass(frozen=True)
class WeeklySends:
    """Envios por semana, de segunda a domingo: da primeira com envio até a atual, no máximo MAX_WEEKS."""

    MAX_WEEKS: ClassVar = 12

    rows: tuple[WeekCount, ...]
    earlier: WeekCount | None
    undated: int

    @classmethod
    def of(cls, sent: Sequence[JobApplication], today: date) -> Self:
        counts = Counter(SentWeek.monday_of(job.applied_at.date()) for job in sent if job.applied_at)
        current = SentWeek.monday_of(today)
        first = max(min(counts, default=current), current - timedelta(weeks=cls.MAX_WEEKS - 1))
        starts = [first + timedelta(weeks=number) for number in range((current - first).days // 7 + 1)] if counts else []
        before = sum(count for start, count in counts.items() if start < first)
        return cls(
            rows=tuple(WeekCount(SentWeek(start), counts[start], start == current) for start in starts),
            earlier=WeekCount(SentWeek(first, is_before=True), before) if before else None,
            undated=sum(job.applied_at is None for job in sent),
        )

    @property
    def largest(self) -> int:
        return max((row.count for row in self.rows), default=0)

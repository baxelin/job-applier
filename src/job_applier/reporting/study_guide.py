from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.matching.keyword_extractor import KeywordExtractor
from job_applier.matching.unknown_word_finder import UnknownWord, UnknownWordFinder
from job_applier.models.base_data import BaseData
from job_applier.models.glossary import Glossary, Term
from job_applier.models.job_application import JobApplication
from job_applier.reporting.job_sample import JobSample
from job_applier.storage.application_repository import ApplicationRepository


@dataclass(frozen=True)
class MissingTerm:
    """Termo pedido que o currículo não tem; close_to são os que ele tem e de que este deriva (Django de Python)."""

    id: str
    name: str
    jobs: int
    close_to: tuple[str, ...]


@dataclass(frozen=True)
class AreaCount:
    id: str
    jobs: int


@dataclass(frozen=True)
class StudyGuide:
    """O que as vagas pedem e falta no currículo. area vazia = todas."""

    RELIABLE_JOBS = 30
    MINIMUM_JOBS = 3
    MINIMUM_WITH_FEW_JOBS = 2

    area: str
    areas: tuple[AreaCount, ...]
    total: int
    knowledge: tuple[MissingTerm, ...]
    tools: tuple[MissingTerm, ...]
    unknown_words: tuple[UnknownWord, ...]
    is_empty: bool

    @property
    def has_few_jobs(self) -> bool:
        return self.total < self.RELIABLE_JOBS

    def percentage(self, item: MissingTerm | UnknownWord) -> int | None:
        """None com poucas vagas: a porcentagem mudaria muito a cada vaga nova."""
        return None if self.has_few_jobs else round(100 * item.jobs / self.total)


class GlossaryReader:
    """Lê as vagas com um glossário, guardando na memória o que já leu: o texto de uma vaga não muda."""

    def __init__(self, glossary: Glossary) -> None:
        self.glossary = glossary
        self._extractor = KeywordExtractor(glossary)
        self.words = UnknownWordFinder(glossary, self._extractor)
        self._terms_in = cache(lambda text: frozenset(self._extractor.extract(text)))

    def terms_of(self, job: JobApplication) -> frozenset[str]:
        return self._terms_in(f"{job.title}\n{job.description or ''}")


class StudyGuideBuilder:
    """Soma o que as vagas do banco pedem e falta no currículo, sem gravar nada.

    Usa o glossário e o currículo atuais, e não os termos gravados na vaga, que podem ter mudado desde então.
    """

    def __init__(self, applications: ApplicationRepository, base_data_loader: BaseDataLoader) -> None:
        self._applications = applications
        self._base_data_loader = base_data_loader
        self._last_reader: GlossaryReader | None = None

    def build(self, area: str = "") -> StudyGuide:
        """Lança DataFileError sem um perfil válido."""
        base_data = self._base_data_loader.load()
        reader = self._reader_of(base_data.glossary)
        jobs = self._applications.list_all()
        sample = JobSample.of(jobs)
        area = self._known_area(area, base_data.glossary)
        chosen = self._in_area(sample, area)
        terms = self._missing_terms(chosen, base_data, reader)
        in_summary = base_data.glossary.summary_categories()
        return StudyGuide(
            area=area,
            areas=self._areas(sample, base_data.glossary),
            total=len(chosen),
            knowledge=tuple(item for term, item in terms if term.category in in_summary),
            tools=tuple(item for term, item in terms if term.category not in in_summary),
            unknown_words=reader.words.find(chosen) if len(chosen) >= StudyGuide.RELIABLE_JOBS else (),
            is_empty=not jobs,
        )

    def jobs_asking(self, term: str = "", word: str = "", area: str = "") -> frozenset[str] | None:
        """As vagas (job_key) contadas num número do guia; None sem nada para escolher ou sem um perfil válido."""
        if not term and not word:
            return None
        try:
            glossary = self._base_data_loader.load().glossary
        except DataFileError:
            return None
        if not word and term not in glossary.term_ids():
            return None
        reader = self._reader_of(glossary)
        sample = self._in_area(JobSample.of(self._applications.list_all()), self._known_area(area, glossary))
        return frozenset(
            job.job_key for job in sample
            if (reader.words.has_word(job, word) if word else term in reader.terms_of(job))
        )

    def _reader_of(self, glossary: Glossary) -> GlossaryReader:
        reader = self._last_reader
        if reader is None or reader.glossary != glossary:
            reader = self._last_reader = GlossaryReader(glossary)
        return reader

    @staticmethod
    def _known_area(area: str, glossary: Glossary) -> str:
        return area if area in {wanted.id for wanted in glossary.wanted_areas()} else ""

    @staticmethod
    def _in_area(jobs: Sequence[JobApplication], area: str) -> tuple[JobApplication, ...]:
        return tuple(job for job in jobs if not area or area in job.focus_areas)

    @classmethod
    def _areas(cls, sample: Sequence[JobApplication], glossary: Glossary) -> tuple[AreaCount, ...]:
        counts = (AreaCount(area.id, len(cls._in_area(sample, area.id))) for area in glossary.wanted_areas())
        return tuple(count for count in counts if count.jobs)

    @staticmethod
    def _missing_terms(
        jobs: Sequence[JobApplication], base_data: BaseData, reader: GlossaryReader
    ) -> list[tuple[Term, MissingTerm]]:
        known = base_data.resume.known_terms(base_data.glossary)
        by_id = {term.id: term for term in base_data.glossary.terms}
        few = len(jobs) < StudyGuide.RELIABLE_JOBS
        minimum = StudyGuide.MINIMUM_WITH_FEW_JOBS if few else StudyGuide.MINIMUM_JOBS
        counts = Counter(term_id for job in jobs for term_id in reader.terms_of(job) - known)
        missing = [
            (
                term := by_id[term_id],
                MissingTerm(term.id, term.name, count, tuple(by_id[id_].name for id_ in term.related_to if id_ in known)),
            )
            for term_id, count in counts.items()
            if count >= minimum
        ]
        return sorted(missing, key=lambda pair: (-pair[1].jobs, pair[1].name.casefold()))

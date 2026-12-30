from collections.abc import Sequence

from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.job_application import JobApplication
from job_applier.models.skip_reason import SkipReason


class JobSample:
    """As vagas que dizem o que o mercado pede.

    As ignoradas também contam: a vaga recusada pelo local pede as mesmas coisas. Ficam de fora as de área recusada,
    as de idioma não aceito, as sem descrição e as repetidas (da mesma empresa, com o mesmo texto ou o mesmo título),
    das quais vale a primeira vista.
    """

    @classmethod
    def of(cls, jobs: Sequence[JobApplication]) -> tuple[JobApplication, ...]:
        """Recebe as vagas como list_all as entrega, das mais recentes para as mais antigas."""
        seen: set[tuple[str, str, str]] = set()
        sample = []
        for job in filter(cls._is_relevant, reversed(jobs)):
            keys = cls._keys(job)
            if seen.isdisjoint(keys):
                sample.append(job)
            seen |= keys
        return tuple(sample)

    @staticmethod
    def _is_relevant(job: JobApplication) -> bool:
        return bool(job.description) and not job.is_unwanted_role and SkipReason.of(job) is not SkipReason.LANGUAGE

    @classmethod
    def _keys(cls, job: JobApplication) -> set[tuple[str, str, str]]:
        company = cls._comparable(job.company)
        return {("texto", company, cls._comparable(job.description)), ("título", company, cls._comparable(job.title))}

    @staticmethod
    def _comparable(text: str) -> str:
        return " ".join(TextNormalizer.normalize(text).split())

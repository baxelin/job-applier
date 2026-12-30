from collections import Counter
from collections.abc import Iterator

from job_applier.cover_letter.letter_phrases import LetterPhrases
from job_applier.matching.relevance_scorer import RelevanceScorer
from job_applier.models.base import Locale
from job_applier.models.resume import Bullet, Resume


class LetterHighlights:
    """Escolhe as realizações do currículo mais próximas da vaga, com o lugar de cada uma e sem reescrever nada."""

    _MAX_ITEMS = 3
    _MAX_PER_SOURCE = 2

    def __init__(self, resume: Resume) -> None:
        self._resume = resume

    def select(self, scorer: RelevanceScorer, locale: Locale) -> list[str]:
        ranked = sorted(self._candidates(locale), key=lambda candidate: scorer.score(candidate[1]), reverse=True)
        used: Counter[str] = Counter()
        selected = []
        for source, bullet in ranked:
            if scorer.score(bullet) <= 0 or used[source] == self._MAX_PER_SOURCE:
                continue
            used[source] += 1
            selected.append(f"{source}: {bullet.text.in_locale(locale)}")
        return selected[: self._MAX_ITEMS]

    def _candidates(self, locale: Locale) -> Iterator[tuple[str, Bullet]]:
        for experience in self._resume.experiences:
            for bullet in experience.bullets:
                yield f"{experience.company} ({experience.role.in_locale(locale)})", bullet
        for project in self._resume.projects:
            for bullet in project.bullets:
                yield f"{project.name} ({LetterPhrases(locale).say('project')})", bullet

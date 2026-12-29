import re
from collections.abc import Mapping

from job_applier.matching.foreign_language_detector import ForeignLanguageDetector
from job_applier.matching.job_analysis import JobAnalysis
from job_applier.matching.keyword_extractor import KeywordExtractor
from job_applier.matching.language_detector import LanguageDetector
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.glossary import CareerArea, Glossary
from job_applier.models.job_description import JobDescription


class JobAnalyzer:
    """Transforma a descrição de uma vaga em uma JobAnalysis.

    Cada área do glossário recebe uma pontuação pelas categorias dos termos encontrados, com bônus quando
    uma palavra dela aparece no título. O foco são as áreas desejadas com pelo menos metade da pontuação da
    maior (várias, quando os pesos são próximos); sem nenhum sinal, a primeira área desejada. A vaga é da
    área recusada quando as recusadas pesam mais que todas as desejadas juntas.
    """

    _TITLE_BONUS = 5
    _SHARED_FOCUS_RATIO = 0.5

    def __init__(
        self,
        glossary: Glossary,
        keyword_occurrence_cap: int,
        extractor: KeywordExtractor | None = None,
        language_detector: LanguageDetector | None = None,
        foreign_language_detector: ForeignLanguageDetector | None = None,
    ) -> None:
        self._categories = {term.id: term.category for term in glossary.terms}
        self._wanted = glossary.wanted_areas()
        self._unwanted = glossary.unwanted_areas()
        self._keyword_occurrence_cap = keyword_occurrence_cap
        self._extractor = extractor or KeywordExtractor(glossary)
        self._language_detector = language_detector or LanguageDetector()
        self._foreign_language_detector = foreign_language_detector or ForeignLanguageDetector()

    def analyze(self, job: JobDescription) -> JobAnalysis:
        occurrences = self._extractor.extract(f"{job.title}\n{job.text}")
        weights = {term_id: min(count, self._keyword_occurrence_cap) for term_id, count in occurrences.items()}
        wanted = {area.id: self._area_score(job.title, weights, area) for area in self._wanted}
        unwanted = {area.id: self._area_score(job.title, weights, area) for area in self._unwanted}

        return JobAnalysis(
            term_weights=weights,
            focus=self._focus(wanted),
            locale=self._language_detector.detect(job.text),
            unwanted_area=self._unwanted_area(unwanted, sum(wanted.values())),
            foreign_language=self._foreign_language_detector.detect(job.text),
        )

    def _focus(self, scores: Mapping[str, int]) -> frozenset[str]:
        top = max(scores.values())
        if top == 0:
            return frozenset({next(iter(scores))})
        return frozenset(area for area, score in scores.items() if score >= self._SHARED_FOCUS_RATIO * top)

    @staticmethod
    def _unwanted_area(scores: Mapping[str, int], wanted_total: int) -> str | None:
        if sum(scores.values()) <= wanted_total:
            return None
        return max(scores, key=scores.__getitem__)

    def _area_score(self, title: str, weights: Mapping[str, int], area: CareerArea) -> int:
        categories = set(area.categories)
        category_score = sum(weight for term_id, weight in weights.items() if self._categories[term_id] in categories)
        return category_score + self._title_bonus(title, area.title_words)

    def _title_bonus(self, title: str, words: list[str]) -> int:
        normalized_title = TextNormalizer.normalize(title)
        has_word = any(
            re.search(rf"\b{re.escape(TextNormalizer.normalize(word))}", normalized_title) for word in words
        )
        return self._TITLE_BONUS if has_word else 0

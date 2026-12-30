import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from job_applier.matching.keyword_extractor import KeywordExtractor
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.glossary import Glossary
from job_applier.models.job_application import JobApplication


@dataclass(frozen=True)
class UnknownWord:
    """Palavra que o glossário não conhece; id é a forma comparável e name, a mais usada nas vagas."""

    id: str
    name: str
    jobs: int


@dataclass
class WordUse:
    """Como uma palavra aparece num texto."""

    total: int = 0
    capitalized: int = 0
    near_known_term: int = 0
    name: str = ""


class UnknownWordFinder:
    """Aponta nomes frequentes nas vagas que podem faltar no glossário, só por regras de escrita.

    O nome de uma ferramenta quase sempre leva maiúscula e aparece na mesma frase de termos já conhecidos; o começo
    da frase não conta, porque ali toda palavra leva maiúscula. Sobra ruído, então o resultado é só uma sugestão. Não
    funciona para carreiras em que os termos são escritos em minúsculas.
    """

    MINIMUM_COMPANIES = 3
    _CAPITALIZED_SHARE = 0.8
    _NEAR_KNOWN_SHARE = 0.5
    _SENTENCE_END = re.compile(r"[\n;!?]|\.\s")
    _WORD = re.compile(r"[^\W\d_][\w.]*[\w+#]+")

    def __init__(self, glossary: Glossary, extractor: KeywordExtractor) -> None:
        self._extractor = extractor
        self._known = self._pieces(name for term in glossary.terms for name in term.normalized_names())
        self._uses_in = cache(self._read)

    def has_word(self, job: JobApplication, word_id: str) -> bool:
        use = self._uses_in(job.description or "").get(word_id)
        return use is not None and use.capitalized > 0

    def find(self, jobs: Sequence[JobApplication]) -> tuple[UnknownWord, ...]:
        """As palavras mais frequentes antes. Nomes de empresas e de lugares das próprias vagas ficam de fora."""
        proper_names = self._pieces(text for job in jobs for text in (job.company, job.location or ""))
        overall: dict[str, WordUse] = defaultdict(WordUse)
        names: dict[str, Counter[str]] = defaultdict(Counter)
        companies: dict[str, set[str]] = defaultdict(set)
        for job in jobs:
            for word, use in self._uses_in(job.description or "").items():
                overall[word].total += use.total
                overall[word].capitalized += use.capitalized
                overall[word].near_known_term += use.near_known_term
                if use.capitalized:
                    names[word][use.name] += 1
                    companies[word].add(TextNormalizer.normalize(job.company))
        found = (
            UnknownWord(word, names[word].most_common(1)[0][0], names[word].total())
            for word, employers in companies.items()
            if len(employers) >= self.MINIMUM_COMPANIES
            and word not in proper_names
            and self._looks_like_a_name(overall[word])
        )
        return tuple(sorted(found, key=lambda word: (-word.jobs, word.id)))

    @classmethod
    def _looks_like_a_name(cls, use: WordUse) -> bool:
        return (
            use.capitalized >= cls._CAPITALIZED_SHARE * use.total
            and use.near_known_term >= cls._NEAR_KNOWN_SHARE * use.capitalized
        )

    @staticmethod
    def _pieces(names: Iterator[str]) -> frozenset[str]:
        return frozenset(piece for name in names for piece in re.findall(r"\w+", TextNormalizer.normalize(name)))

    def _read(self, text: str) -> Mapping[str, WordUse]:
        uses: dict[str, WordUse] = defaultdict(WordUse)
        for sentence in self._SENTENCE_END.split(text):
            known = self._extractor.find_spans(sentence)
            for position, match in enumerate(self._WORD.finditer(sentence)):
                name = match.group(0)
                word = TextNormalizer.normalize(name)
                starts_sentence = position == 0 and not self._has_capital(name[1:])
                if starts_sentence or self._is_known(word) or self._overlaps(match.span(), known):
                    continue
                use = uses[word]
                use.total += 1
                if self._has_capital(name):
                    use.capitalized += 1
                    use.near_known_term += bool(known)
                    use.name = use.name or name
        return dict(uses)

    def _is_known(self, word: str) -> bool:
        return word in self._known or word.removesuffix("s") in self._known

    @staticmethod
    def _has_capital(text: str) -> bool:
        return any(character.isupper() for character in text)

    @staticmethod
    def _overlaps(span: tuple[int, int], others: Sequence[tuple[int, int]]) -> bool:
        return any(start < span[1] and span[0] < end for start, end in others)

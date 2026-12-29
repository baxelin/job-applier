import re
from collections.abc import Sequence
from dataclasses import dataclass

from job_applier.matching.text_normalizer import TextNormalizer


@dataclass(frozen=True)
class MinimumYears:
    """Um mínimo de anos pedido na pergunta. Em "mais de 3 anos" (exclusive), ter exatamente 3 não basta."""

    years: float
    exclusive: bool = False

    def is_met_by(self, years: float) -> bool:
        return years > self.years if self.exclusive else years >= self.years


@dataclass(frozen=True)
class YearsRequirement:
    """O que a pergunta exige em anos. Sem mínimos (minimums vazio), fala em anos, mas não dá para saber o que exige."""

    minimums: tuple[MinimumYears, ...] = ()

    def is_met_by(self, years_by_subject: Sequence[float]) -> bool | None:
        """Se a experiência em cada assunto da pergunta atende à exigência; None quando não há certeza.

        A pergunta pode ter vários assuntos e mínimos, sem deixar claro qual vale para qual: só há certeza
        quando todas as combinações dão o mesmo resultado.
        """
        results = {minimum.is_met_by(years) for minimum in self.minimums for years in years_by_subject}
        return results.pop() if len(results) == 1 else None


class YearsRequirementParser:
    """Reconhece exigência de anos de experiência, em português e inglês ("5+ years", "3 a 5 anos").

    Só conta número ligado a uma unidade de tempo, então "Python 3" e "Java 8" não são exigências. Prazo que não
    é um mínimo ("até 3 anos", "nos últimos 2 anos", "18 years old") deixa a exigência toda sem interpretação.
    """

    _NUMBER_WORDS = {
        "um": 1, "dois": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    }
    _MONTHS_IN_A_YEAR = 12
    _NUMBER = rf"(?:\d{{1,2}}(?:[.,]\d+)?|{'|'.join(_NUMBER_WORDS)})(?:\s*\(\w+\))?"
    _OR_MORE = r"\s*(?:\+|plus\b|(?:or|ou)\s+(?:more|mais|above|acima)\b)"
    _UNIT_WORD = r"(?:years?|yrs?|yoe|anos?|months?|mes(?:es)?)\b"
    _DURATION = re.compile(
        rf"(?<![\w.,/])(?P<low>{_NUMBER})"
        rf"(?:(?P<separator>\s*[-‐–—~]\s*|\s+(?:a|ate|to|e|and|ou|or)\s+)(?P<high>{_NUMBER}))?"
        rf"(?P<or_more>{_OR_MORE})?[\s-]*(?P<unit>{_UNIT_WORD})(?P<or_more_after>{_OR_MORE})?"
    )
    _ANY_UNIT = re.compile(rf"\b{_UNIT_WORD}")

    _NOT_A_MINIMUM_BEFORE = re.compile(
        r"(?:\bate|\bup to|\bmenos (?:de|que)|\b(?:less|fewer) than|\bunder|\bbelow|\babaixo de|\binferior a|\bat most"
        r"|\bmaxim(?:o|a|um)(?: de| of)?|\bultim[oa]s|\blast|\bpast|\bprevious|\bwithin|\bnext|\bproximos|<|<=|≤)\s*$"
    )
    _NOT_A_MINIMUM_AFTER = re.compile(
        r"\s*(?:ago|atras|old|de idade|of age|(?:or|ou) (?:less|fewer|menos)|de contrato|de mercado|no mercado"
        r"|in business)\b"
    )
    _EXCLUSIVE_BEFORE = re.compile(
        r"(?:\bmais (?:de|que)|\b(?:more|greater) than|\bover|\babove|\bacima de|\bsuperior a|>)\s*$"
    )
    _MINIMUM_BEFORE = re.compile(
        r"(?:\bat least|\bmin\.?|\bminimum(?: of)?|\bminim[oa](?: de)?|\bpelo menos|\bao menos|\ba partir de|>=|≥|\+)\s*$"
    )
    _MINIMUM_AFTER = re.compile(r"\s*,?\s*(?:minimum|at least|no minimo|pelo menos)\b")
    _MOMENT_BEFORE = re.compile(r"\b(?:ha|faz|em|in|the)\s*$")
    _EXPERIENCE_BEFORE = re.compile(r"(?:\bexperienc\w*\s*(?:de|of|:|-)?|\bfor|\bpor|\bdurante)\s*$")
    _EXPERIENCE_AFTER = re.compile(
        r"['’]?\s*(?:(?:(?:de|of)\s+)?(?:[\w-]+\s+){0,3}?(?:experienc|vivencia)|(?:com|with|em|in|using|usando)\b)"
    )
    _BETWEEN = re.compile(r"\b(?:entre|between)\s*$")
    _ENDS_WITH_A_WORD = re.compile(r"([a-z][\w+#.]*)\s*$")
    _WORDS_BEFORE_A_RANGE = frozenset(
        {
            "de", "entre", "between", "of", "from", "com", "with", "for", "por", "ha", "have", "tem", "possui", "ter",
            "least", "menos", "minimo", "minima", "minimum", "experiencia", "experience", "durante", "the",
        }
    )

    def parse(self, question: str) -> YearsRequirement | None:
        """None quando a pergunta não fala em anos nem em meses."""
        text = TextNormalizer.normalize(question)
        if not self._DURATION.search(text) and not self._ANY_UNIT.search(text):
            return None
        if self._ANY_UNIT.search(self._DURATION.sub(" ", text)):
            return YearsRequirement()
        minimums = [self._minimum(match, text) for match in self._DURATION.finditer(text)]
        return YearsRequirement() if None in minimums else YearsRequirement(tuple(minimums))

    def _minimum(self, match: re.Match[str], text: str) -> MinimumYears | None:
        before, after = text[: match.start()], text[match.end() :]
        if self._NOT_A_MINIMUM_BEFORE.search(before) or self._NOT_A_MINIMUM_AFTER.match(after):
            return None
        years = self._in_years(match["low"], match["unit"])
        if years <= 0 or (match["high"] and not self._is_range(match, before)):
            return None
        if self._EXCLUSIVE_BEFORE.search(before):
            return MinimumYears(years, exclusive=True)
        return MinimumYears(years) if self._states_a_minimum(match, before, after) else None

    def _states_a_minimum(self, match: re.Match[str], before: str, after: str) -> bool:
        if match["high"] or match["or_more"] or match["or_more_after"]:
            return True
        if self._MINIMUM_BEFORE.search(before) or self._MINIMUM_AFTER.match(after):
            return True
        if self._MOMENT_BEFORE.search(before):
            return False
        is_alone_in_parentheses = before.rstrip().endswith("(") and after.lstrip().startswith(")")
        return bool(
            is_alone_in_parentheses or self._EXPERIENCE_BEFORE.search(before) or self._EXPERIENCE_AFTER.match(after)
        )

    def _is_range(self, match: re.Match[str], before: str) -> bool:
        """Em "Python 3 - 5 anos" e "Java 8 e 3 anos", o primeiro número pode ser a versão, não o começo da faixa."""
        separator = match["separator"].strip()
        if separator in {"ou", "or"} or (separator in {"e", "and"} and not self._BETWEEN.search(before)):
            return False
        word = self._ENDS_WITH_A_WORD.search(before)
        if word and word[1] not in self._WORDS_BEFORE_A_RANGE:
            return False
        return self._number(match["low"]) < self._number(match["high"])

    def _in_years(self, number: str, unit: str) -> float:
        value = self._number(number)
        return value / self._MONTHS_IN_A_YEAR if unit.startswith("m") else value

    def _number(self, text: str) -> float:
        digits = text.split("(")[0].strip()
        return float(self._NUMBER_WORDS.get(digits) or digits.replace(",", "."))

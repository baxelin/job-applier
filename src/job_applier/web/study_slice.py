from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True)
class StudySlice:
    """O número de "O que estudar" cujas vagas a lista mostra: as que pedem um termo ou citam uma palavra."""

    term: str = ""
    word: str = ""
    area: str = ""

    @classmethod
    def from_query(cls, query: Mapping[str, str]) -> Self:
        return cls(term=query.get("falta", ""), word=query.get("palavra", ""), area=query.get("na_area", ""))

    @property
    def params(self) -> dict[str, str]:
        if not self.term and not self.word:
            return {}
        values = {"falta": self.term, "palavra": self.word, "na_area": self.area}
        return {name: value for name, value in values.items() if value}

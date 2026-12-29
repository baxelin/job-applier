from collections.abc import Mapping
from dataclasses import dataclass

from job_applier.models.base import Locale


@dataclass(frozen=True)
class JobAnalysis:
    """O que a vaga pede: peso de cada termo, áreas de foco, idioma e, se for o caso, a área recusada que ela é
    na prática (ex.: uma vaga de "desenvolvedor" que é suporte).

    foreign_language é o idioma da vaga que não está em português nem em inglês; nela, locale não quer dizer nada."""

    term_weights: Mapping[str, int]
    focus: frozenset[str]
    locale: Locale
    unwanted_area: str | None = None
    foreign_language: str | None = None

    @property
    def is_unwanted_role(self) -> bool:
        return self.unwanted_area is not None

    def weight_of(self, term_id: str) -> int:
        return self.term_weights.get(term_id, 0)

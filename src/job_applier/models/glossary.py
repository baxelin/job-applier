from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from job_applier.models.base import Locale, NonEmptyText, Slug, StrictModel
from job_applier.models.uniqueness import UniquenessChecker

CategoryId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+([-_][a-z0-9]+)*$")]


class TermCategory(StrictModel):
    """Grupo de termos do glossário (linguagem, cloud, recrutamento...).

    in_summary diz se as skills desta categoria podem entrar no {stack} do resumo: ferramentas e práticas
    costumam ficar de fora, porque o resumo cita o que a pessoa domina, não o que ela usa.
    """

    id: CategoryId
    in_summary: bool = True


class CareerArea(StrictModel):
    """Área de atuação, reconhecida na vaga pelas categorias dos termos citados e por palavras do título.

    O id é também a tag usada no CV base (resumos, bullets, skills). Uma área recusada (unwanted) não é foco:
    a vaga em que ela pesa mais que as outras é ignorada, e itens do CV só dela perdem pontos. A descrição
    explica a área para a entrevista do onboarding.
    """

    id: Slug
    description: NonEmptyText | None = None
    categories: list[CategoryId] = Field(min_length=1)
    title_words: list[NonEmptyText] = []
    unwanted: bool = False


class Term(StrictModel):
    """Tecnologia ou termo com as formas como pode aparecer escrito numa vaga.

    name_en só é necessário quando o nome em inglês difere do nome principal (ex.: POO / OOP). related_to lista
    as tecnologias de que esta deriva (Django de Python, Next.js de React), usadas nas perguntas de experiência.
    """

    id: Slug
    name: NonEmptyText
    name_en: NonEmptyText | None = None
    category: CategoryId
    synonyms: list[NonEmptyText] = []
    related_to: list[Slug] = []

    def display_name(self, locale: Locale) -> str:
        return self.name_en if locale is Locale.EN and self.name_en else self.name

    def normalized_names(self) -> set[str]:
        names = (self.name, self.name_en, *self.synonyms)
        return {name.casefold() for name in names if name}


class Glossary(StrictModel):
    """Vocabulário da carreira (termos.json): categorias, áreas de atuação e os termos reconhecidos nas vagas.

    A ordem das áreas importa: sem nenhum sinal na vaga, o foco é a primeira área desejada.
    """

    categories: list[TermCategory] = Field(min_length=1)
    areas: list[CareerArea] = Field(min_length=1)
    terms: list[Term] = Field(min_length=1)

    @model_validator(mode="after")
    def _categories_and_areas_are_consistent(self) -> Self:
        UniquenessChecker.ensure_unique((category.id for category in self.categories), "Ids de categorias")
        UniquenessChecker.ensure_unique((area.id for area in self.areas), "Ids de áreas")
        known = {category.id for category in self.categories}
        for area in self.areas:
            unknown = sorted(set(area.categories) - known)
            if unknown:
                raise ValueError(f"Área {area.id} com categorias inexistentes: {', '.join(unknown)}")
        for term in self.terms:
            if term.category not in known:
                raise ValueError(f"Termo {term.id} com categoria inexistente: {term.category}")
        if not self.wanted_areas():
            raise ValueError("É preciso ao menos uma área desejada (unwanted: false)")
        return self

    @model_validator(mode="after")
    def _ids_and_names_are_unique(self) -> Self:
        UniquenessChecker.ensure_unique((term.id for term in self.terms), "Ids de termos")
        UniquenessChecker.ensure_unique(
            (name for term in self.terms for name in term.normalized_names()),
            "Nomes/sinônimos de termos",
        )
        return self

    @model_validator(mode="after")
    def _related_terms_exist(self) -> Self:
        ids = self.term_ids()
        for term in self.terms:
            unknown = sorted(set(term.related_to) - ids)
            if unknown:
                raise ValueError(f"Termo {term.id} relacionado a termos inexistentes: {', '.join(unknown)}")
            if term.id in term.related_to:
                raise ValueError(f"Termo {term.id} relacionado a si mesmo")
        return self

    def wanted_areas(self) -> list[CareerArea]:
        return [area for area in self.areas if not area.unwanted]

    def unwanted_areas(self) -> list[CareerArea]:
        return [area for area in self.areas if area.unwanted]

    def summary_categories(self) -> frozenset[str]:
        return frozenset(category.id for category in self.categories if category.in_summary)

    def term_ids(self) -> set[str]:
        return {term.id for term in self.terms}

    def display_names(self, locale: Locale) -> dict[str, str]:
        return {term.id: term.display_name(locale) for term in self.terms}

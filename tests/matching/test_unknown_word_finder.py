import pytest

from job_applier.matching.keyword_extractor import KeywordExtractor
from job_applier.matching.unknown_word_finder import UnknownWordFinder
from job_applier.models.glossary import Glossary
from tests.factories import tech_career
from tests.storage.conftest import application


@pytest.fixture
def find():
    glossary = Glossary.model_validate({
        **tech_career(),
        "terms": [
            {"id": "python", "name": "Python", "category": "language"},
            {"id": "api-rest", "name": "API REST", "category": "backend"},
        ],
    })
    finder = UnknownWordFinder(glossary, KeywordExtractor(glossary))

    def names(*texts: str, companies: tuple[str, ...] = ("A1", "B1", "C1", "D1"), location: str | None = None):
        jobs = [
            application(job_key=f"vaga {number}", company=companies[number], description=text, location=location)
            for number, text in enumerate(texts)
        ]
        return [(word.name, word.jobs) for word in finder.find(jobs)]

    return names


class TestUnknownWordFinder:
    def test_finds_a_capitalized_word_next_to_known_terms(self, find):
        assert find(*["Experiência com Python e Metabase."] * 3) == [("Metabase", 3)]

    def test_needs_three_different_companies(self, find):
        text = "Experiência com Python e Metabase."

        assert find(text, text) == []
        assert find(text, text, text, companies=("Mesma", "Mesma", "Outra")) == []

    def test_ignores_words_far_from_known_terms(self, find):
        assert find(*["Oferecemos vale e Gympass.\nExperiência com Python."] * 3) == []

    def test_ignores_common_words_and_the_start_of_a_sentence(self, find):
        assert find(*["Conhecimento em Python e projetos. Vivência com Python"] * 3) == []

    def test_a_word_usually_written_in_lower_case_is_common(self, find):
        assert find(*["Usar Python em Equipe, com a equipe, na equipe"] * 3) == []

    def test_a_product_that_starts_the_line_counts_when_it_has_capitals_inside(self, find):
        assert find(*["NoSQL e Python"] * 3) == [("NoSQL", 3)]

    def test_ignores_known_terms_and_pieces_of_their_names(self, find):
        assert find(*["Criar APIs e uma API em Python, com REST e API REST"] * 3) == []

    def test_ignores_companies_and_places(self, find):
        texts = ["Usar Python na Acme em Campinas"] * 3

        assert find(*texts, companies=("Acme", "B1", "C1"), location="Campinas, São Paulo, Brasil") == []

    def test_accents_do_not_shift_the_words(self, find):
        assert find(*["Integração, automação ﬁnal e Python com Metabase"] * 3) == [("Metabase", 3)]

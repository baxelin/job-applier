from job_applier.linkedin.search_results_parser import SearchResultsParser
from tests.linkedin.pages import current_search_page, search_page


def ids(html: str) -> list[str]:
    return [card.linkedin_id for card in SearchResultsParser().cards(html)]


class TestSearchResultsParser:
    def test_lists_job_cards_in_page_order_without_repetition(self):
        assert ids(search_page("30", "10", "20")) == ["30", "10", "20"]

    def test_finds_ids_from_job_links(self):
        assert ids('<ul><li><a href="https://www.linkedin.com/jobs/view/555/?trk=x">Vaga</a></li></ul>') == ["555"]

    def test_empty_page_has_no_jobs(self):
        assert ids("<html><body>Nenhuma vaga encontrada</body></html>") == []

    def test_card_text_includes_the_company(self):
        [card] = SearchResultsParser().cards(search_page(("7", "Desenvolvedor Júnior", "BairesDev")))

        assert "BairesDev" in card.text

    def test_card_title_comes_from_the_link_aria_label(self):
        [card] = SearchResultsParser().cards(search_page(("7", "Desenvolvedor Python Sênior", "Empresa X")))

        assert card.title == "Desenvolvedor Python Sênior"

    def test_card_title_is_unknown_without_aria_label(self):
        html = '<ul><li><a href="/jobs/view/9/">Vaga</a><span>Empresa</span></li></ul>'

        [card] = SearchResultsParser().cards(html)

        assert card.title is None
        assert card.text == "Vaga Empresa"


class TestCurrentLayoutSearchResults:
    def test_lists_cards_identified_by_componentkey_without_repetition(self):
        html = current_search_page(("30", "Vaga A", "Empresa A"), ("10", "Vaga B", "Empresa B"))

        assert ids(html) == ["30", "10"]

    def test_card_text_includes_the_company(self):
        [card] = SearchResultsParser().cards(current_search_page(("7", "Desenvolvedor Júnior", "BairesDev")))

        assert "BairesDev" in card.text

    def test_card_title_comes_from_the_dismiss_button(self):
        [card] = SearchResultsParser().cards(current_search_page(("7", "Desenvolvedor Python Sênior", "Empresa X")))

        assert card.title == "Desenvolvedor Python Sênior"


class TestAnnouncedResults:
    def test_reads_the_count_the_person_sees(self):
        assert SearchResultsParser().announced_results("Redefinir\n99 + resultados\nBrasil") == 99

    def test_ignores_the_word_inside_other_texts(self):
        text = "Esses resultados foram úteis?\nAtingimos 30 resultados estratégicos por ano"

        assert SearchResultsParser().announced_results(text) is None

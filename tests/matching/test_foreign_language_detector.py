import pytest

from job_applier.matching.foreign_language_detector import ForeignLanguageDetector
from tests.matching.foreign_jobs import DUTCH, ENGLISH, FRENCH, GERMAN, ITALIAN, POLISH, PORTUGUESE, SPANISH

FOREIGN = {
    "espanhol": SPANISH,
    "alemão": GERMAN,
    "francês": FRENCH,
    "italiano": ITALIAN,
    "holandês": DUTCH,
    "polonês": POLISH,
}


def detect(text: str) -> str | None:
    return ForeignLanguageDetector().detect(text)


class TestForeignLanguageDetector:
    @pytest.mark.parametrize(("language", "text"), FOREIGN.items())
    def test_names_the_language(self, language, text):
        assert detect(text) == language

    @pytest.mark.parametrize(
        ("language", "text"),
        [
            ("espanhol", "Desarrollador junior con experiencia en Python y Docker para el equipo de datos."),
            ("alemão", "Wir suchen einen Entwickler mit Erfahrung in Python und Docker."),
            ("francês", "Développeur junior avec une expérience en Python et Docker pour notre équipe."),
            ("italiano", "Sviluppatore junior con esperienza in Python e Docker per il nostro team di Milano."),
        ],
    )
    def test_one_sentence_is_enough(self, language, text):
        assert detect(text) == language

    @pytest.mark.parametrize(
        "text",
        [
            PORTUGUESE,
            ENGLISH,
            "",
            "Python Docker AWS",
            "Análise de dados; Importação e exportação para auditorias; Automatização; Lançamentos; Relatórios",
            "Vaga júnior. Stack: React, Node.js, CI/CD, REST APIs, unit tests, code review, pair programming, on-call.",
            "Estágio em TI, setor de sistemas, apoio a testes.",
            "O que buscamos: apoio desde o levantamento de requisitos até o lançamento.",
            "Edição de videoaulas, a pessoa atuará com aplicações, a identificação de bugs e a documentação técnica.",
            "Requisitos: Java, Spring Boot, espanhol ou italiano. Clientes em Los Angeles, Las Vegas e El Paso.",
        ],
    )
    def test_portuguese_and_english_are_not_foreign(self, text):
        assert detect(text) is None

    @pytest.mark.parametrize("known", [PORTUGUESE, ENGLISH])
    @pytest.mark.parametrize("foreign", FOREIGN.values(), ids=FOREIGN.keys())
    def test_bilingual_job_is_not_foreign(self, known, foreign):
        """Se o anúncio inteiro também está em português ou inglês, dá para se candidatar por essa parte."""
        assert detect(known + foreign) is None
        assert detect(foreign + known) is None

    @pytest.mark.parametrize("known", [PORTUGUESE, ENGLISH])
    @pytest.mark.parametrize("foreign", FOREIGN.values(), ids=FOREIGN.keys())
    def test_one_sentence_in_another_language_does_not_make_the_job_foreign(self, known, foreign):
        assert detect(known + foreign.strip().split(". ")[0]) is None

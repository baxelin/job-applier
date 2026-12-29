import pytest

from job_applier.answering.years_requirement import MinimumYears, YearsRequirement, YearsRequirementParser

UNCLEAR = YearsRequirement()


def at_least(*years: float) -> YearsRequirement:
    return YearsRequirement(tuple(MinimumYears(value) for value in years))


def more_than(years: float) -> YearsRequirement:
    return YearsRequirement((MinimumYears(years, exclusive=True),))


@pytest.fixture
def parser() -> YearsRequirementParser:
    return YearsRequirementParser()


class TestYearsRequirementParser:
    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("Experience with Python (5+ years)?", at_least(5)),
            ("Do you have 5 + yrs with Python?", at_least(5)),
            ("5 or more years with Python?", at_least(5)),
            ("5 years or more with Python?", at_least(5)),
            ("5 (five) years of experience with Python?", at_least(5)),
            ("5 years' experience with Python?", at_least(5)),
            ("3 years of professional Python experience?", at_least(3)),
            ("At least 2 years with Java 8?", at_least(2)),
            ("At least two years with Java?", at_least(2)),
            ("Minimum of 4 years using Java?", at_least(4)),
            ("Java, 4 years minimum?", at_least(4)),
            ("3-5 years of experience in Java?", at_least(3)),
            ("Between 3 and 5 years of experience?", at_least(3)),
            ("Have you worked with Java for 3 years?", at_least(3)),
            ("Mínimo de 3 anos com Java?", at_least(3)),
            ("Experiência mínima de 3 anos?", at_least(3)),
            ("Pelo menos 1 ano com Java?", at_least(1)),
            ("Pelo menos um ano com Java?", at_least(1)),
            ("3 a 5 anos de experiência com Java?", at_least(3)),
            ("Entre 3 e 5 anos de experiência?", at_least(3)),
            ("3 anos ou mais com Java?", at_least(3)),
            ("Trabalha com Java há pelo menos 3 anos?", at_least(3)),
            ("Tem 1,5 ano de experiência?", at_least(1.5)),
            ("Tem 18 meses de experiência?", at_least(1.5)),
            ("Python 3 (2+ anos)?", at_least(2)),
            ("Python 3, 5 anos de experiência?", at_least(5)),
            ("Python (2+ years) and Java (5+ years)?", at_least(2, 5)),
            ("Mais de 3 anos com Java?", more_than(3)),
            ("More than 3 years with Java?", more_than(3)),
            ("Over 3 years of experience?", more_than(3)),
        ],
    )
    def test_reads_the_minimum(self, parser, question, expected):
        assert parser.parse(question) == expected

    @pytest.mark.parametrize(
        "question",
        ["Python 3?", "Java 8 ou 11?", "Java 8+?", "Inglês B2?", "Node.js 18 and React 19?", "OAuth 2.0 e HTTP/2?"],
    )
    def test_number_without_a_unit_of_time_is_not_a_requirement(self, parser, question):
        assert parser.parse(question) is None

    @pytest.mark.parametrize(
        "question",
        [
            "Up to 3 years with Java?",
            "Até 3 anos com Java?",
            "Menos de 2 anos com Java?",
            "3 years or less with Java?",
            "Java in the last 2 years?",
            "Java nos últimos 2 anos?",
            "Trabalhou com Java há 3 anos?",
            "Did you use Java 3 years ago?",
            "Are you over 18 years old?",
            "Several years with Java?",
            "3 ou 5 anos com Java?",
            "3/5 years with Java?",
            "Java 8 e 3 anos de experiência?",
            "Python 3 - 5 anos de experiência?",
            "0 to 2 years of experience?",
            "5+ years with Java, and this year with Python?",
        ],
    )
    def test_time_that_is_not_a_clear_minimum_is_unclear(self, parser, question):
        assert parser.parse(question) == UNCLEAR


class TestYearsRequirement:
    def test_exact_years_meet_a_minimum_but_not_more_than(self):
        assert at_least(3).is_met_by([3]) is True
        assert more_than(3).is_met_by([3]) is False

    def test_is_uncertain_when_the_combinations_disagree(self):
        assert at_least(2).is_met_by([1, 3]) is None
        assert at_least(1, 5).is_met_by([2]) is None

    def test_is_uncertain_without_a_minimum_or_without_known_years(self):
        assert UNCLEAR.is_met_by([5]) is None
        assert at_least(2).is_met_by([]) is None

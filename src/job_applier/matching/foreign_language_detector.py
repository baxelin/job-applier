import re

from job_applier.matching.text_normalizer import TextNormalizer


class ForeignLanguageDetector:
    """Reconhece a vaga escrita num idioma em que não há CV; None quando dá para ler em português ou inglês.

    Compara as palavras muito comuns de cada idioma, sempre aos pares e sem as que os dois têm: "para" e "que" não
    separam o espanhol do português, mas "los" e "uma" separam. Os termos técnicos em inglês não contam, porque não
    estão nas listas.

    Na dúvida a vaga não é estrangeira, para não descartar vaga boa: precisa de MINIMUM_WORDS palavras que não existem
    em português nem em inglês, e de mais que o dobro das palavras de cada um dos dois. A vaga bilíngue, com o
    anúncio também em português ou inglês, não chega ao dobro.
    """

    _MINIMUM_WORDS = 3
    _DOMINANCE = 2

    _KNOWN_LANGUAGES = {
        "português": (
            "de que para com nao uma um o a os as da do das dos em no na nos nas ao aos pelo pela por se e ou mais como"
            " voce voces nosso nossa nossos seu sua seus suas sao ser ter esta sera ja tambem entre sobre sem desde"
            " ate cada mas buscamos am so sul ti te si tu tem uns une sono qui lo la le es i experiencia conhecimento conhecimentos desenvolvimento trabalho vaga atividades requisitos"
            " equipe"
        ),
        "inglês": (
            "the and with you we for our to of is are be your or will in on at as by an from this that have it who i a per so am come non plus"
            " experience knowledge requirements responsibilities work team"
        ),
    }
    _FOREIGN_LANGUAGES = {
        "espanhol": (
            "el la los las un una unos y o de del al en con para por que se su sus es son como mas no nuestro nuestra"
            " nuestros nuestras a muy tambien sobre desde hasta donde te tu tus eres experiencia conocimiento"
            " conocimientos desarrollo desarrollador trabajo trabajar equipo buscamos ofrecemos requisitos"
        ),
        "alemão": (
            "der die das den dem des und oder mit fur von zu zur zum im in an am auf bei aus als nach uber wir sie du"
            " ihr dich dein deine uns unser unsere unserem unseren ist sind hast haben werden ein eine einen einem"
            " einer nicht auch sowie um so erfahrung kenntnisse entwicklung entwickler will"
        ),
        "francês": (
            "le la les un une des du de et ou a au aux en dans sur pour par avec sans vous nous votre vos notre nos"
            " est sont etre qui que se ce cette ces plus mais experience equipe developpement developpeur travail"
            " recherchons"
        ),
        "italiano": (
            "il lo la i gli le un uno una di del della dei delle degli e ed o a al alla da dal dalla in nel nella con"
            " su sul sulle per tra che non piu anche come sono siamo sei ti tuo tua nostro nostra nostri si"
            " esperienza conoscenza sviluppo sviluppatore lavoro cerchiamo offriamo requisiti"
        ),
        "holandês": (
            "de het een en of van voor met in op aan bij naar om te tot uit wij we je jij jouw jou ons onze is zijn"
            " ben bent hebt heb wat als ook niet dat die er ervaring kennis werken werkt ontwikkelaar bieden zoeken"
        ),
        "polonês": (
            "i w z ze na do od po o a oraz lub dla jest sie nie przez przy jak co ktory ktore twoje nasz nasza"
            " naszego naszym naszych doswiadczenie znajomosc praca pracy prace wymagania oferujemy szukamy jezyk"
            " bedziesz programista"
        ),
    }

    def __init__(self) -> None:
        self._known = [frozenset(words.split()) for words in self._KNOWN_LANGUAGES.values()]
        self._foreign = {name: frozenset(words.split()) for name, words in self._FOREIGN_LANGUAGES.items()}

    def detect(self, text: str) -> str | None:
        words = re.findall(r"[^\W\d_]+", TextNormalizer.normalize(text))
        evidence = {name: self._count(words, common.difference(*self._known)) for name, common in self._foreign.items()}
        likely = max(evidence, key=evidence.__getitem__)
        if evidence[likely] < self._MINIMUM_WORDS:
            return None
        common = self._foreign[likely]
        dominates = all(
            self._count(words, common - known) > self._DOMINANCE * self._count(words, known - common)
            for known in self._known
        )
        return likely if dominates else None

    @staticmethod
    def _count(words: list[str], vocabulary: frozenset[str]) -> int:
        return sum(word in vocabulary for word in words)

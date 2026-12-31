import re
from collections.abc import Sequence

from job_applier.answering.brazilian_location import BrazilianLocation
from job_applier.answering.option_matcher import OptionMatcher
from job_applier.answering.question_key import QuestionKey
from job_applier.answering.salary_calculator import SalaryCalculator
from job_applier.answering.skill_experience import SkillExperience
from job_applier.answering.years_requirement import YearsRequirement, YearsRequirementParser
from job_applier.matching.keyword_extractor import KeywordExtractor
from job_applier.matching.location_policy import LocationPolicy
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.matching.word_filter import WordFilter
from job_applier.models.answer_book import Answer, AnswerBook, YearsArea
from job_applier.models.base import Locale
from job_applier.models.form_field import FieldAnswer, FieldKind, FormField
from job_applier.models.glossary import Glossary
from job_applier.models.job_application import JobApplication
from job_applier.models.resume import Resume


class FormAnswerer:
    """Responde um campo de formulário com as regras de respostas.json e os dados do CV.

    A ordem é: pretensão salarial, anos de experiência e respostas prontas (vence o padrão mais
    longo que aparecer na pergunta, o mais específico). Devolve None quando não há resposta segura; nesse
    caso a candidatura fica pendente. Nada é inventado: resposta null, pergunta de salário em vaga no
    exterior (a moeda ainda não foi definida) e campo de busca com sugestões ficam sempre sem resposta.
    Vaga em inglês localizada no Brasil recebe a pretensão em reais, como as vagas em português.
    Pergunta de sim/não que exige anos ("Python, 5+ years?") compara a exigência com os anos do CV. Se o que ela
    tem é um "Sim" pronto, que não sabe de anos, fica sem resposta.
    """

    _CHOICE_KINDS = frozenset({FieldKind.SELECT, FieldKind.RADIO, FieldKind.CHECKBOX})
    _YES_OR_NO_KINDS = frozenset({FieldKind.SELECT, FieldKind.RADIO})
    _YES = {Locale.PT: "Sim", Locale.EN: "Yes"}
    _NO = {Locale.PT: "Não", Locale.EN: "No"}
    _YES_TEXTS = frozenset({"sim", "yes"})
    _NOT_ABOUT_EXPERIENCE = re.compile(
        r"\b(?:autoriz|authoriz|trabalhar n[oa]\b|work in\b|pcd\b|deficienc|disabilit|privac|protecao de dados"
        r"|data protection|meus dados|personal data|declaro|confirmo|certify|confirm)"
    )
    _EXPERIENCE_WORDS = re.compile(r"\b(?:experienc|vivencia)")

    def __init__(
        self,
        answer_book: AnswerBook,
        resume: Resume,
        glossary: Glossary,
        matcher: OptionMatcher | None = None,
        location_policy: LocationPolicy | None = None,
    ) -> None:
        self._skills = SkillExperience(resume, glossary, answer_book.skill_years)
        self._extractor = KeywordExtractor(glossary)
        self._salary = SalaryCalculator(answer_book.salary)
        self._salary_filter = WordFilter(answer_book.salary.patterns)
        self._years_filter = WordFilter(answer_book.skill_years.patterns)
        self._area_filters = [(area, WordFilter(area.patterns)) for area in answer_book.skill_years.areas]
        experience = answer_book.experience
        self._experience_filter = WordFilter(experience.patterns) if experience else None
        self._answer_filters = [(answer, WordFilter(answer.patterns)) for answer in answer_book.answers]
        self._direct_answers = {
            QuestionKey.of(pattern): answer for answer in answer_book.answers for pattern in answer.patterns
        }
        self._matcher = matcher or OptionMatcher()
        self._location_policy = location_policy or LocationPolicy([])
        workplace = answer_book.workplace
        self._on_site_filter = WordFilter(workplace.on_site_patterns) if workplace else None
        self._remote_filter = WordFilter(workplace.remote_patterns) if workplace else None
        self._brazil = BrazilianLocation()
        self._requirements = YearsRequirementParser()

    def answer(self, field: FormField, application: JobApplication) -> FieldAnswer | None:
        if not field.kind.is_answerable:
            return None
        candidates = self._candidates(field, application)
        if not candidates:
            return None
        if field.kind in self._CHOICE_KINDS:
            return self._choice(field, candidates)
        return self._text(field, candidates[0])

    def direct_answer(self, question: str) -> Answer | None:
        """A resposta gravada para a pergunta inteira, inclusive null."""
        return self._direct_answers.get(QuestionKey.of(question))

    def direct_text(self, question: str, locale: Locale) -> str | None:
        """O texto gravado para a pergunta inteira; null conta como sem resposta."""
        direct = self.direct_answer(question)
        return direct.answer.in_locale(locale) if direct and direct.answer else None

    def _candidates(self, field: FormField, application: JobApplication) -> list[str]:
        """Respostas possíveis, primeiro no idioma da vaga; opções podem vir no outro idioma.

        Uma resposta pronta (inclusive null) vence a regra geral de experiência, menos o "Sim" numa pergunta que
        exige anos, que fica sem resposta. A resposta direta (padrão igual à
        pergunta inteira) vence também as regras de salário e de anos, que podem não ter resposta para ela.
        """
        question = field.question
        locale = Locale(application.locale)
        direct = self.direct_answer(question)
        if direct is not None:
            return self._ready_answer(direct, locale)
        if self._salary_filter.first_match_in(question):
            return self._salary_answer(question, application, locale)
        requirement = self._years_requirement(field)
        if self._years_filter.first_match_in(question):
            return [*self._required_years_answer(field, requirement, locale), *self._years_answer(question)]
        answer = self._best_answer(question)
        if answer is not None:
            return [] if self._is_yes_ignoring_years(answer, field, requirement) else self._ready_answer(answer, locale)
        if requirement is not None:
            return self._required_years_answer(field, requirement, locale)
        if self._is_about_workplace(field):
            return self._workplace_answer(field, application, locale)
        return self._experience_answer(field, locale)

    def _ready_answer(self, answer: Answer, locale: Locale) -> list[str]:
        if answer.answer is None:
            return []
        return [answer.answer.in_locale(locale), answer.answer.in_locale(self._other(locale))]

    def _is_yes_ignoring_years(self, answer: Answer, field: FormField, requirement: YearsRequirement | None) -> bool:
        """Um "Sim" pronto sobre experiência ("banco de dados relacional") numa pergunta que também exige anos.

        A pergunta pode exigir anos sem falar em experiência ("fez provas de conceito por mais de 3 anos?"): aí só
        conta um mínimo claro. Autorização de trabalho, PcD, consentimento e declarações não dependem de anos.
        """
        if field.kind not in self._YES_OR_NO_KINDS or not self._is_yes(answer) or self._ignores_years(answer):
            return False
        if requirement is not None:
            return True
        stated = self._requirements.parse(field.question)
        return stated is not None and bool(stated.minimums)

    def _is_yes(self, answer: Answer) -> bool:
        return answer.answer is not None and TextNormalizer.normalize(answer.answer.pt) in self._YES_TEXTS

    def _ignores_years(self, answer: Answer) -> bool:
        return any(self._NOT_ABOUT_EXPERIENCE.search(TextNormalizer.normalize(pattern)) for pattern in answer.patterns)

    @staticmethod
    def _other(locale: Locale) -> Locale:
        return Locale.EN if locale is Locale.PT else Locale.PT

    def _is_about_workplace(self, field: FormField) -> bool:
        if field.kind not in self._YES_OR_NO_KINDS or self._on_site_filter is None or self._remote_filter is None:
            return False
        question = field.question
        return bool(self._on_site_filter.first_match_in(question) or self._remote_filter.first_match_in(question))

    def _workplace_answer(self, field: FormField, application: JobApplication, locale: Locale) -> list[str]:
        """Remoto é sempre sim; presencial e híbrido dependem de onde (veja WorkplaceRule)."""
        question = field.question
        if not self._on_site_filter.first_match_in(question):
            words = self._YES
        elif self._location_policy.mentions_accepted_city(question):
            words = self._YES
        elif self._location_policy.accepts_on_site_in(application.location):
            words = self._YES
        elif self._location_policy.names_another_city(application.location):
            words = self._NO
        else:
            return []
        return [words[locale], words[self._other(locale)]]

    def _years_requirement(self, field: FormField) -> YearsRequirement | None:
        """A exigência de anos de uma pergunta de sim/não sobre experiência; None quando ela não fala em anos."""
        if field.kind not in self._YES_OR_NO_KINDS or not self._is_about_experience(field.question):
            return None
        return self._requirements.parse(field.question)

    def _is_about_experience(self, question: str) -> bool:
        if self._EXPERIENCE_WORDS.search(TextNormalizer.normalize(question)):
            return True
        return self._experience_filter is not None and self._experience_filter.first_match_in(question) is not None

    def _required_years_answer(
        self, field: FormField, requirement: YearsRequirement | None, locale: Locale
    ) -> list[str]:
        """Sim ou não conforme os anos do CV (ou da área declarada); sem certeza, fica sem resposta."""
        is_met = requirement.is_met_by(self._years_by_subject(field.question)) if requirement else None
        if is_met is None:
            return []
        words = self._YES if is_met else self._NO
        return [words[locale], words[self._other(locale)]]

    def _years_by_subject(self, question: str) -> list[float]:
        terms = self._extractor.extract(question)
        if terms:
            return [self._skills.years(term) for term in terms]
        area = self._area_in(question)
        return [area.years] if area else []

    def _experience_answer(self, field: FormField, locale: Locale) -> list[str]:
        """Sim se todas as tecnologias citadas são conhecidas (CV ou derivadas dele), não se nenhuma é.

        Sem tecnologia do glossário, vale a área declarada em skill_years.areas ("desenvolvimento de software"):
        sim quando ela tem anos de experiência.
        """
        if field.kind not in self._YES_OR_NO_KINDS or self._experience_filter is None:
            return []
        if not self._experience_filter.first_match_in(field.question):
            return []
        terms = self._extractor.extract(field.question)
        if not terms:
            area = self._area_in(field.question)
            return [self._YES[locale], self._YES[self._other(locale)]] if area and area.years > 0 else []
        known = [self._skills.knows(term) for term in terms]
        if all(known):
            words = self._YES
        elif not any(known):
            words = self._NO
        else:
            return []
        return [words[locale], words[self._other(locale)]]

    def _salary_answer(self, question: str, application: JobApplication, locale: Locale) -> list[str]:
        if locale is not Locale.PT and not self._brazil.contains(application.location):
            return []
        return [str(self._salary.expectation(question, application.description or ""))]

    def _years_answer(self, question: str) -> list[str]:
        """Tecnologias do glossário vêm do CV; sem nenhuma, vale a área declarada que aparecer na pergunta."""
        years = self._years_by_subject(question)
        return [f"{min(years):g}"] if years else []

    def _area_in(self, question: str) -> YearsArea | None:
        """A área declarada cujo padrão aparece na pergunta; vence o padrão mais longo."""
        matches = [
            (len(pattern), area)
            for area, patterns in self._area_filters
            if (pattern := patterns.first_match_in(question))
        ]
        return max(matches, key=lambda match: match[0], default=(0, None))[1]

    def _best_answer(self, question: str) -> Answer | None:
        matches = [
            (len(pattern), answer)
            for answer, patterns in self._answer_filters
            if (pattern := patterns.first_match_in(question))
        ]
        return max(matches, key=lambda match: match[0], default=(0, None))[1]

    def _choice(self, field: FormField, candidates: Sequence[str]) -> FieldAnswer | None:
        if field.kind is FieldKind.CHECKBOX:
            options = self._matcher.pick_many(field.options, candidates)
        else:
            option = self._matcher.pick(field.options, candidates)
            options = (option,) if option else ()
        return FieldAnswer.choosing(*options) if options else None

    @staticmethod
    def _text(field: FormField, text: str) -> FieldAnswer | None:
        if field.max_length is not None and len(text) > field.max_length:
            return None
        if not field.kind.accepts_text(text):
            return None
        return FieldAnswer(text=text)

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

from job_applier.cover_letter.cover_letter import LetterRequest
from job_applier.cover_letter.letter_highlights import LetterHighlights
from job_applier.cover_letter.letter_phrases import LetterPhrases
from job_applier.cover_letter.letter_presentations import LetterPresentations
from job_applier.matching.job_analysis import JobAnalysis
from job_applier.matching.job_analyzer import JobAnalyzer
from job_applier.matching.relevance_scorer import RelevanceScorer
from job_applier.models.base import Locale
from job_applier.models.base_data import BaseData
from job_applier.resume.resume_tailor import ResumeTailor


class UnsupportedLanguageError(Exception):
    """A vaga não está em português nem em inglês; a mensagem é pensada para a pessoa."""


@dataclass(frozen=True)
class WrittenLetter:
    text: str
    locale: Locale
    unwanted_area: str | None


class CoverLetterWriter:
    """Escreve a carta com frases fixas, o que a pessoa digitou e fatos do currículo base.

    Os textos do currículo entram como estão. Um trecho sem nada verdadeiro para dizer (nenhum conhecimento em
    comum, por exemplo) fica de fora.
    """

    BULLET = "•"
    _MAX_SKILLS = 5
    _MAX_COURSES = 2

    def __init__(self, base_data: BaseData, presentations: LetterPresentations, today: date) -> None:
        self._resume = base_data.resume
        self._glossary = base_data.glossary
        self._settings = base_data.settings
        self._presentations = presentations
        self._today = today

    def write(self, request: LetterRequest) -> WrittenLetter:
        analysis = JobAnalyzer(self._glossary, self._settings.resume.weights.keyword_occurrence_cap).analyze(request.job)
        analysis = replace(analysis, locale=self._locale(request, analysis))
        paragraphs = [text for text in self._paragraphs(request, analysis) if text]
        return WrittenLetter("\n\n".join(paragraphs), analysis.locale, analysis.unwanted_area)

    def _locale(self, request: LetterRequest, analysis: JobAnalysis) -> Locale:
        accepted = self._settings.filters.job_languages
        if len(accepted) == 1:
            return accepted[0]
        if request.locale:
            return request.locale
        if analysis.foreign_language:
            raise UnsupportedLanguageError(
                f"A vaga parece estar em {analysis.foreign_language}. Escolha se a carta sai em português ou em inglês."
            )
        return analysis.locale

    def _paragraphs(self, request: LetterRequest, analysis: JobAnalysis) -> Sequence[str | None]:
        phrases, job, contact = LetterPhrases(analysis.locale), request.job, self._resume.contact
        return (
            phrases.dateline(self._today, contact.location),
            f"{job.company} – {job.title}",
            phrases.say("personal_greeting", name=request.recipient) if request.recipient else phrases.say("greeting"),
            phrases.say("opening", title=job.title, company=job.company),
            self._presentation(analysis),
            request.reason,
            self._skills(analysis, phrases),
            self._highlights(analysis, phrases),
            self._education(phrases),
            self._english_level(analysis.locale, phrases),
            phrases.say("closing"),
            f"{phrases.say('farewell')}\n{contact.full_name}",
        )

    def _presentation(self, analysis: JobAnalysis) -> str:
        areas = [area.id for area in self._glossary.wanted_areas() if area.id in analysis.focus]
        return self._presentations.text_for(areas, analysis.locale) or self._resume_summary(analysis)

    def _resume_summary(self, analysis: JobAnalysis) -> str:
        return ResumeTailor(self._resume, self._glossary, self._settings.resume).tailor(analysis).summary_text

    def _skills(self, analysis: JobAnalysis, phrases: LetterPhrases) -> str | None:
        refused = {category for area in self._glossary.unwanted_areas() for category in area.categories}
        refused_terms = {term.id for term in self._glossary.terms if term.category in refused}
        asked = [
            skill.term
            for skill in self._resume.skills
            if analysis.weight_of(skill.term) and skill.term not in refused_terms
        ]
        if not asked:
            return None
        names = self._glossary.display_names(analysis.locale)
        ranked = sorted(asked, key=analysis.weight_of, reverse=True)[: self._MAX_SKILLS]
        return phrases.say("skills", skills=phrases.enumerate([names[term] for term in ranked]))

    def _highlights(self, analysis: JobAnalysis, phrases: LetterPhrases) -> str | None:
        unwanted = [area.id for area in self._glossary.unwanted_areas()]
        scorer = RelevanceScorer(analysis, self._settings.resume.weights, unwanted)
        items = LetterHighlights(self._resume).select(scorer, analysis.locale)
        if not items:
            return None
        return "\n".join([phrases.say("highlights"), *(f"{self.BULLET} {item}" for item in items)])

    def _education(self, phrases: LetterPhrases) -> str | None:
        latest = sorted(self._resume.education, key=lambda course: course.period.start, reverse=True)
        courses = [phrases.course(course, self._today) for course in latest[: self._MAX_COURSES]]
        return phrases.say("education", courses="; ".join(courses)) if courses else None

    def _english_level(self, locale: Locale, phrases: LetterPhrases) -> str | None:
        """Só na carta em inglês, para quem informou o nível."""
        if locale is not Locale.EN:
            return None
        levels = [item.level.in_locale(locale) for item in self._resume.languages if item.name.en == "English"]
        return phrases.say("english_level", level=levels[0]) if levels else None

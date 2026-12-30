from collections.abc import Sequence
from datetime import date

from job_applier.models.base import Locale
from job_applier.models.resume import Education
from job_applier.resume.resume_labels import ResumeLabels


class LetterPhrases:
    """As frases fixas da carta em cada idioma. Só elas são iguais em todas as cartas."""

    _PHRASES = {
        Locale.PT: {
            "greeting": "Prezada equipe de recrutamento,",
            "personal_greeting": "Olá, {name},",
            "opening": "Escrevo para me candidatar à vaga de {title} na empresa {company}.",
            "skills": "Entre os conhecimentos citados na vaga, tenho experiência com {skills}.",
            "highlights": "Destaques do meu trabalho:",
            "project": "projeto",
            "education": "Formação: {courses}.",
            "finished": "conclusão em {date}",
            "expected": "conclusão prevista para {date}",
            "in_progress": "em andamento",
            "closing": "Fico à disposição para uma conversa.",
            "farewell": "Atenciosamente,",
        },
        Locale.EN: {
            "greeting": "Dear Hiring Team,",
            "personal_greeting": "Dear {name},",
            "opening": "I am writing to apply for the {title} position at {company}.",
            "skills": "Among the skills mentioned in the job description, I have experience with {skills}.",
            "highlights": "Highlights of my work:",
            "project": "project",
            "education": "Education: {courses}.",
            "finished": "completed in {date}",
            "expected": "expected completion in {date}",
            "in_progress": "in progress",
            "english_level": "English level: {level}.",
            "closing": "I would be glad to talk about this opportunity.",
            "farewell": "Sincerely,",
        },
    }
    _MONTHS = {
        Locale.PT: ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
                    "outubro", "novembro", "dezembro"),
        Locale.EN: ("January", "February", "March", "April", "May", "June", "July", "August", "September",
                    "October", "November", "December"),
    }

    def __init__(self, locale: Locale) -> None:
        self._locale = locale

    def say(self, phrase: str, **values: str) -> str:
        return self._PHRASES[self._locale][phrase].format(**values)

    def enumerate(self, items: Sequence[str]) -> str:
        return ResumeLabels(self._locale).enumerate(items)

    def dateline(self, day: date, location: str) -> str:
        month = self._MONTHS[self._locale][day.month - 1]
        if self._locale is Locale.EN:
            return f"{month} {day.day}, {day.year}"
        return f"{location.split(',')[0].strip()}, {day.day} de {month} de {day.year}"

    def course(self, education: Education, today: date) -> str:
        return f"{education.degree.in_locale(self._locale)}, {education.institution} ({self._situation(education, today)})"

    def _situation(self, education: Education, today: date) -> str:
        end = education.period.end
        if end is None:
            return self.say("in_progress")
        year, month = end.split("-")
        phrase = "finished" if end <= f"{today:%Y-%m}" else "expected"
        return self.say(phrase, date=f"{month}/{year}")

from job_applier.models.answer_book import (
    Answer,
    AnswerBook,
    ExperienceRule,
    SalaryRule,
    SkillYearsRule,
    WorkplaceRule,
    YearsArea,
)
from job_applier.models.automation_settings import JobFilters
from job_applier.models.base import LocalizedText
from job_applier.onboarding.candidate_profile import CandidateProfile


class AnswerBookBuilder:
    """Monta as respostas dos formulários (respostas.json) a partir das preferências da entrevista.

    Os padrões de pergunta são os que já funcionaram em formulários reais do LinkedIn (respostas do primeiro
    usuário), sem os de tecnologia. As perguntas que só a pessoa pode responder continuam chegando como
    perguntas que travam vagas, como antes.
    """

    _CONSENT = "Confirmado, Li e concordo, Concordo, Aceito, Consinto, Autorizo, Sim"
    _PATTERNS = {
        "nivel-ingles": ["nível de inglês", "inglês", "english level", "english proficiency", "english"],
        "disponibilidade-inicio": [
            "disponibilidade para início", "quando pode começar", "aviso prévio", "start date", "notice period",
            "availability",
        ],
        "modalidade": ["modalidade", "regime de trabalho", "modelo de trabalho", "work arrangement", "work model"],
        "tipo-contratacao": ["tipo de contratação", "clt", "pj", "contract type", "employment type"],
        "mudanca-cidade": ["disponibilidade para mudança", "mudar de cidade", "relocation", "relocate"],
        "localizacao": [
            "cidade onde mora", "onde você mora", "localização", "current location", "city",
            "where do you currently live", "where do you live", "country of residence", "país de residência",
        ],
        "empresa-atual": [
            "empresa em que você trabalha atualmente", "empresa onde você trabalha atualmente", "empresa atual",
            "company where you work", "current company", "current employer",
        ],
        "ja-trabalhou-na-empresa": [
            "ever been employed at", "previously been employed by", "previously worked for this company",
            "já trabalhou nesta empresa", "já foi colaborador desta empresa",
        ],
        "idiomas-fluentes": [
            "language(s) can you speak", "languages can you speak", "languages do you speak", "idiomas você fala",
            "idiomas que você fala",
        ],
        "escolaridade": ["escolaridade", "formação acadêmica", "ensino superior", "education level", "degree"],
        "curso": ["qual seu curso", "curso", "field of study", "course"],
        "portfolio": ["portfólio", "portfolio", "website", "site pessoal", "personal site"],
        "perfil-linkedin": [
            "linkedin profile", "linkedin url", "perfil do linkedin", "perfil no linkedin", "link do linkedin",
        ],
        "como-soube-da-vaga": [
            "how did you hear", "how did you find", "como você soube", "como ficou sabendo", "onde você viu",
        ],
        "autorizacao-brasil": ["work in latin america", "work in brazil", "trabalhar no brasil",
                               "trabalhar na américa latina"],
        "consentimento-privacidade": [
            "data protection notice", "privacy notice", "privacy policy", "aviso de privacidade",
            "política de privacidade", "proteção de dados", "tratamento dos meus dados",
            "processing of my personal data",
        ],
        "declaracao-veracidade": [
            "information contained in my application is true", "i confirm that all information",
            "i certify that the information", "declaro que as informações", "confirmo que as informações",
        ],
        "noturno-sabados": [
            "período noturno", "turno da noite", "aos sábados", "finais de semana", "fins de semana", "night shift",
            "on weekends", "on saturdays",
        ],
        "pcd": ["pcd", "pessoa com deficiência", "disability"],
    }
    _SKILL_YEARS_PATTERNS = [
        "anos de experiência com", "anos de experiência em", "quantos anos", "years of experience", "how many years",
    ]
    _SALARY_PATTERNS = [
        "pretensão salarial", "expectativa salarial", "remuneração pretendida", "salary expectation",
        "salary expectations", "expected salary",
    ]
    _EXPERIENCE_PATTERNS = [
        "experiência com", "experiência em", "experiência profissional com", "experiência prática com",
        "experiência prática inicial com", "trabalhou com", "conhecimento de", "conhecimento em", "conhecimentos em",
        "conhecimento básico de", "experience with", "experience in", "experience working with", "worked with",
        "knowledge of", "familiarity with", "familiar with",
    ]
    _ON_SITE_PATTERNS = [
        "presencial", "presencialmente", "híbrido", "híbrida", "on-site", "onsite", "in-office", "in office",
        "in person", "hybrid", "no escritório",
    ]
    _REMOTE_PATTERNS = ["remoto", "remota", "remotamente", "home office", "remote", "remotely"]
    _CONTRACTOR_MULTIPLIER = 1.5

    def __init__(self, filters: JobFilters) -> None:
        self._filters = filters

    def build(self, profile: CandidateProfile) -> AnswerBook:
        preferences = profile.preferences
        return AnswerBook(
            answers=[
                Answer(id=answer_id, patterns=self._PATTERNS[answer_id], answer=self._text(text))
                for answer_id, text in self._answers(profile).items()
            ],
            skill_years=SkillYearsRule(
                patterns=self._SKILL_YEARS_PATTERNS,
                default_years=0,
                areas=[YearsArea(patterns=preferences.career.names, years=preferences.career.years)],
            ),
            salary=SalaryRule(
                patterns=self._SALARY_PATTERNS,
                minimum=preferences.salary_minimum,
                default=preferences.salary_expected,
                contractor_multiplier=self._CONTRACTOR_MULTIPLIER,
            ),
            experience=ExperienceRule(patterns=self._EXPERIENCE_PATTERNS),
            workplace=WorkplaceRule(on_site_patterns=self._ON_SITE_PATTERNS, remote_patterns=self._REMOTE_PATTERNS),
        )

    def _answers(self, profile: CandidateProfile) -> dict[str, str | None]:
        preferences = profile.preferences
        answers: dict[str, str | None] = {
            "nivel-ingles": preferences.english_level,
            "disponibilidade-inicio": preferences.start_availability,
            "modalidade": self._workplace(),
            "tipo-contratacao": "CLT ou PJ" if preferences.accepts_contractor else "CLT",
            "mudanca-cidade": self._yes_no(preferences.willing_to_relocate),
            "localizacao": profile.contact.location,
            "empresa-atual": preferences.current_company or "Não estou trabalhando no momento",
            "ja-trabalhou-na-empresa": "Não",
            "idiomas-fluentes": self._languages(profile),
            "escolaridade": preferences.education_level,
            "perfil-linkedin": str(profile.contact.linkedin_url),
            "como-soube-da-vaga": "LinkedIn",
            "autorizacao-brasil": "Sim",
            "consentimento-privacidade": self._CONSENT,
            "declaracao-veracidade": self._CONSENT,
            "noturno-sabados": self._optional_yes_no(preferences.works_nights_or_weekends),
            "pcd": self._yes_no(preferences.person_with_disability),
        }
        if profile.education:
            latest = max(profile.education, key=lambda education: education.start)
            answers["curso"] = f"{latest.degree} ({latest.institution})"
        if profile.contact.website_url:
            answers["portfolio"] = str(profile.contact.website_url)
        return answers

    def _workplace(self) -> str:
        cities = self._filters.on_site_cities
        if not cities:
            return "Remoto"
        return f"Remoto, ou presencial e híbrido em {', '.join(cities)}"

    @staticmethod
    def _languages(profile: CandidateProfile) -> str:
        if not profile.languages:
            return "Português (nativo)"
        return ", ".join(f"{language.name} ({language.level})" for language in profile.languages)

    @staticmethod
    def _yes_no(value: bool) -> str:
        return "Sim" if value else "Não"

    @classmethod
    def _optional_yes_no(cls, value: bool | None) -> str | None:
        return None if value is None else cls._yes_no(value)

    @staticmethod
    def _text(text: str | None) -> LocalizedText | None:
        return LocalizedText(pt=text) if text else None

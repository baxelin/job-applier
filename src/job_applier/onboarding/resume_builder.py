import difflib
from collections.abc import Iterable

from job_applier.models.base import LocalizedText
from job_applier.models.glossary import Glossary
from job_applier.models.resume import (
    Bullet,
    Certification,
    CertificationStatus,
    Contact,
    Education,
    Experience,
    Language,
    Period,
    Resume,
    Skill,
    Summary,
)
from job_applier.onboarding.candidate_profile import (
    CandidateProfile,
    ProfileBullet,
    ProfileExperience,
    ProfileSkill,
)


class ProfileError(Exception):
    """O perfil tem problemas que a pessoa precisa corrigir; cada item é uma frase em português simples."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


class GlossaryReferences:
    """Confere se as áreas e as habilidades citadas no perfil existem no glossário da pessoa, sugerindo a mais
    parecida quando não existem (erro de digitação da IA ou da pessoa)."""

    def __init__(self, glossary: Glossary) -> None:
        self._areas = [area.id for area in glossary.areas]
        self._terms = sorted(glossary.term_ids())

    def problems(self, profile: CandidateProfile) -> list[str]:
        problems = []
        for number, summary in enumerate(profile.summaries, start=1):
            problems += self._unknown(summary.areas, self._areas, f"Resumo {number}", "a área")
        for number, experience in enumerate(profile.experiences, start=1):
            for bullet_number, bullet in enumerate(experience.bullets, start=1):
                where = f"Experiência {number} ({experience.company}), realização {bullet_number}"
                problems += self._unknown(bullet.areas, self._areas, where, "a área")
                problems += self._unknown(bullet.terms, self._terms, where, "o termo")
        problems += self._unknown((skill.term for skill in profile.skills), self._terms, "Habilidades", "o termo")
        return problems

    @staticmethod
    def _unknown(values: Iterable[str], known: list[str], where: str, kind: str) -> list[str]:
        problems = []
        for value in values:
            if value in known:
                continue
            suggestion = difflib.get_close_matches(value, known, n=1)
            hint = f' Você quis dizer "{suggestion[0]}"?' if suggestion else ""
            problems.append(f'{where}: {kind} "{value}" não existe no glossário.{hint}')
        return problems


class ResumeBuilder:
    """Transforma o perfil da entrevista no currículo base (cv_base.json), com as tags que o gerador usa.

    Tags vêm das áreas e termos indicados; o que não indica nada vale para todas as áreas desejadas. A skill
    é marcada com as áreas cujas categorias incluem a categoria do termo (ferramentas: todas as desejadas).
    """

    def __init__(self, glossary: Glossary) -> None:
        self._glossary = glossary
        self._references = GlossaryReferences(glossary)
        self._wanted = [area.id for area in glossary.wanted_areas()]
        self._category_of = {term.id: term.category for term in glossary.terms}

    def build(self, profile: CandidateProfile) -> Resume:
        problems = self._references.problems(profile)
        if problems:
            raise ProfileError(problems)
        contact = profile.contact
        return Resume(
            contact=Contact(
                full_name=contact.full_name,
                email=contact.email,
                phone=contact.phone,
                location=contact.location,
                linkedin_url=contact.linkedin_url,
                website_url=contact.website_url,
            ),
            summaries=[
                Summary(id=f"resumo-{number}", tags=summary.areas, text=LocalizedText(pt=summary.text))
                for number, summary in enumerate(profile.summaries, start=1)
            ],
            experiences=[self._experience(experience) for experience in profile.experiences],
            education=[
                Education(
                    degree=LocalizedText(pt=education.degree),
                    institution=education.institution,
                    period=Period(start=education.start, end=education.end),
                )
                for education in profile.education
            ],
            skills=[self._skill(skill) for skill in profile.skills],
            languages=[
                Language(name=LocalizedText(pt=language.name), level=LocalizedText(pt=language.level))
                for language in profile.languages
            ],
            certifications=[
                Certification(
                    name=certification.name,
                    status=CertificationStatus.COMPLETED if certification.completed else CertificationStatus.IN_PROGRESS,
                )
                for certification in profile.certifications
            ],
        )

    def _experience(self, experience: ProfileExperience) -> Experience:
        areas = self._unique(area for bullet in experience.bullets for area in bullet.areas)
        return Experience(
            role=LocalizedText(pt=experience.role),
            company=experience.company,
            period=Period(start=experience.start, end=experience.end),
            tags=areas or self._wanted,
            bullets=[self._bullet(bullet) for bullet in experience.bullets],
        )

    def _bullet(self, bullet: ProfileBullet) -> Bullet:
        tags = self._unique([*(bullet.areas or self._wanted), *bullet.terms])
        return Bullet(text=LocalizedText(pt=bullet.text), tags=tags)

    def _skill(self, skill: ProfileSkill) -> Skill:
        category = self._category_of[skill.term]
        areas = [area.id for area in self._glossary.wanted_areas() if category in area.categories]
        return Skill(term=skill.term, years=skill.years, tags=areas or self._wanted)

    @staticmethod
    def _unique(values: Iterable[str]) -> list[str]:
        return list(dict.fromkeys(values))

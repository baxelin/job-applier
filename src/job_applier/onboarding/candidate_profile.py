from typing import Annotated, Self

from pydantic import Field, HttpUrl, StringConstraints, model_validator

from job_applier.models.base import NonEmptyText, Slug, StrictModel
from job_applier.models.resume import YearMonth

Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class ProfileContact(StrictModel):
    full_name: NonEmptyText
    email: Email
    phone: NonEmptyText
    location: NonEmptyText
    linkedin_url: HttpUrl
    website_url: HttpUrl | None = None


class ProfileSummary(StrictModel):
    """Um resumo profissional, para vagas das áreas indicadas. "{stack}" é trocado pelas habilidades da vaga."""

    areas: list[Slug] = Field(min_length=1)
    text: NonEmptyText


class ProfileBullet(StrictModel):
    """Uma realização da experiência; areas e terms dizem para que vagas ela é mais relevante."""

    text: NonEmptyText
    areas: list[Slug] = []
    terms: list[Slug] = []


class ProfilePeriod(StrictModel):
    """Início e fim (AAAA-MM); sem fim = em andamento."""

    start: YearMonth
    end: YearMonth | None = None

    @model_validator(mode="after")
    def _end_not_before_start(self) -> Self:
        if self.end is not None and self.end < self.start:
            raise ValueError(f"a data de fim ({self.end}) é anterior à de início ({self.start})")
        return self


class ProfileExperience(ProfilePeriod):
    role: NonEmptyText
    company: NonEmptyText
    bullets: list[ProfileBullet] = Field(min_length=1)


class ProfileEducation(ProfilePeriod):
    degree: NonEmptyText
    institution: NonEmptyText


class ProfileSkill(StrictModel):
    term: Slug
    years: float = Field(ge=0)


class ProfileLanguage(StrictModel):
    name: NonEmptyText
    level: NonEmptyText


class ProfileCertification(StrictModel):
    name: NonEmptyText
    completed: bool = True


class CareerExperience(StrictModel):
    """Como a pessoa chama a própria área ("recursos humanos", "rh") e há quantos anos trabalha nela: responde
    "quantos anos de experiência em RH?", que não cita nenhum termo do glossário."""

    names: list[NonEmptyText] = Field(min_length=1)
    years: float = Field(ge=0)


class JobPreferences(StrictModel):
    """Respostas fixas dos formulários de candidatura."""

    salary_minimum: int = Field(gt=0)
    salary_expected: int = Field(gt=0)
    accepts_contractor: bool
    start_availability: NonEmptyText
    current_company: NonEmptyText | None = None
    willing_to_relocate: bool
    person_with_disability: bool
    works_nights_or_weekends: bool | None = None
    education_level: NonEmptyText
    english_level: NonEmptyText
    career: CareerExperience

    @model_validator(mode="after")
    def _expected_salary_not_below_minimum(self) -> Self:
        if self.salary_expected < self.salary_minimum:
            raise ValueError(
                f"a pretensão salarial ({self.salary_expected}) não pode ser menor que o piso ({self.salary_minimum})"
            )
        return self


class CandidateProfile(StrictModel):
    """O que sai da entrevista do onboarding (perfil.json): os dados do currículo e as preferências, num formato
    simples o bastante para uma IA de chat preencher. O importador transforma em cv_base.json e respostas.json."""

    contact: ProfileContact
    summaries: list[ProfileSummary] = Field(min_length=2, max_length=4)
    experiences: list[ProfileExperience] = Field(min_length=1)
    education: list[ProfileEducation] = []
    skills: list[ProfileSkill] = Field(min_length=1)
    languages: list[ProfileLanguage] = []
    certifications: list[ProfileCertification] = []
    preferences: JobPreferences

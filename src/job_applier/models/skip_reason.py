import re
from collections.abc import Mapping
from enum import StrEnum
from typing import ClassVar, Self

from job_applier.models.job_application import ApplicationStatus, JobApplication


class SkipReason(StrEnum):
    """Por que uma vaga foi ignorada, reconhecido pelo texto que o próprio programa grava na observação ou no log.

    Um texto novo de vaga ignorada precisa entrar em SkipReasonTexts; senão, a vaga cai em UNKNOWN.
    """

    BLOCKED_COMPANY = "empresa_bloqueada"
    LOCATION = "local"
    TITLE = "titulo"
    REPEATED = "repetida"
    LOW_FIT = "aderencia"
    UNWANTED_AREA = "area_recusada"
    LANGUAGE = "idioma"
    CLOSED = "encerrada"
    NO_FORM = "sem_botao"
    UNKNOWN = "sem_motivo"

    @property
    def label(self) -> str:
        return SkipReasonTexts.LABELS[self]

    @classmethod
    def of(cls, job: JobApplication) -> Self | None:
        """None quando a vaga não foi ignorada ou foi a pessoa que a descartou."""
        if job.status is not ApplicationStatus.SKIPPED or job.is_discarded:
            return None
        if not job.notes and job.is_unwanted_role:
            return cls.UNWANTED_AREA
        return cls.of_text(job.notes or "")

    @classmethod
    def of_text(cls, text: str) -> Self:
        patterns = SkipReasonTexts.PATTERNS.items()
        return next((reason for reason, pattern in patterns if pattern.match(text)), cls.UNKNOWN)


class SkipReasonTexts:
    LABELS: ClassVar[Mapping[SkipReason, str]] = {
        SkipReason.BLOCKED_COMPANY: "Empresa bloqueada",
        SkipReason.LOCATION: "Fora do local aceito",
        SkipReason.TITLE: "Título proibido",
        SkipReason.REPEATED: "Vaga repetida",
        SkipReason.LOW_FIT: "Aderência abaixo do mínimo",
        SkipReason.UNWANTED_AREA: "Área recusada",
        SkipReason.LANGUAGE: "Idioma não aceito",
        SkipReason.CLOSED: "Vaga encerrada",
        SkipReason.NO_FORM: "Sem o formulário de candidatura",
        SkipReason.UNKNOWN: "Sem motivo registrado",
    }
    PATTERNS: ClassVar[Mapping[SkipReason, re.Pattern[str]]] = {
        reason: re.compile(pattern, re.IGNORECASE)
        for reason, pattern in {
            SkipReason.BLOCKED_COMPANY: r"empresa bloqueada",
            SkipReason.LOCATION: r"(presencial|híbrida|sem modalidade remota) fora de ",
            SkipReason.TITLE: r"título contém ",
            SkipReason.REPEATED: r"vaga repetida|republicação",
            SkipReason.LOW_FIT: r"aderência de \d+% abaixo",
            SkipReason.LANGUAGE: r"vaga em .+, idioma não aceito",
            SkipReason.UNWANTED_AREA: r"vaga de ",
            SkipReason.CLOSED: r"vaga encerrada|vaga não aceita mais candidaturas",
            SkipReason.NO_FORM: r"(a vaga não mostra )?o botão de candidatura simplificada",
        }.items()
    }

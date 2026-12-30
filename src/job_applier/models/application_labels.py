from collections.abc import Mapping
from typing import ClassVar

from job_applier.models.company_response import ResponseStage
from job_applier.models.job_application import ApplicationStatus, JobApplication
from job_applier.models.job_posting import ApplyType


class ApplicationLabels:
    """Os nomes que a pessoa lê, iguais na planilha e no painel."""

    STATUS: ClassVar[Mapping[ApplicationStatus, str]] = {
        ApplicationStatus.CV_GENERATED: "CV gerado",
        ApplicationStatus.MANUAL_APPLICATION_PENDING: "Pendente – aplicar manualmente",
        ApplicationStatus.UNKNOWN_QUESTION_PENDING: "Pendente – pergunta sem resposta",
        ApplicationStatus.REHEARSED: "Ensaio OK",
        ApplicationStatus.SUBMISSION_STARTED: "Envio sem confirmação – conferir",
        ApplicationStatus.APPLIED: "Candidatura enviada",
        ApplicationStatus.SKIPPED: "Ignorada",
        ApplicationStatus.FAILED: "Erro",
    }
    APPLY_TYPE: ClassVar[Mapping[ApplyType, str]] = {
        ApplyType.EASY_APPLY: "Candidatura simplificada",
        ApplyType.EXTERNAL: "Site da empresa",
        ApplyType.CLOSED: "Encerrada",
        ApplyType.UNKNOWN: "Desconhecida",
    }
    RESPONSE: ClassVar[Mapping[ResponseStage, str]] = {
        ResponseStage.UNDER_REVIEW: "Em análise",
        ResponseStage.INTERVIEW: "Entrevista",
        ResponseStage.OFFER: "Proposta",
        ResponseStage.REJECTED: "Recusa",
    }
    APPLY_CHECK = "Conferir como se candidatar"
    ANSWERED = "Pergunta já respondida – pode tentar de novo"
    WAITING_ANSWER = "Esperando a sua resposta"
    DISCARDED = "Descartada por você"

    @classmethod
    def situation_of(cls, job: JobApplication) -> str:
        """O status da vaga; a que não tem botão de candidatura reconhecido ganha nome próprio."""
        return cls.APPLY_CHECK if job.needs_apply_check else cls.status_of(job)

    @classmethod
    def status_of(cls, job: JobApplication) -> str:
        """O status da vaga, separando a que a pessoa descartou da que os filtros ignoraram."""
        return cls.DISCARDED if job.is_discarded else cls.STATUS[job.status]

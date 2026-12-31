from datetime import date, datetime
from enum import StrEnum

from pydantic import Field

from job_applier.models.base import NonEmptyText, StrictModel
from job_applier.models.company_response import CompanyResponse, ResponseStage
from job_applier.models.form_field import FieldKind
from job_applier.models.job_posting import ApplyType
from job_applier.models.recruiting_platform import RecruitingPlatform, RecruitingPlatformCatalog


class ApplicationStatus(StrEnum):
    """Situação da vaga.

    SUBMISSION_STARTED é gravada antes do clique em enviar e só sai daí com a confirmação do site: a
    candidatura pode ter sido enviada, então nenhuma fila inclui essas vagas e cabe à pessoa conferir no site.
    """

    CV_GENERATED = "cv_gerado"
    MANUAL_APPLICATION_PENDING = "pendente_aplicar_manualmente"
    UNKNOWN_QUESTION_PENDING = "pendente_pergunta"
    REHEARSED = "ensaio_ok"
    SUBMISSION_STARTED = "envio_iniciado"
    APPLIED = "candidatura_enviada"
    SKIPPED = "ignorada"
    FAILED = "erro"


class MarkingAction(StrEnum):
    """O que a pessoa marcou no painel."""

    APPLIED = "me_candidatei"
    CONFIRMED_SENT = "foi_enviada"
    CONFIRMED_NOT_SENT = "nao_foi_enviada"
    DISCARDED = "descartada"


class JobApplication(StrictModel):
    """Registro de uma vaga processada: análise, CV gerado e situação da candidatura.

    marking é a marcação da pessoa que ainda vale: some quando o robô muda a vaga depois. Fica em outra tabela, e
    só ApplicationRepository.list_all a preenche. O mesmo vale para response, o retorno mais recente da empresa,
    para response_stages, os de todo o histórico, e para searches, as buscas que encontraram a vaga (a primeira antes).
    can_be_retried diz se uma vaga pendente de pergunta já tem todas as respostas; só PendingJobs o preenche.
    """

    id: int | None = None
    job_key: NonEmptyText
    company: NonEmptyText
    title: NonEmptyText
    location: str | None = None
    url: str | None = None
    description: str | None = None
    locale: NonEmptyText
    focus: NonEmptyText
    is_unwanted_role: bool
    fit_percentage: int = Field(ge=0, le=100)
    matched_terms: tuple[str, ...] = ()
    missing_terms: tuple[str, ...] = ()
    resume_path: str | None = None
    apply_type: str | None = None
    external_apply_url: str | None = None
    applicants: int | None = None
    posted_on: date | None = None
    status: ApplicationStatus = ApplicationStatus.CV_GENERATED
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None = None
    marking: MarkingAction | None = None
    response: CompanyResponse | None = None
    response_stages: tuple[ResponseStage, ...] = ()
    searches: tuple[str, ...] = ()
    can_be_retried: bool = False

    @property
    def version(self) -> str:
        """Identifica o estado da vaga, para nunca gravar por cima de uma mudança que a pessoa não viu."""
        return f"{self.status.value}|{self.updated_at.isoformat()}"

    @property
    def is_discarded(self) -> bool:
        """Descartada pela pessoa, e não pelos filtros."""
        return self.status is ApplicationStatus.SKIPPED and self.marking is MarkingAction.DISCARDED

    @property
    def focus_areas(self) -> list[str]:
        """As áreas da vaga: focus junta as de uma vaga de várias ("dev + devops")."""
        return self.focus.split(" + ")

    @property
    def first_search(self) -> str | None:
        return self.searches[0] if self.searches else None

    @property
    def awaits_response(self) -> bool:
        """Candidatura enviada sem nenhum retorno da empresa."""
        return self.status is ApplicationStatus.APPLIED and self.response is None

    @property
    def needs_apply_check(self) -> bool:
        """O botão de candidatura não foi reconhecido: a pessoa confere no LinkedIn como se candidatar."""
        return self.status is ApplicationStatus.MANUAL_APPLICATION_PENDING and self.apply_type == ApplyType.UNKNOWN

    @property
    def is_ready_to_send(self) -> bool:
        """Candidatura simplificada com CV que o próximo "aplicar" envia, sem contar as pendentes de pergunta."""
        return (
            self.apply_type == ApplyType.EASY_APPLY
            and self.resume_path is not None
            and self.status in (ApplicationStatus.CV_GENERATED, ApplicationStatus.REHEARSED)
        )

    @property
    def may_be_sent_by_the_robot(self) -> bool:
        """Está numa fila de envio automático, contando a de repetir as pendentes de pergunta."""
        return self.is_ready_to_send or (
            self.apply_type == ApplyType.EASY_APPLY
            and self.resume_path is not None
            and self.status is ApplicationStatus.UNKNOWN_QUESTION_PENDING
        )

    @property
    def platform(self) -> RecruitingPlatform | None:
        """Onde a candidatura é feita; None quando não se sabe."""
        if self.apply_type == ApplyType.EASY_APPLY:
            return RecruitingPlatformCatalog.LINKEDIN
        return RecruitingPlatformCatalog.of(self.external_apply_url)

    @property
    def is_on_inhire(self) -> bool:
        """A candidatura é no site da InHire, onde o robô preenche e a pessoa envia."""
        platform = RecruitingPlatformCatalog.of(self.external_apply_url)
        return self.apply_type == ApplyType.EXTERNAL and platform == RecruitingPlatformCatalog.INHIRE

    @property
    def apply_page(self) -> str | None:
        """Onde conferir a candidatura: o site da empresa, quando houver, ou a página do LinkedIn."""
        return self.external_apply_url or self.url


class UnknownQuestion(StrictModel):
    """Pergunta de formulário que o robô não soube responder, para a pessoa responder no painel.

    Só PendingJobs preenche os campos a partir de max_length. reply é o que o robô responderia hoje; answer_id e
    answer_version, a resposta gravada para a pergunta inteira; misfits, em quais vagas ela não serve e por quê.
    """

    id: int | None = None
    question: NonEmptyText
    occurrences: int = Field(ge=1)
    last_company: str | None = None
    last_title: str | None = None
    last_status: ApplicationStatus | None = None
    last_job_updated_at: datetime | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    field_kind: FieldKind | None = None
    options: tuple[str, ...] = ()
    max_length: int | None = None
    reply: str | None = None
    answer_id: str | None = None
    answer_version: str = ""
    misfits: tuple[str, ...] = ()

    @property
    def is_choice(self) -> bool:
        """Campo de escolha com as opções conhecidas: a resposta é uma (ou, na caixa de seleção, várias) delas."""
        return self.field_kind in FieldKind.choices() and bool(self.options)

    @property
    def is_number(self) -> bool:
        return self.field_kind is FieldKind.NUMBER

    @property
    def is_answerable(self) -> bool:
        """Falso quando a resposta gravada nunca seria usada e a pergunta só pode ser respondida no LinkedIn."""
        return self.field_kind is None or self.field_kind.is_answerable

    @property
    def allows_many(self) -> bool:
        return self.field_kind is FieldKind.CHECKBOX

    @property
    def blocks_a_job(self) -> bool:
        """A última vaga em que apareceu continua pendente por ela, na tentativa mais recente da vaga.

        As outras vagas que ela trava só PendingJobs conhece. Uma pergunta de tentativa anterior, respondida por regra nova, não trava mais nada.
        """
        return (
            self.last_status is ApplicationStatus.UNKNOWN_QUESTION_PENDING
            and self.last_job_updated_at is not None
            and self.last_seen_at >= self.last_job_updated_at
        )


class ScanStatus(StrEnum):
    RUNNING = "em_andamento"
    COMPLETED = "concluida"
    STOPPED = "interrompida"


class ScanRun(StrictModel):
    """Uma execução da varredura de vagas, com o motivo de término."""

    id: int | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: ScanStatus = ScanStatus.RUNNING
    reason: str | None = None
    jobs_seen: int = Field(default=0, ge=0)
    jobs_recorded: int = Field(default=0, ge=0)

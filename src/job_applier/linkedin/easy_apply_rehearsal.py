import logging
from collections.abc import Callable
from typing import Any

from job_applier.linkedin.easy_apply_form import ApplicationForm
from job_applier.linkedin.easy_apply_run import EasyApplyRun
from job_applier.linkedin.rehearsal_evidence import RehearsalEvidence
from job_applier.models.job_application import JobApplication

logger = logging.getLogger(__name__)


class EasyApplyRehearsal(EasyApplyRun):
    """Modo de ensaio: preenche o formulário de cada vaga simplificada e descarta antes de enviar.

    Cada vaga deixa prints e um respostas.txt em data/ensaios. Por padrão só entram vagas nunca tentadas;
    com retry_pending, as pendentes de pergunta e as com erro voltam para a fila depois das novas;
    only_retryable tira as pendentes que travariam de novo.
    """

    _SNAPSHOT_PREFIX = "ensaio"

    def __init__(
        self,
        *args: Any,
        retry_pending: bool = False,
        only_retryable: Callable[[list[JobApplication]], list[JobApplication]] = list,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._retry_pending = retry_pending
        self._only_retryable = only_retryable

    @property
    def finished_label(self) -> str:
        return "prontas para envio"

    def _jobs(self) -> list[JobApplication]:
        """O limite vem depois do filtro: a vaga que fica de fora não ocupa o lugar de outra."""
        return self._only_retryable(
            self._applications.list_ready_for_easy_apply(retry_pending=self._retry_pending)
        )[: self._max_jobs]

    def _finish(self, form: ApplicationForm, application: JobApplication, evidence: RehearsalEvidence) -> None:
        self._discard(form, self._job_id(application))
        self._tracker.record_rehearsal_ready(application, f"Ensaio em {evidence.folder.name}")
        evidence.record_result("pronta para enviar (nada foi enviado)")
        self._count_success(self.finished_label)
        logger.info("Resultado: pronta para enviar, nada foi enviado (%s)", evidence.folder.name)

    def _completion_message(self) -> str:
        return "Ensaio concluído, nada foi enviado."

from datetime import date

from job_applier.storage.unreadable_job_repository import UnreadableJobRepository


class UnreadableJobs:
    """Vagas que não puderam ser lidas: impede que uma só segure a busca na janela antiga para sempre.

    Uma falha segura a janela da busca, para a vaga ser tentada de novo na próxima execução. Depois de falhar em
    DAYS_BEFORE_GIVING_UP dias diferentes, a vaga é abandonada: não é mais aberta nem segura a busca, e o motivo
    da execução traz o link dela. Conta dias, e não tentativas, para uma instabilidade de uma tarde não bastar.

    As falhas só são gravadas no fim da execução (save). Se ela parou porque várias páginas seguidas falharam, o
    problema é do site, e não das vagas: forget descarta as falhas.
    """

    DAYS_BEFORE_GIVING_UP = 3

    def __init__(self, repository: UnreadableJobRepository | None) -> None:
        self._repository = repository
        self._failed_now: set[str] = set()

    def is_abandoned(self, linkedin_id: str) -> bool:
        return self._repository is not None and (
            self._repository.failed_days(linkedin_id) >= self.DAYS_BEFORE_GIVING_UP
        )

    def failed_in_this_run(self, linkedin_id: str) -> bool:
        return linkedin_id in self._failed_now

    def add(self, linkedin_id: str) -> None:
        self._failed_now.add(linkedin_id)

    def forget(self) -> None:
        self._failed_now.clear()

    def save(self, day: date) -> None:
        if self._repository:
            for linkedin_id in sorted(self._failed_now):
                self._repository.record_failure(linkedin_id, day)

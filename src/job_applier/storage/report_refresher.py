import logging
import threading
from collections.abc import Callable

from job_applier.storage.excel_report_writer import SpreadsheetLockedError

logger = logging.getLogger(__name__)


class ReportRefresher:
    """Refaz a planilha depois de uma mudança no painel, que já está no banco: se não der agora, ela se atualiza no
    próximo comando.

    Com um comando rodando, quem refaz a planilha é ele: os dois gravariam o mesmo arquivo ao mesmo tempo.
    """

    def __init__(self, refresh: Callable[[], None], is_busy: Callable[[], bool]) -> None:
        self._refresh = refresh
        self._is_busy = is_busy
        self._lock = threading.Lock()

    def refresh(self) -> bool:
        """Falso quando a planilha não foi atualizada."""
        if self._is_busy():
            return False
        try:
            with self._lock:
                self._refresh()
        except (SpreadsheetLockedError, OSError) as error:
            logger.warning("%s", error)
            return False
        return True

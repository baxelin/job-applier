import contextlib
from pathlib import Path

from job_applier.run_activity import ProcessLock


class OpenPanel:
    """O painel aberto de uma pasta: a trava diz se existe um, e o arquivo ao lado diz em que endereço ele está.

    Os dois ficam na pasta da pessoa, então o painel de uma nunca é confundido com o de outra. O endereço só vale
    enquanto a trava está presa: o que sobrou de um programa encerrado à força é apagado por quem abre depois.
    """

    def __init__(self, folder: Path, environment: str) -> None:
        self._lock = ProcessLock(folder / f"painel.{environment}.lock")
        self._address = folder / f"painel.{environment}.endereco"

    def claim(self) -> bool:
        """Vira o painel desta pasta; falso quando já existe um aberto."""
        if not self._lock.acquire_patiently():
            return False
        self.withdraw()
        return True

    def publish(self, url: str) -> None:
        self._address.write_text(url, encoding="utf-8")

    def address(self) -> str | None:
        """O endereço do painel aberto; None enquanto ele ainda abre ou já está fechando."""
        try:
            return self._address.read_text(encoding="utf-8") or None
        except OSError:
            return None

    def withdraw(self) -> None:
        with contextlib.suppress(OSError):
            self._address.unlink(missing_ok=True)

    def release(self) -> None:
        if self._lock.is_held:
            self.withdraw()
            self._lock.release()

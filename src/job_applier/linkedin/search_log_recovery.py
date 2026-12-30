import re
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

from job_applier.storage.job_discovery_repository import JobDiscoveryRepository, JobFound, JobSkipped


class SearchLogRecovery:
    """Recupera dos logs (data/logs/AAAA-MM-DD.log) qual busca abriu cada vaga e quais foram puladas na lista.

    É a única fonte para as vagas vistas por versões que não gravavam isso no banco. Depende dos textos que o
    JobScanner escreve. Pode rodar de novo à vontade: o que já está gravado não muda.
    """

    _LINE = re.compile(r"(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d) (.*)")
    _SEARCH = re.compile(r"Busca: (.+?)(?:, (?:publicadas nas últimas \d+ h|sem limite de data))?$")
    _OPENED = re.compile(r"Abrindo vaga (\d+)\.$")
    _SKIPPED = re.compile(r"Pulada na lista, sem abrir: vaga (\d+) \((.+)\)$")

    def __init__(self, logs_dir: Path, discoveries: JobDiscoveryRepository) -> None:
        self._logs_dir = logs_dir
        self._discoveries = discoveries

    def run(self) -> None:
        self._discoveries.record([item for path in sorted(self._logs_dir.glob("*.log")) for item in self._read(path)])

    def _read(self, path: Path) -> Iterator[JobFound | JobSkipped]:
        try:
            started_on = date.fromisoformat(path.stem)
        except ValueError:
            return
        search = None
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                parts = self._LINE.match(line)
                if parts is None:
                    continue
                text = parts[6]
                if found := self._SEARCH.match(text):
                    search = found[1]
                elif (found := self._OPENED.match(text)) and search:
                    yield JobFound(found[1], search, self._moment(started_on, parts))
                elif found := self._SKIPPED.match(text):
                    yield JobSkipped(found[1], found[2], self._moment(started_on, parts))

    @staticmethod
    def _moment(started_on: date, parts: re.Match[str]) -> datetime:
        """A linha não traz o ano, e uma execução pode atravessar a virada: o arquivo leva o dia em que ela começou."""
        day, month, hour, minute, second = (int(parts[number]) for number in range(1, 6))
        year = started_on.year + ((month, day) < (started_on.month, started_on.day))
        return datetime(year, month, day, hour, minute, second)

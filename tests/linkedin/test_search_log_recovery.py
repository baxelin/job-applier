from datetime import datetime

import pytest

from job_applier.linkedin.search_log_recovery import SearchLogRecovery
from job_applier.storage.job_discovery_repository import JobFound, JobSkipped


class FakeDiscoveries:
    def __init__(self) -> None:
        self.recorded: list[JobFound | JobSkipped] = []

    def record(self, items) -> None:
        self.recorded.extend(items)

    def list_skipped(self):
        return []


@pytest.fixture
def recover(tmp_path):
    def run(**files: str) -> list[JobFound | JobSkipped]:
        for name, text in files.items():
            (tmp_path / f"{name.removeprefix('d').replace('_', '-')}.log").write_text(text, encoding="utf-8")
        discoveries = FakeDiscoveries()
        SearchLogRecovery(tmp_path, discoveries).run()
        return discoveries.recorded

    return run


class TestSearchLogRecovery:
    def test_reads_which_search_opened_or_skipped_each_job(self, recover):
        found = recover(
            d2026_11_19=(
                "19/11 12:00:00 Busca: Dev (Júnior) (São Paulo, SP), publicadas nas últimas 720 h\n"
                "19/11 12:00:05 Abrindo vaga 11.\n"
                "19/11 12:00:09 CV gerado: X - Y (aderência 80%)\n"
                "19/11 12:00:10 Pulada na lista, sem abrir: vaga 12 (empresa bloqueada: Jobbol)\n"
                "19/11 12:01:00 Busca: DevOps (Brasil), sem limite de data\n"
                "19/11 12:01:05 Abrindo vaga 13.\n"
            )
        )

        assert found == [
            JobFound("11", "Dev (Júnior) (São Paulo, SP)", datetime(2026, 11, 19, 12, 0, 5)),
            JobSkipped("12", "empresa bloqueada: Jobbol", datetime(2026, 11, 19, 12, 0, 10)),
            JobFound("13", "DevOps (Brasil)", datetime(2026, 11, 19, 12, 1, 5)),
        ]

    def test_the_first_logs_did_not_have_the_date_window(self, recover):
        [found] = recover(d2026_11_19="19/11 12:19:02 Busca: Dev (São Paulo, SP)\n19/11 12:19:09 Abrindo vaga 1.\n")

        assert found.search == "Dev (São Paulo, SP)"

    def test_a_job_title_cannot_pass_for_a_log_line(self, recover):
        text = "19/11 12:00:00 CV gerado: X - Busca: Falsa (Brasil), sem limite de data\n Abrindo vaga 1.\n"

        assert recover(d2026_11_19=text) == []

    def test_an_opened_job_without_a_known_search_is_left_out(self, recover):
        assert recover(d2026_11_19="19/11 12:00:05 Abrindo vaga 11.\n") == []

    def test_a_run_that_crossed_the_new_year(self, recover):
        [found] = recover(
            d2026_12_31="31/12 23:59:00 Busca: Dev (Brasil), sem limite de data\n01/01 00:00:30 Abrindo vaga 1.\n"
        )

        assert found.found_at == datetime(2027, 1, 1, 0, 0, 30)

    def test_ignores_what_is_not_a_log(self, recover, tmp_path):
        (tmp_path / "notas.log").write_text("19/11 12:00:00 Busca: Dev (Brasil), sem limite de data", encoding="utf-8")
        (tmp_path / "2026-11-20.log").write_bytes(b"\xff\xfe lixo\n99/99 99:99:99 Abrindo vaga 1.\n")

        assert recover() == []

    def test_without_the_folder(self, tmp_path):
        SearchLogRecovery(tmp_path / "logs", FakeDiscoveries()).run()

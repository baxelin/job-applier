import subprocess
import sys

import pytest

from job_applier.run_activity import RunActivity

HOLD = """
import sys, time
from pathlib import Path
from job_applier.run_activity import RunActivity
with RunActivity(Path(sys.argv[1]), "windows").running(7):
    print("rodando", flush=True)
    time.sleep(60)
"""


@pytest.fixture
def activity(tmp_path) -> RunActivity:
    return RunActivity(tmp_path / "execucoes", "windows")


class TestRunActivity:
    def test_a_run_is_only_abandoned_after_it_ends(self, activity, tmp_path):
        with activity.running(7):
            assert not activity.is_abandoned(7)

        assert activity.is_abandoned(7)
        assert list((tmp_path / "execucoes").iterdir()) == []

    def test_a_run_from_before_the_locks_is_abandoned(self, activity):
        assert activity.is_abandoned(7)

    def test_a_process_killed_by_force_leaves_an_abandoned_run(self, activity, tmp_path):
        folder = tmp_path / "execucoes"
        process = subprocess.Popen([sys.executable, "-c", HOLD, str(folder)], stdout=subprocess.PIPE, text=True)
        try:
            assert process.stdout.readline().strip() == "rodando"
            assert not activity.is_abandoned(7)
        finally:
            process.kill()
            process.wait()
            process.stdout.close()

        assert activity.is_abandoned(7)
        assert list(folder.iterdir()) == []

    def test_a_run_of_another_environment_is_never_judged(self, activity, tmp_path):
        """O Docker e o Windows não enxergam as travas um do outro."""
        docker = tmp_path / "execucoes" / "7.docker.lock"
        docker.parent.mkdir()
        docker.touch()

        assert not activity.is_abandoned(7)
        assert docker.exists()

    def test_a_folder_that_cannot_hold_the_lock_does_not_stop_the_run(self, tmp_path):
        blocked = tmp_path / "execucoes"
        blocked.write_text("um arquivo no lugar da pasta", encoding="utf-8")

        with RunActivity(blocked, "windows").running(7):
            pass

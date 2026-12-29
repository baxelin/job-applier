import subprocess
import sys

import pytest

from job_applier.run_activity import BrowserInUseError, BrowserUse, ProcessLock, RunActivity

HOLD = """
import sys, time
from pathlib import Path
from job_applier.run_activity import RunActivity
with RunActivity(Path(sys.argv[1]), "windows").running(7):
    print("rodando", flush=True)
    time.sleep(60)
"""

HOLD_BROWSER = """
import sys, time
from pathlib import Path
from job_applier.run_activity import BrowserUse
with BrowserUse(Path(sys.argv[1]), "computador").exclusive():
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


class TestProcessLock:
    def test_insists_for_a_moment_before_giving_up(self, tmp_path, monkeypatch):
        """O Windows demora alguns milissegundos para soltar a trava de um processo morto."""
        holder, waiting = ProcessLock(tmp_path / "a.lock"), ProcessLock(tmp_path / "a.lock")
        assert holder.acquire()
        monkeypatch.setattr("job_applier.run_activity.time.sleep", lambda seconds: holder.release())

        assert waiting.acquire_patiently()
        waiting.release()


class TestBrowserUse:
    def test_only_one_command_uses_the_browser_of_a_folder(self, tmp_path):
        first, second = BrowserUse(tmp_path / "execucoes", "computador"), BrowserUse(tmp_path / "execucoes", "computador")

        assert not second.is_busy()
        with first.exclusive():
            assert second.is_busy()
            with pytest.raises(BrowserInUseError, match="Já tem um comando rodando"), second.exclusive():
                pytest.fail("não podia começar")

        assert not second.is_busy()
        with second.exclusive():
            pass

    def test_different_folders_run_at_the_same_time(self, tmp_path):
        with BrowserUse(tmp_path / "lucas", "computador").exclusive():
            with BrowserUse(tmp_path / "jhenyfer", "computador").exclusive():
                pass

    def test_a_command_killed_by_force_does_not_block_the_next_one(self, tmp_path):
        browser = BrowserUse(tmp_path, "computador")
        process = subprocess.Popen(
            [sys.executable, "-c", HOLD_BROWSER, str(tmp_path)], stdout=subprocess.PIPE, text=True
        )
        try:
            assert process.stdout.readline().strip() == "rodando"
            assert browser.is_busy()
        finally:
            process.kill()
            process.wait()
            process.stdout.close()

        with browser.exclusive():
            pass

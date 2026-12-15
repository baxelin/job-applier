import threading
import time

import pytest

from job_applier.stop_request import StopRequestWatcher


class TestStopRequestWatcher:
    def test_interrupts_the_program_when_the_request_appears(self, tmp_path):
        flag = tmp_path / "parar.pedido"
        threading.Timer(0.2, flag.touch).start()

        with pytest.raises(KeyboardInterrupt), StopRequestWatcher(flag, poll_seconds=0.05):
            time.sleep(5)

        assert not flag.exists()

    def test_ignores_an_old_request_left_behind(self, tmp_path):
        flag = tmp_path / "parar.pedido"
        flag.touch()

        with StopRequestWatcher(flag, poll_seconds=0.05):
            time.sleep(0.2)

        assert not flag.exists()

    def test_keeps_a_request_made_before_it_started_when_asked(self, tmp_path):
        flag = tmp_path / "parar.pedido"
        flag.touch()

        with pytest.raises(KeyboardInterrupt), StopRequestWatcher(flag, poll_seconds=0.05, discard_stale=False):
            time.sleep(5)

    def test_does_nothing_without_a_request(self, tmp_path):
        with StopRequestWatcher(tmp_path / "parar.pedido", poll_seconds=0.05):
            time.sleep(0.2)

import subprocess
import sys

import pytest

from job_applier.web.open_panel import OpenPanel

URL = "http://127.0.0.1:8765/"
HOLD = """
import sys, time
from pathlib import Path
from job_applier.web.open_panel import OpenPanel
panel = OpenPanel(Path(sys.argv[1]), "computador")
assert panel.claim()
panel.publish(sys.argv[2])
print("aberto", flush=True)
time.sleep(60)
"""


@pytest.fixture
def make_panel(tmp_path):
    panels = []

    def make(folder: str = "pessoa") -> OpenPanel:
        panels.append(OpenPanel(tmp_path / folder, "computador"))
        return panels[-1]

    yield make
    for panel in panels:
        panel.release()


class TestOpenPanel:
    def test_only_one_panel_per_folder_and_the_other_learns_its_address(self, make_panel):
        first, second = make_panel(), make_panel()

        assert first.claim() and second.address() is None
        first.publish(URL)

        assert not second.claim() and second.address() == URL

    def test_panels_of_different_folders_do_not_see_each_other(self, make_panel):
        first, other = make_panel("lucas"), make_panel("jhenyfer")
        first.claim()
        first.publish(URL)

        assert other.claim() and other.address() is None

    def test_a_closed_panel_frees_the_folder(self, make_panel):
        first, second = make_panel(), make_panel()
        first.claim()
        first.publish(URL)

        first.release()

        assert second.address() is None and second.claim()

    def test_a_panel_killed_by_force_neither_blocks_nor_leaves_its_old_address(self, make_panel, tmp_path):
        panel = make_panel()
        process = subprocess.Popen(
            [sys.executable, "-c", HOLD, str(tmp_path / "pessoa"), URL], stdout=subprocess.PIPE, text=True
        )
        try:
            assert process.stdout.readline().strip() == "aberto"
            assert not panel.claim() and panel.address() == URL
        finally:
            process.kill()
            process.wait()
            process.stdout.close()

        assert panel.claim() and panel.address() is None

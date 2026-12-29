import pytest

from job_applier.commands.web_command import WebCommand
from job_applier.run_activity import ProcessLock
from job_applier.web.open_panel import OpenPanel

URL = "http://127.0.0.1:8765/"


class FakeServer:
    url = URL

    def __init__(self) -> None:
        self.shut_down = False

    def serve_forever(self) -> None:
        raise KeyboardInterrupt

    def shutdown(self) -> None:
        self.shut_down = True


def no_server():
    raise AssertionError("não pode subir outro servidor")


class TestWebCommand:
    @pytest.fixture(autouse=True)
    def impatient_lock(self, monkeypatch):
        monkeypatch.setattr(ProcessLock, "_PATIENCE_SECONDS", 0)

    @pytest.fixture
    def folder(self, tmp_path):
        return tmp_path / "execucoes"

    @pytest.fixture
    def already_open(self, folder):
        panel = OpenPanel(folder, "computador")
        assert panel.claim()
        yield panel
        panel.release()

    def test_opens_the_browser_and_stops_the_running_command_on_close(self, folder, capsys):
        server, opened, closed = FakeServer(), [], []
        panel = OpenPanel(folder, "computador")

        exit_code = WebCommand(
            lambda: server, panel, open_browser=opened.append, on_close=lambda: closed.append(True)
        ).run()

        assert exit_code == 0 and opened == [server.url]
        assert server.shut_down and closed == [True]
        assert "Interface encerrada." in capsys.readouterr().out
        assert OpenPanel(folder, "computador").claim()

    def test_opening_again_only_shows_the_panel_already_open(self, folder, already_open, capsys):
        already_open.publish(URL)
        opened, closed = [], []

        exit_code = WebCommand(
            no_server, OpenPanel(folder, "computador"), opened.append, lambda: closed.append(True)
        ).run()

        assert exit_code == 0 and opened == [URL] and closed == []
        assert "já está aberto" in capsys.readouterr().out

    def test_waits_for_a_panel_that_is_closing(self, folder, already_open):
        """Quem fecha espera o comando em andamento parar: por alguns segundos há trava, mas não há página."""
        server, opened = FakeServer(), []

        exit_code = WebCommand(
            lambda: server, OpenPanel(folder, "computador"), opened.append, sleep=lambda _: already_open.release()
        ).run()

        assert exit_code == 0 and opened == [URL] and server.shut_down

    def test_gives_up_with_a_simple_message_when_the_other_panel_never_answers(self, folder, already_open, capsys):
        opened = []

        exit_code = WebCommand(
            no_server, OpenPanel(folder, "computador"), opened.append, sleep=lambda _: None
        ).run()

        assert exit_code == 1 and opened == []
        assert "Feche a outra janela" in capsys.readouterr().err

    def test_a_busy_port_chosen_by_the_user_is_explained(self, folder, capsys):
        def busy():
            raise OSError("porta ocupada")

        exit_code = WebCommand(busy, OpenPanel(folder, "computador"), open_browser=no_server).run()

        assert exit_code == 1 and "porta" in capsys.readouterr().err
        assert OpenPanel(folder, "computador").claim()

from job_applier.commands.web_command import WebCommand


class FakeServer:
    url = "http://127.0.0.1:8765/"

    def __init__(self) -> None:
        self.shut_down = False

    def serve_forever(self) -> None:
        raise KeyboardInterrupt

    def shutdown(self) -> None:
        self.shut_down = True


class TestWebCommand:
    def test_opens_the_browser_and_stops_the_running_command_on_close(self, capsys):
        server, opened, closed = FakeServer(), [], []

        exit_code = WebCommand(server, open_browser=opened.append, on_close=lambda: closed.append(True)).run()

        assert exit_code == 0 and opened == [server.url]
        assert server.shut_down and closed == [True]
        assert "Interface encerrada." in capsys.readouterr().out

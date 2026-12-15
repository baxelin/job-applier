import io

from job_applier.console import Console


class TestConsole:
    def test_writes_utf8_where_the_system_default_is_cp1252(self):
        buffer = io.BytesIO()
        stream = io.TextIOWrapper(buffer, encoding="cp1252")

        Console.use_utf8([stream])
        stream.write("⚠ Área recusada")
        stream.flush()

        assert buffer.getvalue().decode("utf-8") == "⚠ Área recusada"

    def test_ignores_streams_that_cannot_be_reconfigured(self):
        stream = io.StringIO()

        Console.use_utf8([stream])
        stream.write("⚠")

        assert stream.getvalue() == "⚠"

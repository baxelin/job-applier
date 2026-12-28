import io
from collections.abc import Iterable
from typing import TextIO


class Console:
    """Saída do programa em UTF-8 em qualquer sistema.

    No Windows, quando a saída vai para um arquivo ou outro programa, o Python escreve em cp1252: os
    acentos saem trocados e símbolos como "⚠" derrubam o programa com UnicodeEncodeError. Cada linha também
    sai na hora: o painel lê a saída por um pipe para mostrar o andamento ao vivo, e no .exe o pedido de
    saída sem buffer (PYTHONUNBUFFERED) não vale.
    """

    @staticmethod
    def use_utf8(streams: Iterable[TextIO]) -> None:
        for stream in streams:
            if isinstance(stream, io.TextIOWrapper):
                stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

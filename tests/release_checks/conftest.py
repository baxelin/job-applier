import io
from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

BROWSER_PRODUCER = "Skia/PDF m159"


class FakeProgram:
    """Faz o papel do .exe: no lugar de rodar o comando, executa a ação dada na pasta da pessoa."""

    def __init__(self, action: Callable[[Path], None]) -> None:
        self._action = action
        self.commands: list[tuple[str, ...]] = []

    def run(self, folder: Path, *arguments: str) -> str:
        self.commands.append(arguments)
        self._action(folder)
        return ""


def pdf_with(text: str, producer: str = BROWSER_PRODUCER) -> bytes:
    """PDF de uma página com o texto dado, uma linha por linha."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    lines = "".join(f"({line}) Tj 0 -14 Td " for line in text.splitlines())
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 10 Tf 40 800 Td {lines}ET".encode("cp1252"))
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.add_metadata({"/Producer": producer})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def workspace(tmp_path) -> Path:
    return tmp_path / "conferência"

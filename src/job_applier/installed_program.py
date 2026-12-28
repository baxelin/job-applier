import sys
from collections.abc import Sequence
from pathlib import Path


class DocumentsFolder:
    """Pasta Documentos da pessoa, onde o Windows diz que ela está (pode ter sido movida, por exemplo para o OneDrive)."""

    _FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"

    @classmethod
    def locate(cls) -> Path:
        return cls._from_windows() or Path.home() / "Documents"

    @classmethod
    def _from_windows(cls) -> Path | None:
        if sys.platform != "win32":
            return None
        import ctypes
        import uuid
        from ctypes import wintypes

        folder_id = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(cls._FOLDERID_DOCUMENTS).bytes_le)
        path_pointer = wintypes.LPWSTR()
        shell = ctypes.windll.shell32
        if shell.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_pointer)) != 0:
            return None
        try:
            return Path(path_pointer.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path_pointer)


class InstalledProgram:
    """Ajusta os argumentos quando o programa roda como .exe (instalado, sem Python nem terminal).

    Os dados ficam numa pasta fixa fora da pasta do programa (Documentos\\job-applier), para que trocar de versão
    não apague nada; aberto com dois cliques, sem argumentos, abre o painel no navegador. Rodando pelo Python,
    nada muda.
    """

    FOLDER_NAME = "job-applier"
    FOLDER_OPTION = "--pasta"
    DEFAULT_COMMAND = "painel"

    def __init__(self, frozen: bool, documents: Path) -> None:
        self._frozen = frozen
        self._data_folder = documents / self.FOLDER_NAME

    @classmethod
    def current(cls) -> "InstalledProgram":
        frozen = bool(getattr(sys, "frozen", False))
        return cls(frozen, DocumentsFolder.locate() if frozen else Path.cwd())

    @property
    def data_folder(self) -> Path:
        return self._data_folder

    def arguments(self, given: Sequence[str]) -> list[str]:
        if not self._frozen:
            return list(given)
        if self.FOLDER_OPTION in given:
            return list(given)
        self._data_folder.mkdir(parents=True, exist_ok=True)
        return [self.FOLDER_OPTION, str(self._data_folder), *(given or [self.DEFAULT_COMMAND])]

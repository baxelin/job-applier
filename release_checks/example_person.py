import shutil
from pathlib import Path


class ExamplePerson:
    """Pasta de uma pessoa fictícia: os *.example.json versionados e a configuração do repositório."""

    _FILES = {
        "personal/cv_base.example.json": "personal/cv_base.json",
        "personal/respostas.example.json": "personal/respostas.json",
        "config/termos.json": "config/termos.json",
        "config/config.json": "config/config.json",
    }

    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root

    def create(self, folder: Path) -> Path:
        for source, target in self._FILES.items():
            (folder / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self._project_root / source, folder / target)
        return folder

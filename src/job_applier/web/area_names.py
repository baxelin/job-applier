from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError


class AreaNames:
    """O nome de cada área de atuação: o começo da descrição do glossário ("Recrutamento e Seleção: ...") ou o id."""

    def __init__(self, base_data_loader: BaseDataLoader) -> None:
        self._base_data_loader = base_data_loader

    def load(self) -> dict[str, str]:
        """Vazio sem um perfil válido: a tela mostra os ids."""
        try:
            areas = self._base_data_loader.load().glossary.areas
        except DataFileError:
            return {}
        return {area.id: area.description.partition(":")[0].strip() for area in areas if ":" in (area.description or "")}

    @staticmethod
    def describe(focus: str, names: dict[str, str]) -> str:
        return " + ".join(names.get(area, area) for area in focus.split(" + "))

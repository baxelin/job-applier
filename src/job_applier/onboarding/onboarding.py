from pathlib import Path

from job_applier.config.json_model_loader import JsonModelLoader
from job_applier.models.base_data import BaseData
from job_applier.models.glossary import Glossary
from job_applier.onboarding.interview_prompt import InterviewPrompt
from job_applier.onboarding.profile_importer import ProfileImporter


class Onboarding:
    """Os dois passos do onboarding: o texto da entrevista para a IA de chat e a importação do perfil que ela entrega."""

    def __init__(self, glossary_path: Path, importer: ProfileImporter, json_loader: JsonModelLoader | None = None) -> None:
        self._glossary_path = glossary_path
        self._importer = importer
        self._json_loader = json_loader or JsonModelLoader()

    def interview_text(self) -> str:
        return InterviewPrompt(self._json_loader.load(self._glossary_path, Glossary)).render()

    def import_profile(self, content: str) -> BaseData:
        return self._importer.import_text(content)

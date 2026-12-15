import sys
from pathlib import Path

from job_applier.config.json_model_loader import DataFileError, JsonModelLoader
from job_applier.models.glossary import Glossary
from job_applier.onboarding.interview_prompt import InterviewPrompt


class InterviewCommand:
    """Grava o texto da entrevista do onboarding (entrevista.txt), para a pessoa colar numa IA de chat."""

    def __init__(self, glossary_path: Path, output_path: Path, json_loader: JsonModelLoader | None = None) -> None:
        self._glossary_path = glossary_path
        self._output_path = output_path
        self._json_loader = json_loader or JsonModelLoader()

    def run(self) -> int:
        try:
            glossary = self._json_loader.load(self._glossary_path, Glossary)
        except DataFileError as error:
            print(error, file=sys.stderr)
            return 1
        self._output_path.write_text(InterviewPrompt(glossary).render() + "\n", encoding="utf-8")
        print(
            f"Entrevista gravada em {self._output_path}\n"
            "1. Abra o arquivo, copie todo o texto e cole numa conversa nova do ChatGPT, Claude ou Gemini.\n"
            "2. Responda as perguntas. No fim, a IA entrega um bloco de código: salve como perfil.json.\n"
            "3. Rode o comando importar com o caminho do perfil.json."
        )
        return 0

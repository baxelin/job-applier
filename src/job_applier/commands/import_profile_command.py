import sys
from pathlib import Path

from job_applier.config.json_model_loader import DataFileError
from job_applier.onboarding.profile_importer import ProfileImporter
from job_applier.onboarding.resume_builder import ProfileError


class ImportProfileCommand:
    """Importa o perfil.json da entrevista: grava o cv_base.json e o respostas.json ou lista o que corrigir."""

    def __init__(self, importer: ProfileImporter) -> None:
        self._importer = importer

    def run(self, profile_path: Path) -> int:
        try:
            base_data = self._importer.import_file(profile_path)
        except ProfileError as error:
            print("O perfil não foi importado. Corrija estes pontos (ou peça para a IA corrigir) e importe de novo:",
                  file=sys.stderr)
            for problem in error.problems:
                print(f"  - {problem}", file=sys.stderr)
            return 1
        except DataFileError as error:
            print(error, file=sys.stderr)
            return 1
        print(f"Perfil importado. {base_data.describe()}")
        return 0

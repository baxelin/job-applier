import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from job_applier.config.base_data_loader import BaseDataPaths
from job_applier.config.json_model_loader import DataFileError, JsonModelLoader
from job_applier.models.answer_book import AnswerBook
from job_applier.models.automation_settings import AutomationSettings
from job_applier.models.base_data import BaseData
from job_applier.models.glossary import Glossary
from job_applier.models.resume import Resume
from job_applier.onboarding.answer_book_builder import AnswerBookBuilder
from job_applier.onboarding.candidate_profile import CandidateProfile
from job_applier.onboarding.panel_answers import PanelAnswerKeeper
from job_applier.onboarding.profile_error_translator import ProfileErrorTranslator
from job_applier.onboarding.resume_builder import ProfileError, ResumeBuilder


class ProfileImporter:
    """Lê o perfil.json da entrevista, confere tudo e grava o cv_base.json e o respostas.json da pessoa.

    Nada é gravado se houver qualquer problema. Arquivos que já existem são copiados antes
    (cv_base.antes-de-importar-AAAA-MM-DD_HH-MM-SS.json), para nada se perder. As respostas dadas no painel
    continuam valendo junto com as da entrevista nova (PanelAnswerKeeper).
    """

    def __init__(
        self,
        paths: BaseDataPaths,
        json_loader: JsonModelLoader | None = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._paths = paths
        self._json_loader = json_loader or JsonModelLoader()
        self._translator = ProfileErrorTranslator()
        self._now = now

    def import_file(self, profile_path: Path) -> BaseData:
        try:
            content = profile_path.read_text(encoding="utf-8-sig")
        except FileNotFoundError as error:
            raise ProfileError([f"Arquivo não encontrado: {profile_path}"]) from error
        return self.import_text(content)

    def import_text(self, content: str) -> BaseData:
        """Importa o perfil colado como texto (o bloco que a IA entregou, com ou sem a cerca ```json)."""
        data = self._parse(content)
        try:
            profile = CandidateProfile.model_validate(data)
        except ValidationError as error:
            raise ProfileError(self._translator.translate(error, data)) from error

        glossary = self._json_loader.load(self._paths.glossary, Glossary)
        settings = self._json_loader.load(self._paths.settings, AutomationSettings)
        resume = ResumeBuilder(glossary).build(profile)
        answer_book = self._with_panel_answers(AnswerBookBuilder(settings.filters).build(profile), resume, glossary)
        try:
            base_data = BaseData(resume=resume, glossary=glossary, answer_book=answer_book, settings=settings)
        except ValidationError as error:
            raise ProfileError([details["msg"].removeprefix("Value error, ") for details in error.errors()]) from error

        moment = self._now()
        self._write(self._paths.resume, resume, moment)
        self._write(self._paths.answer_book, answer_book, moment)
        return base_data

    def _with_panel_answers(self, answer_book: AnswerBook, resume: Resume, glossary: Glossary) -> AnswerBook:
        if not self._paths.answer_book.exists():
            return answer_book
        try:
            previous = self._json_loader.load(self._paths.answer_book, AnswerBook)
        except DataFileError as error:
            raise ProfileError(
                [
                    f"O arquivo de respostas atual não pôde ser lido ({self._paths.answer_book}), e as respostas dadas "
                    "no painel se perderiam. Corrija o arquivo, ou mude o nome dele para começar sem elas."
                ]
            ) from error
        return PanelAnswerKeeper(glossary).merge(previous, self._previous_resume() or resume, answer_book, resume)

    def _previous_resume(self) -> Resume | None:
        try:
            return self._json_loader.load(self._paths.resume, Resume)
        except DataFileError:
            return None

    @staticmethod
    def _parse(content: str) -> object:
        start, end = content.find("{"), content.rfind("}")
        if start == -1:
            raise ProfileError(
                ["Não encontrei o perfil no texto. Copie o bloco inteiro que a IA entregou, do { inicial ao } final."]
            )
        try:
            return json.loads(content[start : end + 1] if end > start else content[start:])
        except json.JSONDecodeError as error:
            raise ProfileError(
                [
                    f"O perfil não está no formato JSON (linha {error.lineno}, coluna {error.colno}). "
                    "Copie de novo o bloco inteiro que a IA entregou, do { inicial ao } final."
                ]
            ) from error

    @staticmethod
    def _backup_name(path: Path, moment: datetime) -> Path:
        return path.with_name(f"{path.stem}.antes-de-importar-{moment:%Y-%m-%d_%H-%M-%S}{path.suffix}")

    def _write(self, path: Path, model: BaseModel, moment: datetime) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, self._backup_name(path, moment))
        content = json.dumps(model.model_dump(mode="json", exclude_none=True), ensure_ascii=False, indent=2)
        path.write_text(content + "\n", encoding="utf-8")

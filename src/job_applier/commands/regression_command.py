import sys
from collections.abc import Callable
from pathlib import Path

from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.base_data import BaseData
from job_applier.regression.job_corpus import JobCorpus
from job_applier.regression.question_corpus import QuestionCorpus
from job_applier.regression.regression_snapshot import AnswerContexts, RegressionSnapshot
from job_applier.regression.snapshot_comparison import SnapshotComparison, SnapshotFile
from job_applier.resume.resume_generator import ResumeGenerator
from job_applier.storage.database_backups import DatabaseBackups


class RegressionCommand:
    """Grava ou compara a foto de regressão (CVs e respostas) gerada com as vagas e telas salvas em data/.

    Uso: gravar antes de uma refatoração e comparar depois; a comparação falha (código 1) se algo mudou.
    """

    RECORD = "gravar"
    COMPARE = "comparar"
    _MAX_SHOWN = 40

    def __init__(
        self,
        base_data_loader: BaseDataLoader,
        generator_factory: Callable[[BaseData], ResumeGenerator],
        data_dir: Path,
    ) -> None:
        self._base_data_loader = base_data_loader
        self._generator_factory = generator_factory
        self._data_dir = data_dir

    def run(self, action: str, name: str) -> int:
        snapshot_file = SnapshotFile(self._data_dir / "regressao" / f"{name}.json")
        if action == self.COMPARE and not snapshot_file.exists():
            print(f"Foto {snapshot_file.path} não existe. Grave antes com: regressao gravar {name}", file=sys.stderr)
            return 1
        try:
            snapshot = self._snapshot()
        except DataFileError as error:
            print(f"Erro nos dados base. {error}", file=sys.stderr)
            return 1
        if action == self.RECORD:
            snapshot_file.save(snapshot)
            print(f"Foto gravada em {snapshot_file.path}: {self._describe(snapshot)}.")
            return 0
        return self._compare(snapshot_file.load(), snapshot)

    def _snapshot(self) -> dict:
        base_data = self._base_data_loader.load()
        databases = self._databases()
        modal_pages = [page for page in self._data_dir.rglob("*.html") if page.parent.name == "modal"]
        jobs = JobCorpus(databases).jobs()
        questions = QuestionCorpus(modal_pages, databases, base_data.glossary).cases()
        return RegressionSnapshot(base_data, self._generator_factory(base_data)).build(jobs, questions)

    def _databases(self) -> list[Path]:
        """O banco atual e os backups guardados à mão. As cópias automáticas mudam a cada atualização e ficam de fora."""
        return [
            path
            for path in self._data_dir.rglob("*.db")
            if DatabaseBackups.FOLDER_NAME not in path.relative_to(self._data_dir).parts
        ]

    def _compare(self, before: dict, after: dict) -> int:
        differences = SnapshotComparison(before, after).differences()
        if not differences:
            print(f"Nada mudou: {self._describe(after)}.")
            return 0
        for difference in differences[: self._MAX_SHOWN]:
            print(difference)
        if len(differences) > self._MAX_SHOWN:
            print(f"... e mais {len(differences) - self._MAX_SHOWN} diferenças")
        print(f"\n{len(differences)} diferenças em relação à foto gravada.")
        return 1

    @staticmethod
    def _describe(snapshot: dict) -> str:
        return (
            f"{len(snapshot['vagas'])} vagas, {len(snapshot['respostas'])} perguntas "
            f"em {len(AnswerContexts.all())} contextos"
        )


from job_applier.commands.import_profile_command import ImportProfileCommand
from job_applier.commands.interview_command import InterviewCommand
from job_applier.onboarding.resume_builder import ProfileError


class FakeImporter:
    def __init__(self, error: ProfileError | None = None) -> None:
        self._error = error

    def import_file(self, path):
        if self._error:
            raise self._error
        return FakeBaseData()


class FakeBaseData:
    def describe(self) -> str:
        return "Dados base válidos."


class TestImportProfileCommand:
    def test_confirms_the_import(self, tmp_path, capsys):
        assert ImportProfileCommand(FakeImporter()).run(tmp_path / "perfil.json") == 0
        assert "Perfil importado. Dados base válidos." in capsys.readouterr().out

    def test_lists_what_to_fix(self, tmp_path, capsys):
        error = ProfileError(["Contato, telefone: falta preencher.", "Resumo: precisa de pelo menos 2 item(ns)."])

        assert ImportProfileCommand(FakeImporter(error)).run(tmp_path / "perfil.json") == 1
        output = capsys.readouterr().err
        assert "  - Contato, telefone: falta preencher." in output
        assert "  - Resumo: precisa de pelo menos 2 item(ns)." in output


class TestInterviewCommand:
    def test_writes_the_interview_for_the_glossary(self, tmp_path, hr_glossary, capsys):
        glossary_path = tmp_path / "termos.json"
        glossary_path.write_text(hr_glossary.model_dump_json(), encoding="utf-8")
        output = tmp_path / "entrevista.txt"

        assert InterviewCommand(glossary_path, output).run() == 0
        assert "recrutamento-e-selecao" in output.read_text(encoding="utf-8")
        assert "perfil.json" in capsys.readouterr().out

    def test_reports_missing_glossary(self, tmp_path, capsys):
        assert InterviewCommand(tmp_path / "termos.json", tmp_path / "entrevista.txt").run() == 1
        assert "Arquivo não encontrado" in capsys.readouterr().err

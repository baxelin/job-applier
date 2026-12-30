import pytest

from job_applier.models.job_application import ApplicationStatus, MarkingAction
from job_applier.models.skip_reason import SkipReason
from tests.storage.conftest import application


def skipped(notes: str | None, **changes):
    return application(status=ApplicationStatus.SKIPPED, notes=notes, **changes)


class TestSkipReason:
    @pytest.mark.parametrize(
        ("notes", "reason"),
        [
            ("Empresa bloqueada (BairesDev)", SkipReason.BLOCKED_COMPANY),
            ("empresa bloqueada: Jobbol", SkipReason.BLOCKED_COMPANY),
            ("Título contém 'pleno'", SkipReason.TITLE),
            ("título contém 'sap'", SkipReason.TITLE),
            ("Vaga repetida: mesma empresa e título de outra já registrada", SkipReason.REPEATED),
            ("republicação: X já tem vaga registrada com este título", SkipReason.REPEATED),
            ("Presencial fora de São Paulo (Recife, Pernambuco, Brasil)", SkipReason.LOCATION),
            ("Híbrida fora de São Paulo (Brasil)", SkipReason.LOCATION),
            ("Sem modalidade remota fora de São Paulo, Santos (local não informado)", SkipReason.LOCATION),
            ("Aderência de 12% abaixo do mínimo de 30%", SkipReason.LOW_FIT),
            ("Vaga em alemão, idioma não aceito", SkipReason.LANGUAGE),
            ("Vaga de suporte", SkipReason.UNWANTED_AREA),
            ("Vaga não aceita mais candidaturas", SkipReason.CLOSED),
            ("Vaga encerrada: não aceita mais candidaturas.", SkipReason.CLOSED),
            ("A vaga não mostra o botão de Candidatura Simplificada.", SkipReason.NO_FORM),
            ("O botão de Candidatura Simplificada não abriu o formulário.", SkipReason.NO_FORM),
            ("Sem resposta para: Tem CNH?", SkipReason.UNKNOWN),
            (None, SkipReason.UNKNOWN),
        ],
    )
    def test_groups_the_texts_the_program_writes(self, notes, reason):
        assert SkipReason.of(skipped(notes)) is reason

    def test_an_old_job_without_text_of_an_unwanted_area(self):
        assert SkipReason.of(skipped(None, is_unwanted_role=True)) is SkipReason.UNWANTED_AREA

    def test_only_a_job_the_filters_skipped_has_a_reason(self):
        assert SkipReason.of(application(notes="Vaga de suporte")) is None
        assert SkipReason.of(skipped("Vaga de suporte", marking=MarkingAction.DISCARDED)) is None

    def test_every_group_has_a_name(self):
        assert all(reason.label for reason in SkipReason)

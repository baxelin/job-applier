from pathlib import Path

import pytest

from job_applier.config.json_model_loader import DataFileNotFoundError, InvalidDataFileError
from job_applier.cover_letter.cover_letters import (
    EditedLetterError,
    LetterAlreadyExistsError,
    LetterChangedError,
    LetterTextError,
)
from job_applier.cover_letter.letter_presentations import LetterPresentations
from job_applier.resume.pdf_exporter import PdfExportError
from tests.cover_letter.conftest import ENGLISH_JOB, letter_request


def folder(tmp_path) -> Path:
    return tmp_path / "data" / "cartas"


class TestCreate:
    def test_the_letter_is_kept_in_the_data_folder(self, letters, make_letters):
        created = letters.create(letter_request())

        assert make_letters().get(created.id) == created
        assert not created.is_edited and created.pdf is None

    def test_a_second_letter_for_the_same_job_asks_first(self, letters):
        created = letters.save(letters.create(letter_request()), "Minha versão.")

        with pytest.raises(LetterAlreadyExistsError) as error:
            letters.create(letter_request(company="  NUVEM ficticia "))

        assert error.value.letter.id == created.id
        assert letters.get(created.id).text == "Minha versão."

    def test_replacing_keeps_a_copy_of_the_edited_text(self, letters, tmp_path):
        letters.save(letters.create(letter_request()), "Minha versão.")

        replaced = letters.create(letter_request(reason="Motivo novo."), replace=True)

        assert "Motivo novo." in replaced.text
        [copy] = folder(tmp_path).glob("*_editada_*.txt")
        assert copy.read_text(encoding="utf-8") == "Minha versão."

    def test_long_names_that_start_alike_do_not_share_a_letter(self, letters):
        first = letters.create(letter_request(title="Analista " * 12 + "A"))
        second = letters.create(letter_request(title="Analista " * 12 + "B"))

        assert first.id != second.id and len(letters.all()) == 2


class TestSave:
    def test_saves_the_edited_text(self, letters):
        letter = letters.save(letters.create(letter_request()), "Linha 1\r\n\r\nLinha 2\r\n")

        assert letters.get(letter.id).text == "Linha 1\n\nLinha 2"
        assert letter.is_edited

    def test_refuses_an_empty_letter(self, letters):
        with pytest.raises(LetterTextError):
            letters.save(letters.create(letter_request()), "  \n ")

    def test_an_old_tab_does_not_overwrite_a_newer_version(self, letters):
        old = letters.create(letter_request())
        letters.save(old, "Versão nova.")

        with pytest.raises(LetterChangedError):
            letters.save(old, "Versão velha.")

        assert letters.get(old.id).text == "Versão nova."


class TestRegenerate:
    def test_an_untouched_letter_is_written_again(self, letters):
        letter = letters.create(letter_request())
        letters.save_presentations(LetterPresentations(presentations={"dev": {"pt": "Texto novo."}}))

        assert "Texto novo." in letters.regenerate(letter).text

    def test_an_edited_letter_asks_first(self, letters):
        letter = letters.save(letters.create(letter_request()), "Minha versão.")

        with pytest.raises(EditedLetterError):
            letters.regenerate(letter)

        assert letters.get(letter.id).text == "Minha versão."

    def test_after_confirming_the_edited_text_stays_in_a_copy(self, letters, tmp_path):
        letter = letters.save(letters.create(letter_request()), "Minha versão.")

        assert "Escrevo para me candidatar" in letters.regenerate(letter, confirmed=True).text
        [copy] = folder(tmp_path).glob("*_editada_*.txt")
        assert copy.read_text(encoding="utf-8") == "Minha versão."

    def test_confirming_does_not_erase_an_edit_made_in_another_tab(self, letters):
        old = letters.save(letters.create(letter_request()), "Versão 1.")
        letters.save(old, "Versão 2.")

        with pytest.raises(LetterChangedError):
            letters.regenerate(old, confirmed=True)


class TestPdf:
    def test_has_the_saved_text_and_a_neutral_name(self, letters, tmp_path):
        letter = letters.export_pdf(letters.save(letters.create(letter_request()), "Texto <b>meu</b>."))

        download = letters.pdf(letter)
        assert download.name == "Carta_Apresentacao_Maria_Exemplo.pdf"
        assert b"Texto &lt;b&gt;meu&lt;/b&gt;." in download.content
        assert letter.has_current_pdf
        assert (folder(tmp_path) / "2026-12-30_Nuvem-Ficticia_Desenvolvedor-a-Python-Junior.pdf").exists()

    def test_the_english_name(self, letters):
        letter = letters.export_pdf(letters.create(letter_request(text=ENGLISH_JOB)))

        assert letters.pdf(letter).name == "Cover_Letter_Maria_Exemplo.pdf"

    def test_a_changed_text_gets_another_file(self, letters, tmp_path):
        letter = letters.export_pdf(letters.create(letter_request()))
        changed = letters.save(letter, "Outro texto.")
        assert not changed.has_current_pdf

        letters.export_pdf(letters.export_pdf(changed))

        assert len(list(folder(tmp_path).glob("*.pdf"))) == 2

    def test_a_failure_keeps_the_letter(self, letters, exporter):
        letter = letters.create(letter_request())
        exporter.error = PdfExportError("Nenhum navegador para gerar o PDF.")

        with pytest.raises(PdfExportError):
            letters.export_pdf(letter)

        assert letters.get(letter.id) == letter


class TestFiles:
    @pytest.mark.parametrize("letter_id", ["../../personal/cv_base", "..", "", "C:\\x", "nada"])
    def test_only_opens_letters_of_the_folder(self, letters, letter_id):
        with pytest.raises(DataFileNotFoundError):
            letters.get(letter_id)

    def test_a_damaged_file_is_reported_and_never_replaced(self, letters, tmp_path):
        letter = letters.create(letter_request())
        path = folder(tmp_path) / f"{letter.id}.json"
        path.write_text("{", encoding="utf-8")

        assert letters.all() == [] and letters.unreadable_files() == [path.name]
        with pytest.raises(InvalidDataFileError):
            letters.create(letter_request(), replace=True)
        assert path.read_text(encoding="utf-8") == "{"

    def test_presentations_of_unknown_areas_are_kept(self, letters):
        letters.save_presentations(LetterPresentations(presentations={"antiga": {"pt": "Texto."}}))

        letters.save_presentations(LetterPresentations(presentations={"dev": {"pt": "Novo."}}))

        assert set(letters.presentations().presentations) == {"antiga", "dev"}

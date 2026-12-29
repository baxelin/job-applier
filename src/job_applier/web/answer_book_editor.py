import json
import os
import re
from pathlib import Path

from pydantic import ValidationError

from job_applier.answering.question_key import QuestionKey
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.answer_book import AnswerBook
from job_applier.models.form_field import FieldKind


class AnswerBookEditError(Exception):
    """A resposta não pôde ser gravada; a mensagem é pensada para a pessoa."""


class AnswerBookEditor:
    """Acrescenta ao respostas.json a resposta a uma pergunta que travou vagas.

    O padrão é a própria pergunta inteira (QuestionKey): vira uma resposta direta, que vence as regras gerais, e a
    mesma pergunta passa a ser respondida nas próximas vagas. A resposta já está no idioma da pergunta, então o
    mesmo texto vale em português e em inglês. O conjunto dos dados base é validado antes de gravar, e o arquivo é
    trocado de uma vez, para nunca ficar pela metade.
    """

    _ID_LENGTH = 60

    def __init__(self, path: Path, base_data_loader: BaseDataLoader) -> None:
        self._path = path
        self._base_data_loader = base_data_loader

    def add(self, question: str, answer: str, kind: FieldKind | None = None) -> None:
        question, answer = " ".join(question.split()), answer.strip()
        if not answer:
            raise AnswerBookEditError("Escreva a resposta antes de salvar.")
        self._ensure_usable(answer, kind)
        data = json.loads(self._path.read_text(encoding="utf-8-sig"))
        answers = data["answers"]
        answers.append(
            {
                "id": self._unique_id(question, {item["id"] for item in answers}),
                "patterns": [QuestionKey.readable(question)],
                "answer": {"pt": answer, "en": answer},
            }
        )
        try:
            self._base_data_loader.load_with(AnswerBook.model_validate(data))
        except (ValidationError, DataFileError) as error:
            raise AnswerBookEditError(f"A resposta não foi salva, porque os dados base ficariam inválidos: {error}") from error
        self._replace(json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    @staticmethod
    def _ensure_usable(answer: str, kind: FieldKind | None) -> None:
        """Recusa a resposta que o robô descartaria ao preencher o formulário."""
        if kind is None:
            return
        if not kind.is_answerable:
            raise AnswerBookEditError("O robô não preenche este tipo de campo: responda a pergunta direto no LinkedIn.")
        if not kind.accepts_text(answer):
            raise AnswerBookEditError("Este campo só aceita número: escreva só o número, como 3 ou 2.5.")

    def _unique_id(self, question: str, taken: set[str]) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", TextNormalizer.normalize(question)).strip("-")[: self._ID_LENGTH].strip("-")
        base = slug or "pergunta"
        candidate, number = base, 2
        while candidate in taken:
            candidate, number = f"{base}-{number}", number + 1
        return candidate

    def _replace(self, content: str) -> None:
        temporary = self._path.with_suffix(".json.tmp")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, self._path)

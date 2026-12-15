import json
import os
import re
from pathlib import Path

from pydantic import ValidationError

from job_applier.answering.question_key import QuestionKey
from job_applier.matching.text_normalizer import TextNormalizer
from job_applier.models.answer_book import AnswerBook


class AnswerBookEditError(Exception):
    """A resposta não pôde ser gravada; a mensagem é pensada para a pessoa."""


class AnswerBookEditor:
    """Acrescenta ao respostas.json a resposta a uma pergunta que travou vagas.

    O padrão é a própria pergunta inteira (QuestionKey): vira uma resposta direta, que vence as regras gerais, e a
    mesma pergunta passa a ser respondida nas próximas vagas. O arquivo é validado antes de gravar e trocado de
    uma vez, para nunca ficar pela metade.
    """

    _ID_LENGTH = 60

    def __init__(self, path: Path) -> None:
        self._path = path

    def add(self, question: str, answer: str) -> None:
        question, answer = " ".join(question.split()), answer.strip()
        if not answer:
            raise AnswerBookEditError("Escreva a resposta antes de salvar.")
        data = json.loads(self._path.read_text(encoding="utf-8-sig"))
        answers = data["answers"]
        answers.append(
            {
                "id": self._unique_id(question, {item["id"] for item in answers}),
                "patterns": [QuestionKey.readable(question)],
                "answer": {"pt": answer},
            }
        )
        try:
            AnswerBook.model_validate(data)
        except ValidationError as error:
            raise AnswerBookEditError(f"A resposta deixaria o respostas.json inválido: {error}") from error
        self._replace(json.dumps(data, ensure_ascii=False, indent=2) + "\n")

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

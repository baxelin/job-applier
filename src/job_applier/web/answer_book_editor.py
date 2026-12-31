import json
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.config.base_data_loader import BaseDataLoader
from job_applier.config.json_model_loader import DataFileError
from job_applier.models.answer_book import Answer, AnswerBook
from job_applier.models.base import LocalizedText
from job_applier.models.form_field import FieldKind
from job_applier.storage.answer_book_backups import AnswerBookBackups
from job_applier.storage.text_file import TextFile


class AnswerBookEditError(Exception):
    """A resposta não pôde ser gravada; a mensagem é pensada para a pessoa."""


class AnswerChangedError(Exception):
    """A resposta mudou, ou sumiu, depois que a pessoa abriu a página; nada foi gravado."""


class AnswerBookEditor:
    """Lê e muda as respostas do respostas.json: acrescenta, edita e apaga.

    A resposta dada a uma pergunta que travou vagas tem como padrão a própria pergunta inteira: vira uma resposta
    direta (DirectAnswer), que vence as regras gerais. Só ela pode ser apagada; as outras atendem várias perguntas.

    O conjunto dos dados base é validado antes de gravar, o arquivo é trocado de uma vez, e o que já existia ganha
    uma cópia antes de mudar. version é a que a pessoa viu na página (Answer.version): diferente, nada é gravado.
    """

    _BACKUPS_FOLDER = "copias-das-respostas"

    def __init__(self, path: Path, base_data_loader: BaseDataLoader, backups: AnswerBookBackups | None = None) -> None:
        self._path = path
        self._base_data_loader = base_data_loader
        self._backups = backups or AnswerBookBackups(path.parent / self._BACKUPS_FOLDER)
        self._lock = threading.Lock()

    def read(self) -> AnswerBook:
        try:
            return AnswerBook.model_validate_json(self._content())
        except ValueError as error:
            raise AnswerBookEditError(f"O arquivo respostas.json está inválido: {error}") from error

    def add(
        self,
        question: str,
        answer: str,
        kind: FieldKind | None = None,
        max_length: int | None = None,
        version: str | None = None,
    ) -> None:
        """Responde uma pergunta, no lugar da resposta anterior do painel.

        version vazia = a pessoa viu a pergunta sem resposta; None = não confere.
        """
        question, answer = " ".join(question.split()), answer.strip()
        self._ensure_usable(answer, kind, max_length)

        def change(answers: Sequence[Answer]) -> list[Answer]:
            current = DirectAnswer.given_to(question, answers)
            if version is not None and version != (current.version if current else ""):
                raise AnswerChangedError
            others = DirectAnswer.without_question(question, answers)
            return [*others, DirectAnswer.create(question, answer, {item.id for item in others})]

        self._change(change)

    def edit(
        self,
        answer_id: str,
        version: str,
        text: str,
        english: str | None = None,
        kind: FieldKind | None = None,
        max_length: int | None = None,
    ) -> None:
        """Troca só o texto; o id e os padrões continuam. A resposta do painel tem um texto só para os dois idiomas."""
        text, english = text.strip(), (english or "").strip() or None
        self._ensure_usable(text, kind, max_length)

        def change(answers: Sequence[Answer]) -> list[Answer]:
            current = self._unchanged(answers, answer_id, version)
            if DirectAnswer.has_single_text(current) or (DirectAnswer.is_direct(current) and english is None):
                texts = LocalizedText(pt=text, en=text)
            else:
                texts = LocalizedText(pt=text, en=english)
            edited = current.model_copy(update={"answer": texts})
            kept = self._without_repeats(current, answers)
            return [edited if item.id == answer_id else item for item in kept]

        self._change(change)

    def delete(self, answer_id: str, version: str) -> None:
        self._change(lambda answers: self.without(self._unchanged(answers, answer_id, version), answers))

    @staticmethod
    def without(answer: Answer, answers: Sequence[Answer]) -> list[Answer]:
        if not DirectAnswer.is_direct(answer):
            raise AnswerBookEditError("Daqui só dá para apagar respostas dadas no painel.")
        return DirectAnswer.without_question(answer.patterns[0], answers)

    @staticmethod
    def _without_repeats(answer: Answer, answers: Sequence[Answer]) -> list[Answer]:
        """Sem as outras respostas do painel à mesma pergunta, que venceriam esta em perguntas maiores."""
        if not DirectAnswer.is_direct(answer):
            return list(answers)
        others = DirectAnswer.without_question(answer.patterns[0], answers)
        return [item for item in answers if item in others or item.id == answer.id]

    @staticmethod
    def _unchanged(answers: Sequence[Answer], answer_id: str, version: str) -> Answer:
        current = next((answer for answer in answers if answer.id == answer_id), None)
        if current is None or current.version != version:
            raise AnswerChangedError
        return current

    def _change(self, change: Callable[[Sequence[Answer]], list[Answer]]) -> None:
        with self._lock:
            content = self._content()
            try:
                data = json.loads(content)
                before = AnswerBook.model_validate(data).answers
                after = change(before)
                if after == before:
                    return
                data["answers"] = self._merged(data["answers"], before, after)
                self._base_data_loader.load_with(AnswerBook.model_validate(data))
            except (ValueError, DataFileError) as error:
                raise self._not_saved("os dados base ficariam inválidos", error) from error
            if self._content() != content:
                raise AnswerChangedError
            try:
                if any(answer not in after for answer in before):
                    self._backups.save(content)
                TextFile(self._path).replace(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            except OSError as error:
                raise self._not_saved("não consegui gravar o arquivo ou a cópia dele", error) from error

    @staticmethod
    def _merged(raw: list[dict], before: Sequence[Answer], after: Sequence[Answer]) -> list[dict]:
        """O que não mudou fica exatamente como estava escrito no arquivo."""
        written = {answer.id: (answer, item) for answer, item in zip(before, raw, strict=True)}
        return [
            written[answer.id][1]
            if answer.id in written and written[answer.id][0] == answer
            else answer.model_dump(mode="json", exclude_none=True)
            for answer in after
        ]

    def _content(self) -> str:
        try:
            return self._path.read_text(encoding="utf-8-sig")
        except FileNotFoundError as error:
            raise AnswerBookEditError(
                "Ainda não existe respostas.json: faça o onboarding (entrevista e importar) antes."
            ) from error

    @staticmethod
    def _not_saved(reason: str, error: Exception) -> AnswerBookEditError:
        return AnswerBookEditError(f"A resposta não foi salva, porque {reason}: {error}")

    @staticmethod
    def _ensure_usable(answer: str, kind: FieldKind | None, max_length: int | None) -> None:
        """Recusa a resposta que o robô descartaria ao preencher o formulário."""
        if not answer:
            raise AnswerBookEditError("Escreva a resposta antes de salvar.")
        if kind is None:
            return
        if not kind.is_answerable:
            raise AnswerBookEditError("O robô não preenche este tipo de campo: responda a pergunta direto no LinkedIn.")
        if not kind.accepts_text(answer):
            raise AnswerBookEditError("Este campo só aceita número: escreva só o número, como 3 ou 2.5.")
        if max_length is not None and kind not in FieldKind.choices() and len(answer) > max_length:
            raise AnswerBookEditError(
                f"Este campo aceita até {max_length} caracteres, e a sua resposta tem {len(answer)}: escreva uma menor."
            )

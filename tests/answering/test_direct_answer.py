import pytest

from job_applier.answering.direct_answer import DirectAnswer
from job_applier.models.answer_book import Answer


def answer(answer_id: str, *patterns: str, text: str | None = "Sim") -> Answer:
    return Answer.model_validate({"id": answer_id, "patterns": list(patterns), "answer": {"pt": text} if text else None})


class TestDirectAnswer:
    @pytest.mark.parametrize("question", ["  Possui   CNH? ", "你好?", "Descreva " + "muito " * 30 + "bem:", "Ação?"])
    @pytest.mark.parametrize("taken", [0, 2])
    def test_recognizes_what_it_creates(self, question, taken):
        ids: set[str] = set()
        for _ in range(taken):
            ids.add(DirectAnswer.create(question, "Sim", ids).id)

        assert DirectAnswer.is_direct(DirectAnswer.create(question, "Sim", ids))

    def test_recognizes_the_ones_saved_before_the_english_text(self):
        assert DirectAnswer.is_direct(answer("possui-cnh", "possui cnh"))

    @pytest.mark.parametrize(
        "other",
        [answer("curso", "qual seu curso", "curso"), answer("ingles", "nível de inglês"), answer("pcd", "pcd", text=None)],
        ids=["varios-padroes", "id-de-assunto", "sem-resposta"],
    )
    def test_does_not_confuse_other_answers(self, other):
        assert not DirectAnswer.is_direct(other)

    def test_changes_the_id_only_when_it_is_taken(self):
        saved = answer("possui-cnh", "possui cnh")

        assert DirectAnswer.with_free_id(saved, {"outra"}) == saved
        assert DirectAnswer.with_free_id(saved, {"possui-cnh"}).id == "possui-cnh-2"

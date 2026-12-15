import json
import re

from job_applier.onboarding.candidate_profile import CandidateProfile
from job_applier.onboarding.interview_prompt import InterviewPrompt
from job_applier.onboarding.resume_builder import ResumeBuilder


class TestInterviewPrompt:
    def test_lists_the_areas_and_marks_the_refused_one(self, hr_glossary):
        text = InterviewPrompt(hr_glossary).render()

        assert "- dho: vagas com títulos como treinamento, dho" in text
        assert "- dp: vagas com títulos como departamento pessoal (área que eu NÃO quero" in text

    def test_prefers_the_area_description(self, hr_glossary):
        areas = [area.model_copy(update={"description": "Treinamento, desempenho e cultura"}) for area in hr_glossary.areas]
        glossary = hr_glossary.model_copy(update={"areas": areas})

        assert "- dho: Treinamento, desempenho e cultura\n" in InterviewPrompt(glossary).render()

    def test_lists_the_terms_with_synonyms(self, hr_glossary):
        text = InterviewPrompt(hr_glossary).render()

        assert "- recrutamento-e-selecao: Recrutamento e Seleção (também: r&s)" in text
        assert "- excel: Excel" in text

    def test_never_asks_for_a_resume_file(self, hr_glossary):
        assert "Não peça o meu currículo nem um arquivo" in InterviewPrompt(hr_glossary).render()

    def test_example_is_a_valid_profile_with_real_ids(self, hr_glossary):
        text = InterviewPrompt(hr_glossary).render()
        example = json.loads(re.search(r"```json\n(.*)\n```", text, re.DOTALL).group(1))

        profile = CandidateProfile.model_validate(example)

        assert ResumeBuilder(hr_glossary).build(profile).summaries[1].tags == ["dho", "rs"]

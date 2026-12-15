import pytest

from job_applier.models.resume import CertificationStatus
from job_applier.onboarding.candidate_profile import CandidateProfile
from job_applier.onboarding.resume_builder import ProfileError, ResumeBuilder


def build(hr_glossary, profile_data):
    return ResumeBuilder(hr_glossary).build(CandidateProfile.model_validate(profile_data))


class TestResumeBuilder:
    def test_tags_bullets_with_their_areas_and_terms(self, hr_glossary, profile_data):
        bullets = build(hr_glossary, profile_data).experiences[0].bullets

        assert bullets[0].tags == ["rs", "recrutamento-e-selecao"]
        assert bullets[1].tags == ["dho", "treinamento"]

    def test_bullet_without_areas_counts_for_every_wanted_area(self, hr_glossary, profile_data):
        assert build(hr_glossary, profile_data).experiences[0].bullets[2].tags == ["dho", "rs"]

    def test_experience_gets_the_areas_of_its_bullets(self, hr_glossary, profile_data):
        assert build(hr_glossary, profile_data).experiences[0].tags == ["rs", "dho"]

    def test_skill_gets_the_areas_of_its_category_and_tools_get_every_wanted_area(self, hr_glossary, profile_data):
        skills = {skill.term: skill.tags for skill in build(hr_glossary, profile_data).skills}

        assert skills == {"recrutamento-e-selecao": ["rs"], "excel": ["dho", "rs"]}

    def test_converts_summaries_texts_and_certifications(self, hr_glossary, profile_data):
        resume = build(hr_glossary, profile_data)

        assert [(summary.id, summary.tags) for summary in resume.summaries] == [("resumo-1", ["dho"]), ("resumo-2", ["rs"])]
        assert resume.summaries[0].text.pt == "Profissional de DHO com {stack}."
        assert resume.summaries[0].text.en is None
        assert resume.experiences[0].period.end is None
        assert resume.certifications[0].status is CertificationStatus.IN_PROGRESS
        assert resume.contact.github_url is None

    def test_reports_unknown_areas_and_terms_with_a_suggestion(self, hr_glossary, profile_data):
        profile_data["experiences"][0]["bullets"][0]["terms"] = ["recrutamento-selecao"]
        profile_data["skills"][1]["term"] = "excell"
        profile_data["summaries"][0]["areas"] = ["marketing"]

        with pytest.raises(ProfileError) as error:
            build(hr_glossary, profile_data)

        assert error.value.problems == [
            'Resumo 1: a área "marketing" não existe no glossário.',
            'Experiência 1 (Empresa Fictícia), realização 1: o termo "recrutamento-selecao" não existe no glossário. '
            'Você quis dizer "recrutamento-e-selecao"?',
            'Habilidades: o termo "excell" não existe no glossário. Você quis dizer "excel"?',
        ]

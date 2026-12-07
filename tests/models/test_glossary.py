import pytest
from pydantic import ValidationError

from job_applier.models.base import Locale
from job_applier.models.glossary import Glossary


class TestGlossary:
    def test_accepts_valid_data(self, glossary_data):
        glossary = Glossary.model_validate(glossary_data)

        assert glossary.term_ids() == {"python", "docker"}

    def test_rejects_duplicated_ids(self, glossary_data):
        glossary_data["terms"].append({"id": "python", "name": "Outro", "category": "language"})

        with pytest.raises(ValidationError, match="Ids de termos repetidos: python"):
            Glossary.model_validate(glossary_data)

    def test_rejects_synonym_used_by_another_term_ignoring_case(self, glossary_data):
        glossary_data["terms"][1]["synonyms"] = ["PY"]

        with pytest.raises(ValidationError, match="Nomes/sinônimos de termos repetidos: py"):
            Glossary.model_validate(glossary_data)

    def test_display_name_uses_english_name_only_when_defined(self, glossary_data):
        glossary_data["terms"][0]["name_en"] = "Python (en)"

        names = Glossary.model_validate(glossary_data)

        assert names.display_names(Locale.EN) == {"python": "Python (en)", "docker": "Docker"}
        assert names.display_names(Locale.PT) == {"python": "Python", "docker": "Docker"}

    def test_english_name_counts_as_a_name_for_uniqueness(self, glossary_data):
        glossary_data["terms"][0]["name_en"] = "Docker"

        with pytest.raises(ValidationError, match="repetidos: docker"):
            Glossary.model_validate(glossary_data)

    def test_accepts_terms_related_to_existing_terms(self, glossary_data):
        glossary_data["terms"].append({"id": "django", "name": "Django", "category": "backend", "related_to": ["python"]})

        assert Glossary.model_validate(glossary_data).terms[-1].related_to == ["python"]

    def test_rejects_relation_to_an_unknown_term(self, glossary_data):
        glossary_data["terms"][1]["related_to"] = ["linux"]

        with pytest.raises(ValidationError, match="docker relacionado a termos inexistentes: linux"):
            Glossary.model_validate(glossary_data)

    def test_rejects_relation_to_itself(self, glossary_data):
        glossary_data["terms"][0]["related_to"] = ["python"]

        with pytest.raises(ValidationError, match="python relacionado a si mesmo"):
            Glossary.model_validate(glossary_data)

    def test_rejects_unknown_category(self, glossary_data):
        glossary_data["terms"][0]["category"] = "linguagem"

        with pytest.raises(ValidationError):
            Glossary.model_validate(glossary_data)

    def test_rejects_area_with_unknown_category(self, glossary_data):
        glossary_data["areas"][0]["categories"].append("recrutamento")

        with pytest.raises(ValidationError, match="Área dev com categorias inexistentes: recrutamento"):
            Glossary.model_validate(glossary_data)

    def test_rejects_duplicated_area_ids(self, glossary_data):
        glossary_data["areas"].append({"id": "dev", "categories": ["language"]})

        with pytest.raises(ValidationError, match="Ids de áreas"):
            Glossary.model_validate(glossary_data)

    def test_requires_at_least_one_wanted_area(self, glossary_data):
        glossary_data["areas"] = [{"id": "suporte", "categories": ["support"], "unwanted": True}]

        with pytest.raises(ValidationError, match="ao menos uma área desejada"):
            Glossary.model_validate(glossary_data)

    def test_splits_wanted_and_unwanted_areas_keeping_the_order(self, glossary_data):
        glossary = Glossary.model_validate(glossary_data)

        assert [area.id for area in glossary.wanted_areas()] == ["dev", "devops"]
        assert [area.id for area in glossary.unwanted_areas()] == ["suporte"]

    def test_summary_categories_leave_out_those_marked_off(self, glossary_data):
        summary_categories = Glossary.model_validate(glossary_data).summary_categories()

        assert "language" in summary_categories
        assert not {"tool", "practice", "support"} & summary_categories

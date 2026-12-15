from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError
from pydantic_core import ErrorDetails


class ProfileErrorTranslator:
    """Traduz os erros de validação do perfil.json para frases em português simples, com o lugar do erro
    escrito como uma pessoa diria ("Experiência 2 (Zangari), data de início: ...")."""

    _LABELS = {
        "contact": "Contato",
        "full_name": "nome completo",
        "email": "e-mail",
        "phone": "telefone",
        "location": "cidade",
        "linkedin_url": "link do LinkedIn",
        "website_url": "site",
        "summaries": "Resumo",
        "experiences": "Experiência",
        "bullets": "realização",
        "role": "cargo",
        "company": "empresa",
        "start": "data de início",
        "end": "data de fim",
        "education": "Formação",
        "degree": "curso",
        "institution": "instituição",
        "skills": "Habilidade",
        "term": "termo",
        "years": "anos",
        "languages": "Idioma",
        "name": "nome",
        "level": "nível",
        "certifications": "Certificação",
        "completed": "concluída",
        "preferences": "Preferências",
        "salary_minimum": "piso salarial",
        "salary_expected": "pretensão salarial",
        "accepts_contractor": "aceita PJ",
        "start_availability": "disponibilidade para início",
        "current_company": "empresa atual",
        "willing_to_relocate": "aceita mudar de cidade",
        "person_with_disability": "pessoa com deficiência",
        "works_nights_or_weekends": "trabalha à noite ou no fim de semana",
        "education_level": "escolaridade",
        "english_level": "nível de inglês",
        "career": "carreira",
        "names": "nomes da área",
        "text": "texto",
        "areas": "áreas",
        "terms": "termos",
    }
    _DATE_FIELDS = {"start", "end"}

    def translate(self, error: ValidationError, data: Any) -> list[str]:
        return [f"{self._where(details['loc'], data)}: {self._what(details)}" for details in error.errors()]

    def _where(self, location: Sequence[int | str], data: Any) -> str:
        parts: list[str] = []
        current = data
        for key in location:
            if isinstance(key, int):
                parts[-1] = f"{parts[-1]} {key + 1}{self._company_of(current, key)}"
            else:
                parts.append(self._LABELS.get(key, key))
            current = self._child(current, key)
        return ", ".join(parts) if parts else "Arquivo"

    @staticmethod
    def _child(current: Any, key: int | str) -> Any:
        if isinstance(current, Mapping):
            return current.get(key)
        if isinstance(current, list) and isinstance(key, int) and key < len(current):
            return current[key]
        return None

    @staticmethod
    def _company_of(items: Any, index: int) -> str:
        item = items[index] if isinstance(items, list) and index < len(items) else None
        company = item.get("company") if isinstance(item, Mapping) else None
        return f" ({company})" if isinstance(company, str) and company else ""

    def _what(self, details: ErrorDetails) -> str:
        kind = details["type"]
        context = details.get("ctx", {})
        field = next((key for key in reversed(details["loc"]) if isinstance(key, str)), "")
        messages = {
            "missing": "falta preencher.",
            "extra_forbidden": "campo desconhecido; confira o nome (o programa não usa este campo).",
            "too_short": f"precisa de pelo menos {context.get('min_length')} item(ns).",
            "too_long": f"aceita no máximo {context.get('max_length')} item(ns).",
            "string_too_short": "não pode ficar vazio.",
            "url_parsing": "link inválido; comece com https://",
            "url_type": "link inválido; comece com https://",
            "bool_type": "responda true (sim) ou false (não).",
            "bool_parsing": "responda true (sim) ou false (não).",
            "int_parsing": "use um número inteiro, sem pontos nem R$ (ex.: 6500).",
            "int_type": "use um número inteiro, sem pontos nem R$ (ex.: 6500).",
            "int_from_float": "use um número inteiro, sem centavos.",
            "float_parsing": "use um número (ex.: 2 ou 1.5).",
            "greater_than": f"precisa ser maior que {context.get('gt')}.",
            "greater_than_equal": f"não pode ser menor que {context.get('ge')}.",
            "list_type": "precisa ser uma lista, entre colchetes [ ].",
            "string_type": "precisa ser um texto, entre aspas.",
            "value_error": str(context.get("error", details["msg"])),
        }
        if kind == "string_pattern_mismatch":
            return self._pattern_message(field)
        return messages.get(kind, details["msg"])

    def _pattern_message(self, field: str) -> str:
        if field in self._DATE_FIELDS:
            return "use o formato AAAA-MM (ex.: 2023-08)."
        if field == "email":
            return "e-mail inválido."
        return "use só letras minúsculas, números e hífens (ex.: recrutamento-e-selecao)."

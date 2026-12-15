import json

from job_applier.models.glossary import Glossary


class InterviewPrompt:
    """Texto para colar numa IA de chat (ChatGPT, Claude, Gemini): a IA entrevista a pessoa, uma pergunta por
    vez, e no fim entrega o perfil.json que o comando importar lê.

    As áreas e os termos permitidos saem do glossário da pessoa, para a IA não inventar nomes. O currículo
    nunca é colado nem anexado: tudo vem das respostas da pessoa.
    """

    def __init__(self, glossary: Glossary) -> None:
        self._glossary = glossary

    def render(self) -> str:
        return "\n".join(
            [
                *self._instructions(),
                "",
                "## Áreas de atuação (use só estes ids em \"areas\")",
                *self._areas(),
                "",
                "## Termos (use só estes ids em \"terms\" e em \"skills\")",
                *self._terms(),
                "",
                "## Formato do perfil.json",
                "```json",
                json.dumps(self._example(), ensure_ascii=False, indent=2),
                "```",
            ]
        )

    @staticmethod
    def _instructions() -> list[str]:
        return [
            "Você vai me entrevistar para montar o meu perfil profissional, que um programa vai usar para gerar "
            "currículos e responder formulários de candidatura por mim.",
            "",
            "## Como conduzir",
            "- Fale em português, de forma simples e acolhedora. Faça uma ou duas perguntas por vez e espere a "
            "minha resposta.",
            "- Não peça o meu currículo nem um arquivo: as informações vêm das minhas respostas.",
            "- Nunca invente fatos, números, datas, empresas ou cursos. Se faltar algo, pergunte. Se eu não souber, "
            "deixe de fora.",
            "- Ajude a encontrar resultados concretos (quantas vagas, em quanto tempo, quantas pessoas, "
            "porcentagens), sem exagerar o que eu contar.",
            "",
            "## O que perguntar, nesta ordem",
            "1. Contato: nome completo, e-mail, telefone com DDD, cidade e estado, link do perfil do LinkedIn e, se "
            "houver, site ou portfólio.",
            "2. Experiências, da mais recente para a mais antiga: cargo, empresa, mês e ano de início e de fim (ou "
            "se é o emprego atual) e de 3 a 6 realizações. Escreva cada realização como frase curta que começa "
            "com a ação (\"Condução de...\", \"Implantação de...\"), com o resultado quando houver. Para cada "
            "realização, marque as áreas e os termos da lista abaixo que ela demonstra.",
            "3. Formação: curso, instituição, início e fim (ou previsão de fim).",
            "4. Habilidades: quais termos da lista abaixo eu domino e há quantos anos uso cada um. Só termos "
            "da lista; se eu citar algo que não está nela, me avise e deixe de fora.",
            "5. Idiomas (com o nível) e certificações (concluída ou em andamento).",
            "6. Resumos: escreva de 2 a 4 resumos profissionais curtos (3 a 4 frases), um para cada tipo de vaga "
            "que eu quero (áreas da lista) e um que misture as áreas. Cada resumo pode ter o marcador {stack} "
            "uma vez, que o programa troca pelas habilidades que a vaga pede. Mostre os resumos e ajuste até "
            "eu aprovar.",
            "7. Preferências para os formulários:",
            "   - salary_minimum: o menor salário mensal CLT que eu aceito (só o número, sem R$ e sem pontos).",
            "   - salary_expected: a pretensão salarial mensal CLT que eu informo quando a vaga não diz a faixa.",
            "   - accepts_contractor: se aceito vagas PJ (true ou false).",
            "   - start_availability: quando posso começar (ex.: \"Imediata\", \"30 dias\").",
            "   - current_company: onde trabalho hoje, ou null se não estou trabalhando.",
            "   - willing_to_relocate: se aceito mudar de cidade.",
            "   - person_with_disability: se sou pessoa com deficiência (PcD).",
            "   - works_nights_or_weekends: se aceito trabalhar à noite ou no fim de semana (null se depende).",
            "   - education_level: a minha escolaridade mais alta (ex.: \"Pós-graduação completa\").",
            "   - english_level: o meu nível de inglês (ex.: \"Não falo inglês\", \"Básico\", \"Intermediário\").",
            "   - career: como chamo a minha área (nomes e siglas, ex.: \"recursos humanos\", \"rh\") e há quantos "
            "anos trabalho nela.",
            "",
            "## No final",
            "- Mostre um resumo de tudo em texto corrido e pergunte se está certo. Corrija o que eu pedir.",
            "- Depois que eu aprovar, entregue um único bloco de código JSON no formato abaixo, sem comentários e "
            "sem texto dentro do bloco. Datas no formato AAAA-MM. Use null quando não houver valor.",
            "- Diga para eu copiar o bloco inteiro, salvar num arquivo chamado perfil.json e importar no programa.",
        ]

    def _example(self) -> dict:
        """Exemplo do formato com ids que existem no glossário, para a IA ver o formato exato."""
        wanted = [area.id for area in self._glossary.wanted_areas()]
        mixed = wanted[:2]
        term = self._glossary.terms[0].id
        return {
            "contact": {
                "full_name": "Nome Sobrenome",
                "email": "nome@exemplo.com",
                "phone": "+55 11 90000-0000",
                "location": "São Paulo, SP",
                "linkedin_url": "https://www.linkedin.com/in/nome-sobrenome",
                "website_url": None,
            },
            "summaries": [
                {"areas": wanted[:1], "text": "Resumo para vagas desta área, citando {stack} uma vez."},
                {"areas": mixed, "text": "Resumo para vagas que misturam as áreas."},
            ],
            "experiences": [
                {
                    "role": "Cargo",
                    "company": "Empresa",
                    "start": "2023-08",
                    "end": None,
                    "bullets": [
                        {
                            "text": "Realização com resultado concreto (número, prazo ou impacto).",
                            "areas": wanted[:1],
                            "terms": [term],
                        }
                    ],
                }
            ],
            "education": [{"degree": "Curso", "institution": "Instituição", "start": "2019-02", "end": "2021-12"}],
            "skills": [{"term": term, "years": 3}],
            "languages": [{"name": "Português", "level": "Nativo"}],
            "certifications": [{"name": "Certificação", "completed": True}],
            "preferences": {
                "salary_minimum": 6000,
                "salary_expected": 7000,
                "accepts_contractor": True,
                "start_availability": "Imediata",
                "current_company": None,
                "willing_to_relocate": False,
                "person_with_disability": False,
                "works_nights_or_weekends": None,
                "education_level": "Pós-graduação completa",
                "english_level": "Não falo inglês",
                "career": {"names": ["nome da área", "sigla"], "years": 6},
            },
        }

    def _areas(self) -> list[str]:
        lines = []
        for area in self._glossary.areas:
            explanation = area.description or f"vagas com títulos como {', '.join(area.title_words[:6])}"
            refused = " (área que eu NÃO quero: não use em resumos)" if area.unwanted else ""
            lines.append(f"- {area.id}: {explanation}{refused}")
        return lines

    def _terms(self) -> list[str]:
        lines = []
        for term in sorted(self._glossary.terms, key=lambda term: (term.category, term.name)):
            synonyms = f" (também: {', '.join(term.synonyms[:3])})" if term.synonyms else ""
            lines.append(f"- {term.id}: {term.name}{synonyms}")
        return lines

"""Página fictícia de vaga da InHire: mesma estrutura do site em dez/2026, sem dados de ninguém.

O script imita o que importa do site: o salário é digitado em centavos ("240000" vira "2.400,00") e enviar mostra
a mensagem de sucesso (ou a de inscrição repetida, com after_submit).
"""

SENT = "Inscrição feita com sucesso!"
ALREADY_APPLIED = "Você já se inscreveu nesta vaga"

NAME = (
    '<div><label for="name">Nome completo<span>*</span></label><div><input id="name" name="name" type="text"></div></div>'
)
EMAIL = (
    '<div><label for="email">Seu melhor email<span>*</span></label>'
    '<div><input id="email" name="email" type="email"></div></div>'
)
PHONE = """
<div><label>Celular com DDD<span>*</span></label><div>
  <div name="phoneCountry"><div aria-label="Dropdown select"><input name="phoneCountry" tabindex="-1" value="Brasil +55"></div></div>
  <input id="phone" name="phone" type="tel" value="+55"></div></div>
"""
LINKEDIN = (
    '<div><label for="linkedinUsername">Linkedin<span>*</span></label>'
    '<div><input id="linkedinUsername" name="linkedinUsername" type="text"></div></div>'
)
CPF = """
<div><div><label>CPF <span>*</span></label><div><span></span></div></div>
  <div name="document.value"><input name="document.value" inputmode="numeric" type="text"></div></div>
<div><label for="isNotBrazilian"><input id="isNotBrazilian" name="isNotBrazilian" type="checkbox"><span>Não sou brasileiro</span></label></div>
"""
COUNTRY_AND_CITY = """
<div><label for="country">País de origem<span>*</span></label><div><div data-component-name="Dropdown" id="country" name="country">
  <div aria-label="Dropdown select" tabindex="0"><div>Selecione o país</div><input name="country" tabindex="-1" value=""></div></div></div></div>
<div><label for="district">Cidade<span>*</span></label><div><input disabled id="district" name="district" type="text"></div></div>
"""
RESUME = """
<div><label>Currículo<span>*</span></label></div>
<button type="button">Anexar currículo</button><input accept=".pdf,.docx" name="resume" required type="file" style="display:none">
"""
REFERRAL = """
<div><div><span>Você foi indicado por alguém da empresa?</span><div role="radiogroup">
  <label><input checked name="isIndication" type="radio" value="false"><span>Não</span></label>
  <label><input name="isIndication" type="radio" value="true"><span>Sim</span></label></div></div></div>
"""
CONTRACT_TYPE = """
<div><div><label id="contractType">Tipo de contrato<span>*</span></label><div><div role="radiogroup">
  <label><input name="contractType" type="radio" value="CLT"><span>CLT</span></label>
  <label><input name="contractType" type="radio" value="PJ"><span>PJ</span></label></div></div></div></div>
"""
DIVERSITY_TAB = """
<div style="display:none"><label for="questionsDiversity.genderIdentity">Qual é a sua identidade de gênero?<span>*</span></label>
  <input id="questionsDiversity.genderIdentity" name="questionsDiversity.genderIdentity"></div>
"""
BASIC = NAME + EMAIL + PHONE + LINKEDIN


def work_model(question: str) -> str:
    return f"""
<div><label>{question}<span>*</span></label><div role="radiogroup">
  <label><input name="workModel" type="radio" value="true"><span>Sim</span></label>
  <label><input name="workModel" type="radio" value="false"><span>Não</span></label></div></div>
"""


def salary(question: str = "Pretensão salarial") -> str:
    return (
        f'<div><label for="salaryExpectation">{question}<span>*</span></label>'
        '<div><input id="salaryExpectation" name="salaryExpectation" type="text"></div></div>'
    )


def job_page(*parts: str, after_submit: str = SENT) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>
<h1>Desenvolvedor Júnior</h1><p>Descrição da vaga fictícia.</p>
<form method="POST">{''.join(parts)}<div role="button"><button type="submit">Candidatar-se para a vaga</button></div>
<span>Ao fornecer seus dados pessoais, você concorda com esta Política de Privacidade.</span></form>
<script>
  const money = document.getElementById("salaryExpectation");
  if (money) money.addEventListener("input", () => {{
    const cents = parseInt(money.value.replace(/\\D/g, "") || "0", 10);
    money.value = "R$ " + (cents / 100).toLocaleString("pt-BR", {{minimumFractionDigits: 2}});
  }});
  document.querySelector("form").addEventListener("submit", event => {{
    event.preventDefault();
    document.body.innerHTML = "<h2>{after_submit}</h2>";
  }});
</script></body></html>"""


CLOSED_PAGE = "<!DOCTYPE html><html><body><h1>Vagas</h1><p>Outras oportunidades da empresa.</p></body></html>"
CAPTCHA_PAGE = "<!DOCTYPE html><html><body><p>Confirme que você é humano</p></body></html>"

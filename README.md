# job-applier

[![CI](https://github.com/baxelin/job-applier/actions/workflows/ci.yml/badge.svg)](https://github.com/baxelin/job-applier/actions/workflows/ci.yml)
[![Versão](https://img.shields.io/github/v/release/baxelin/job-applier?label=vers%C3%A3o)](https://github.com/baxelin/job-applier/releases/latest)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)

Programa que procura vagas no LinkedIn, monta um currículo em PDF para cada uma e envia a candidatura por você.

**[⬇ Baixar para Windows](https://github.com/baxelin/job-applier/releases/latest/download/job-applier-windows.zip)** (cerca de 210 MB) · [Primeiros passos](#primeiros-passos) · [Problemas comuns](#problemas-comuns) · [Para desenvolvedores](#para-desenvolvedores)

## O que ele faz

1. **Busca** vagas no LinkedIn com os cargos e as cidades que você escolher.
2. **Filtra** o que não interessa: cargos que você recusa, empresas bloqueadas, cidades fora do seu alcance, vagas repetidas.
3. **Monta um currículo** para cada vaga, destacando a parte da sua experiência que combina com ela. Ele só usa o que você informou e não inventa nada.
4. **Preenche e envia** a Candidatura Simplificada do LinkedIn. Se aparecer uma pergunta que ele não sabe responder, a vaga fica esperando você.
5. **Ajuda nas vagas da InHire:** preenche o formulário no site da empresa, e você anexa o currículo e envia.
6. **Anota tudo** numa planilha do Excel, inclusive as vagas em que a candidatura é feita no site da empresa, com o link e o currículo prontos.

> [!WARNING]
> O LinkedIn não permite automação nos termos de uso e pode restringir a sua conta. Use por sua conta e risco, com poucas vagas por vez. Se o LinkedIn pedir uma verificação de segurança, o programa para e não tenta contorná-la.

## Primeiros passos

Você não precisa saber programar nem instalar Python. É preciso ter:

- Windows, com o Microsoft Edge ou o Google Chrome instalado (usado para gerar o PDF);
- uma conta no LinkedIn;
- acesso a uma IA de chat, como ChatGPT, Claude ou Gemini, só para montar o perfil.

Os passos 1 a 4 são feitos uma vez só.

### 1. Baixe e abra o programa

1. Baixe o [job-applier-windows.zip](https://github.com/baxelin/job-applier/releases/latest/download/job-applier-windows.zip).
2. Clique com o botão direito no arquivo e escolha **Extrair Tudo**. Não abra o programa de dentro do `.zip`.
3. Na pasta extraída, dê dois cliques em `job-applier.exe`.
4. Se o Windows avisar que não reconhece o programa, clique em **Mais informações** e em **Executar assim mesmo**. O aviso aparece porque o programa não tem assinatura digital paga.

Abrem duas coisas: uma janela preta, que precisa ficar aberta enquanto você usa o programa, e o **painel**, no seu navegador. O painel vai dizer que falta um arquivo, e isso é esperado: os próximos passos resolvem.

### 2. Coloque a configuração inicial

O programa guarda os seus dados na pasta `job-applier`, dentro de **Documentos**. O painel mostra o caminho exato em "Pasta dos dados".

1. Baixe o [código do projeto](https://github.com/baxelin/job-applier/archive/refs/heads/main.zip) e extraia.
2. Copie a pasta `config` que está dentro dele para **Documentos\job-applier**.
3. Abra `Documentos\job-applier\config\config.json` com o Bloco de Notas, apague tudo e cole o texto abaixo.
4. Troque os cargos em `searches` e as cidades pelos seus e salve.

```json
{
  "daily_application_limit": 1000,
  "delay_between_actions_seconds": { "minimum": 2, "maximum": 6 },
  "delay_between_applications_seconds": { "minimum": 30, "maximum": 90 },
  "filters": {
    "job_languages": ["pt"],
    "workplace_types": ["remote", "hybrid", "on_site"],
    "on_site_cities": ["São Paulo"],
    "posted_within_hours": 720,
    "sort_by": "relevance",
    "minimum_fit_percentage": 30,
    "minimum_terms_for_fit": 3,
    "forbidden_title_words": ["sênior", "senior", "gerente"],
    "blocked_companies": []
  },
  "searches": [
    { "keywords": "Desenvolvedor Júnior", "location": "São Paulo, SP" },
    { "keywords": "Desenvolvedor Python", "location": "Brasil", "workplace_types": ["remote"] }
  ],
  "resume": {
    "weights": {
      "area_match": 3,
      "keyword_match": 4,
      "unwanted_area_penalty": 5,
      "keyword_occurrence_cap": 3
    },
    "bullets_per_experience": { "minimum": 1, "maximum": 3 },
    "bullets_per_project": { "minimum": 1, "maximum": 3 },
    "max_projects": 2,
    "max_skills": 14,
    "summary_skill_count": 4
  },
  "scan": {
    "max_pages_per_search": 10,
    "max_consecutive_extraction_errors": 3,
    "login_timeout_minutes": 10
  }
}
```

Mude só o que está entre aspas e mantenha as vírgulas e as chaves. O que cada opção faz está em [Ajustar as buscas e os filtros](#ajustar-as-buscas-e-os-filtros).

> [!NOTE]
> A configuração do projeto é para vagas de **tecnologia** (desenvolvimento e DevOps). Para outra profissão, também é preciso trocar as áreas e os termos do arquivo `termos.json`, o que dá mais trabalho.

### 3. Monte o seu perfil

No painel, abra **Perfil**:

1. Clique em **Copiar o texto** e cole numa conversa nova da IA de chat.
2. Responda às perguntas dela sobre experiência, formação, habilidades e pretensão salarial. Não precisa enviar o seu currículo.
3. No fim, a IA entrega um bloco de código. Copie o bloco inteiro, cole no campo do passo 2 da tela Perfil e clique em **Importar perfil**.

Se algo estiver errado, a tela lista o que corrigir. Você pode copiar essa lista e pedir para a própria IA arrumar.

### 4. Entre no LinkedIn

No painel, abra **Rodar** e clique em **Entrar no LinkedIn**. Abre uma janela do Firefox: faça o login nela, como de costume. O programa não vê nem guarda a sua senha; só a sessão fica salva no seu computador.

### 5. Comece com poucas vagas

Ainda em **Rodar**:

1. Clique primeiro em **Só buscar vagas (sem se candidatar)**, com o limite em 5.
2. Confira os currículos criados em `Documentos\job-applier\data\cvs`. Se algo não estiver bom, refaça o perfil.
3. Quando estiver satisfeito, use **Buscar vagas e se candidatar**, também com um limite baixo no começo.

> [!IMPORTANT]
> **Buscar vagas e se candidatar** envia candidaturas de verdade, sem pedir confirmação em cada uma.

## No dia a dia

Abra o `job-applier.exe`, vá em **Rodar** e escolha o que fazer. A janela do Firefox abre sozinha: não mexa nela enquanto o robô trabalha. O botão **Parar** encerra com segurança.

| Botão | O que faz |
| --- | --- |
| **Buscar vagas e se candidatar** | Procura vagas novas, cria o currículo e envia as candidaturas simplificadas |
| **Tentar de novo as vagas com perguntas já respondidas** | Envia **toda a fila, sem limite de vagas**: as que já têm currículo e ainda não foram enviadas (inclusive as da "Só buscar") e as travadas que já têm resposta para todas as perguntas |
| **Só buscar vagas (sem se candidatar)** | Procura vagas e cria os currículos, sem enviar nada |
| **Preencher vagas da InHire (você confere e envia)** | Abre as vagas da InHire e preenche o que sabe. [Você termina e envia](#preencher-vagas-da-inhire) |
| **Ensaiar vagas da InHire (sem enviar)** | Faz o mesmo sem abrir a janela e guarda uma imagem em `data\ensaios`, para você ver como fica |
| **Entrar no LinkedIn** | Refaz o login, quando a sessão expirar |

Depois de cada rodada, veja o que ficou para você:

- **Perguntas pendentes:** responda uma vez e a resposta vale para as próximas vagas. O **Painel** mostra quantas vagas travadas já têm todas as respostas e quantas ainda esperam por você; o botão de tentar de novo abre só as primeiras. Uma vaga pode travar outra vez se o formulário tiver uma pergunta nova mais adiante. Quando o campo tiver limite de caracteres, ou só puder ser preenchido no LinkedIn, a tela avisa. Depois de respondida, a pergunta vai para **Já respondidas, esperando nova tentativa**, no fim da tela. Se a resposta não servir para alguma vaga, ela continua na lista, com o motivo.
- **Respostas:** para rever ou corrigir o que o robô responde, veja [Rever, editar e apagar respostas](#rever-editar-e-apagar-respostas).
- **Vagas no site da empresa:** no **Painel**, clique em **abrir a lista**. Cada vaga traz o link do site e o currículo para baixar, já com o nome certo para enviar.

### Rever, editar e apagar respostas

Abra **Respostas** no painel. A busca procura na pergunta e na resposta.

| Grupo | O que dá para fazer |
| --- | --- |
| **Dadas por você no painel** | Editar e apagar |
| **Respostas prontas** (da entrevista ou escritas no arquivo) | Editar o texto. Cada uma vale para várias perguntas, por isso não dá para apagar |
| **O robô não responde, de propósito** | Escrever uma resposta, que passa a valer para todas as perguntas com aqueles trechos. Se a resposta certa depende do país da vaga, deixe como está |
| **Regras calculadas** (salário, anos de experiência e local) | Só consultar |

- Antes de apagar, a tela mostra o que o robô vai responder no lugar e quais vagas voltam a esperar por você.
- A mudança vale para as próximas candidaturas. Se um comando estiver rodando, vale a partir do próximo.
- Se a resposta mudou em outra aba, nada é gravado, e o que você digitou continua na tela.
- Antes de cada edição ou exclusão, o arquivo é copiado para `personal\copias-das-respostas`. Ficam as 10 cópias mais novas.
- Se você importar o perfil de novo, as respostas prontas voltam a ser as da entrevista. As dadas no painel continuam, a não ser que a entrevista nova responda a mesma coisa de outro jeito.

### Ver as suas vagas

Abra **Vagas** no painel. A lista mostra a situação de cada vaga, a aderência ao seu perfil, a observação do robô, os links, o currículo e um botão para escrever uma carta.

- Ela começa sem as vagas ignoradas. Para vê-las, com o motivo, escolha **Ignorada** em **Situação**.
- Dá para procurar por empresa ou cargo, filtrar por onde se candidatar e ordenar pela maior aderência.
- **Ver CV** abre o PDF no navegador, e **Baixar CV** salva com o nome que a empresa vai ver. Se você apagou ou moveu o PDF, a tela avisa.

A planilha `candidaturas.xlsx` continua sendo criada, com as mesmas informações e algumas a mais.

### Marcar o que você já resolveu

Em **Vagas**, cada vaga tem os botões que servem para a situação dela. Todos abrem uma página de confirmação antes de mudar alguma coisa.

| Botão | Quando usar | O que acontece |
| --- | --- | --- |
| **Já me candidatei** | Você se candidatou por conta própria | Vira `Candidatura enviada`, com o dia que você escolher, e o robô não tenta mais |
| **Descartar** | A vaga não interessa | Vira `Descartada por você` e sai das pendências |
| **Conferi: foi enviada** | O envio ficou sem confirmação ou deu erro, e você viu no site que a candidatura chegou | Vira `Candidatura enviada` |
| **Conferi: não foi enviada** | Você conferiu, e a candidatura não chegou | Vai para `Pendente – aplicar manualmente`. O robô nunca envia essas vagas sozinho. As da InHire voltam para a lista em que ele preenche e você envia |
| **Desfazer** | Você marcou por engano | A vaga volta a ser exatamente como era. Se ela voltar para a fila do robô, a página avisa |

- Enquanto um comando estiver rodando, o painel pede para esperar.
- A observação do robô não se perde: a sua marcação entra antes dela.
- Se a planilha estiver aberta no Excel, a marcação vale do mesmo jeito, e a planilha se atualiza na próxima vez que o robô rodar.

### Acompanhar o retorno das empresas

Quando uma empresa responder, abra **Vagas**, encontre a vaga e clique em **Retorno da empresa**. O botão aparece nas vagas com `Candidatura enviada`. Se você se candidatou por conta própria, use antes **Já me candidatei**.

1. Escolha **Em análise**, **Entrevista**, **Proposta** ou **Recusa**.
2. Confira o dia em que a empresa respondeu. O dia de uma entrevista marcada vai nas anotações.
3. Escreva as anotações, se quiser, e clique em **Salvar retorno**.

- Registre quantos quiser: duas entrevistas e uma recusa ficam as três no histórico. Vale como atual o de data mais recente.
- Errou? Em **Retorno da empresa**, use **Corrigir** ou **Apagar**. O que você apaga não volta.
- Em **Vagas**, o filtro **Retorno da empresa** mostra, por exemplo, só as entrevistas ou as candidaturas sem retorno. O **Painel** mostra quantas vagas há em cada retorno.
- Dá para registrar com um comando rodando. Só a planilha se atualiza depois.
- Uma vaga com retorno não aceita **Desfazer**, para o robô não se candidatar de novo. Apague os retornos antes.
- Na planilha, a aba **Retornos** tem o histórico completo.

### Ver as estatísticas

Abra **Estatísticas** no painel. A tela só mostra números, não muda nada, e quase todos eles são links para a lista das vagas contadas.

- **Envios por semana:** de segunda a domingo, nas últimas 12 semanas. Candidaturas sem o dia registrado ficam numa linha própria.
- **Respostas por busca, área e plataforma:** mostram onde vale a pena insistir. **Responderam** conta entrevista, proposta e recusa; **Chamaram**, só entrevista e proposta. "Em análise" não conta como resposta.
- **Motivos de vaga ignorada:** quantas o robô abriu e recusou e quantas nem abriu, porque a empresa, o título ou a repetição já bastavam.

Para os números fazerem sentido:

- Registre os [retornos das empresas](#acompanhar-o-retorno-das-empresas): sem eles, a taxa fica em zero.
- Uma candidatura só entra na taxa depois de 14 dias, para a empresa ter tempo de responder. Antes disso, aparece em **Recentes**.
- A porcentagem só aparece com 10 envios ou mais. Com menos, o acaso pesa demais.
- Se duas buscas acham a mesma vaga, ela conta para a primeira.
- A busca das vagas antigas é recuperada dos arquivos de `data\logs`. Se você os apagou, elas aparecem como **Busca não registrada**.

### Ver o que estudar

Abra **O que estudar** no painel. A tela mostra o que as vagas mais pedem e não está no seu currículo. Ela só lê: não muda vaga, currículo nem configuração.

- **Conhecimentos** e **Ferramentas e práticas** ficam em listas separadas, com quantas vagas pedem cada termo. Clique no número para ver as vagas.
- **Perto do que você já sabe** aponta os estudos mais curtos: Django, para quem já tem Python.
- **Áreas**, no alto da tela, mostram só as vagas de uma área. Vaga de duas áreas conta nas duas.
- **Palavras que o programa não conhece** são nomes frequentes que podem faltar no `termos.json`. É só uma sugestão, e algumas não têm nada a ver. Um termo novo que não está no currículo baixa a aderência das vagas.

Para os números fazerem sentido:

- As vagas ignoradas também contam, porque mostram o que o mercado pede. Ficam de fora as repetidas, as de área recusada e as de idioma não aceito.
- Uma vaga conta mesmo que cite o termo só na apresentação da empresa, e uma palavra comum pode ser confundida com um termo ("go", em inglês). Na dúvida, abra as vagas.
- Com menos de 30 vagas, a tela avisa que é só um começo e não mostra porcentagem nem palavras desconhecidas.
- Mudou o currículo ou o `termos.json`? A lista muda na hora.
- As palavras desconhecidas funcionam melhor em tecnologia, onde os nomes têm maiúscula. Em áreas como RH, quase não aparecem.

### Preencher vagas da InHire

A InHire é um site que muitas empresas usam para receber candidaturas. Ele não pede login, mas usa uma verificação contra robôs. Por isso o robô só preenche: quem envia é você.

1. Em **Rodar**, escolha quantas vagas abrir (comece com 1) e clique em **Preencher vagas da InHire**.
2. Espere aparecer **AGORA É COM VOCÊ** no andamento. A lista mostra o que falta preencher, como CPF, país e cidade, e onde está o currículo daquela vaga.
3. Na janela do Firefox, complete os campos, anexe o currículo, confira tudo e envie.
4. Deixe a janela aberta até o site mostrar que a inscrição foi feita. O robô anota o envio e segue para a próxima vaga.

Se você fechar a janela sem enviar, ou passar de 30 minutos, a vaga **sai da fila**: ela aparece no painel como envio sem confirmação, com o link, para você conferir ou terminar pelo seu navegador. Se a empresa fizer uma pergunta que o robô não sabe responder, ele não preenche nada: responda em **Perguntas pendentes** e clique no botão da InHire de novo. A vaga só volta quando todas as perguntas dela tiverem resposta.

### Fazer uma carta de apresentação

Quando uma vaga pedir carta, abra **Cartas** no painel. O robô só escreve as cartas que você pedir e não as anexa a nenhuma candidatura: quem envia é você.

1. Na primeira vez, clique em **Escrever os textos** e conte em duas ou três frases como você se apresenta em cada área. É opcional, mas sem isso a carta repete o resumo do currículo.
2. Clique em **Nova carta**. Procure uma vaga que o robô já viu ou preencha a empresa, o cargo e a descrição. Se quiser, diga quem vai ler e por que a vaga interessa a você.
3. Clique em **Gerar carta**, leia e ajuste o texto ali mesmo.
4. Clique em **Salvar e gerar PDF** e depois em **Baixar PDF**.

A carta só usa o que está no seu perfil e o que você digitou. Ela sai no idioma da vaga, português ou inglês; para quem tem o perfil só em português, sai sempre em português. **Gerar de novo** avisa antes de trocar um texto que você editou e guarda a sua versão num arquivo `.txt`.

### Onde ficam os seus arquivos

Tudo fica em **Documentos\job-applier**, no seu computador, fora da pasta do programa. Para atualizar, baixe a versão nova e use no lugar da antiga: nada se perde. Se a versão nova precisar mudar o formato do banco de vagas, ela salva uma cópia dele antes.

| Pasta ou arquivo | Conteúdo |
| --- | --- |
| `data\candidaturas.xlsx` | Planilha com todas as vagas e a situação de cada uma |
| `data\cvs\` | Currículos em PDF, um por vaga |
| `data\cartas\` | Cartas de apresentação: os PDFs, os textos e as versões editadas que você substituiu |
| `data\job_applier.db` | O banco de vagas: tudo o que o programa já fez. A planilha é criada a partir dele |
| `data\copias-do-banco\` | [Cópias de segurança do banco](#voltar-para-uma-cópia-do-banco), feitas antes de uma atualização |
| `data\envios\` | Imagens de cada formulário enviado, o que foi respondido e, nas vagas da InHire, o currículo para anexar |
| `personal\` | O seu perfil, as suas respostas e os textos de apresentação das cartas |
| `config\` | Buscas, filtros e termos |
| `profile\` | A sessão do LinkedIn. **Não compartilhe esta pasta** |

A planilha é refeita a cada execução, então o que você escrever nela se perde.

### Voltar para uma cópia do banco

Você só precisa disto se o programa parar de funcionar depois de uma atualização ou se as suas vagas sumirem.

As cópias ficam em `Documentos\job-applier\data\copias-do-banco`. O nome diz a versão do banco e quando a cópia foi feita: `job_applier_versao-7_2026-12-29_18-30-05.db` é de 29/12/2026, às 18:30. O programa guarda as 5 mais novas e apaga as mais antigas sozinho. Ele não faz cópias todo dia, só antes de uma atualização que muda o banco.

> [!WARNING]
> A cópia não sabe o que aconteceu depois dela. Vagas em que você **já se candidatou** podem voltar para a fila e ser **enviadas de novo**. Se você enviou candidaturas depois da data da cópia, não use **Buscar vagas e se candidatar** nem **Tentar de novo as vagas que travaram em pergunta** depois de restaurar. Antes, [abra uma issue](https://github.com/baxelin/job-applier/issues) pedindo ajuda, sem enviar os seus arquivos.

1. Feche o programa: a janela preta e a página do painel.
2. Copie a planilha `data\candidaturas.xlsx` para outra pasta, como a Área de Trabalho. Ela mostra o que já foi enviado, e o programa vai refazê-la com os dados da cópia.
3. Na pasta `data`, mude o nome do arquivo `job_applier` (ou `job_applier.db`) para `job_applier-antigo`. Não apague: é ele que tem as informações mais recentes.
4. Abra `copias-do-banco`, copie o arquivo da data que você quer e cole na pasta `data`.
5. Mude o nome do arquivo colado para `job_applier.db`. Se o Windows não mostra o `.db` no fim dos nomes, escreva só `job_applier`.
6. Abra o programa. Se a cópia for de uma versão anterior, ele a atualiza sozinho.

Para desfazer, feche o programa e devolva o nome original ao arquivo do passo 3.

### O que significa cada status

| Status | Significado |
| --- | --- |
| `Candidatura enviada` | Enviada e confirmada pelo LinkedIn ou pela InHire, ou marcada por você |
| `CV gerado` | Currículo pronto, candidatura ainda não enviada |
| `Pendente – pergunta sem resposta` | Falta você responder uma pergunta do formulário |
| `Pendente – aplicar manualmente` | A candidatura fica com você, quase sempre no site da empresa. Se a coluna **Candidatura** disser `Desconhecida`, o robô não reconheceu o botão: abra o **Link da vaga** e confira no LinkedIn |
| `Ignorada` | Não passou nos filtros (o motivo está em **Observação**) |
| `Descartada por você` | Você descartou a vaga no painel |
| `Envio sem confirmação – conferir` | A candidatura pode ter sido enviada. Confira no site e marque o resultado em **Vagas** |
| `Erro` | Algo falhou. Confira no LinkedIn se a candidatura foi enviada e marque o resultado em **Vagas** |
| `Ensaio OK` | Formulário preenchido num teste, sem enviar (só pelo terminal) |

### Ajustar as buscas e os filtros

Edite `config\config.json` com o Bloco de Notas. As mudanças valem na próxima execução.

| Opção | Para que serve |
| --- | --- |
| `searches` | As buscas: cargo (`keywords`) e local (`location`) |
| `workplace_types` | Modalidades: `remote` (remoto), `hybrid` (híbrido), `on_site` (presencial) |
| `on_site_cities` | Cidades onde você aceita presencial ou híbrido. Fora delas, só vagas remotas |
| `forbidden_title_words` | Vagas com estas palavras no título são ignoradas |
| `blocked_companies` | Empresas que você não quer |
| `minimum_fit_percentage` | Porcentagem mínima dos termos da vaga que você precisa ter |
| `minimum_terms_for_fit` | A porcentagem acima só é cobrada em vagas com pelo menos este número de termos |
| `posted_within_hours` | Idade máxima da vaga, em horas (720 = 30 dias) |
| `job_languages` | Idiomas das vagas: `pt` e `en`. O perfil da entrevista é só em português, então mantenha `["pt"]` |

## Problemas comuns

| O que acontece | O que fazer |
| --- | --- |
| O painel não abriu | Com a janela preta aberta, acesse no navegador o endereço que aparece nela (normalmente <http://127.0.0.1:8765/>) |
| "Já tem um comando rodando nesta pasta" | Uma busca, um envio ou o login já está aberto em outra janela ou no painel. Espere terminar ou pare por lá |
| "Arquivo não encontrado: ...termos.json" | A pasta `config` não está em **Documentos\job-applier**. Refaça o [passo 2](#2-coloque-a-configuração-inicial) |
| "Arquivo não encontrado: ...cv_base.json" | Falta montar o perfil. Faça o [passo 3](#3-monte-o-seu-perfil) |
| "Textos sem inglês" ao importar o perfil | Falta `"job_languages": ["pt"]` dentro de `filters`, no `config.json` |
| "Nenhum navegador para gerar o PDF" | Instale o Microsoft Edge ou o Google Chrome |
| O LinkedIn pede verificação de segurança | Pare por alguns dias. Depois, use **Entrar no LinkedIn**, resolva a verificação e volte com menos vagas |
| "Não consegui salvar a cópia de segurança do banco de vagas" | O programa não atualizou nada, e os seus dados continuam como estavam. Libere espaço no disco, confira se a pasta que aparece na mensagem não está bloqueada e clique em **Tentar de novo** |
| "Não consegui atualizar o banco de vagas" | Também nada mudou. Feche as outras janelas do programa e tente de novo. Se continuar, abra uma issue com o texto da mensagem |
| A InHire recusa o envio ou insiste na verificação | Feche a janela e candidate-se pelo seu navegador, com o link que aparece no painel |
| Uma vaga ficou com `Erro` | Em **Vagas**, escolha a situação **Erro**, leia a observação, confira no LinkedIn se a candidatura foi enviada e marque o resultado |

Não achou o seu problema? [Abra uma issue](https://github.com/baxelin/job-applier/issues) contando o que aconteceu. Não envie as pastas `personal`, `profile` nem `data`: elas têm dados pessoais.

---

## Para desenvolvedores

Python 3.13, Playwright (Firefox), Pydantic, SQLite, Jinja2, openpyxl e pytest. A adaptação dos currículos e as respostas são determinísticas (regras, pesos e modelos): o código não chama nenhum modelo de linguagem.

### Estrutura

| Pasta | Responsabilidade |
| --- | --- |
| `src/job_applier/linkedin/` | Navegação, leitura das páginas, busca, ensaio e envio |
| `src/job_applier/inhire/` | Vagas da InHire: leitura do formulário, preenchimento e espera do envio pela pessoa |
| `src/job_applier/matching/` | Análise da vaga: termos, idioma, área, local e aderência |
| `src/job_applier/resume/` | Montagem do currículo e geração do PDF |
| `src/job_applier/cover_letter/` | Cartas de apresentação: texto, edição e PDF |
| `src/job_applier/answering/` | Respostas dos formulários |
| `src/job_applier/onboarding/` | Entrevista e importação do perfil |
| `src/job_applier/web/` | Painel no navegador |
| `src/job_applier/storage/` | Banco SQLite e planilha |
| `src/job_applier/reporting/` | Resumo do dia, estatísticas e o que estudar |
| `src/job_applier/regression/` | Comparação dos currículos e respostas antes e depois de uma refatoração |
| `tests/` | Testes, na mesma estrutura de `src/` |

### Rodar com Docker

Na raiz do projeto, no Prompt de Comando, com o Docker Desktop aberto:

```bat
copy personal\cv_base.example.json personal\cv_base.json
copy personal\respostas.example.json personal\respostas.json
docker compose build
docker compose run --rm app
```

O último comando verifica o navegador e valida os dados. Preencha os dois arquivos de `personal/` com os seus dados. Rode `docker compose build` de novo quando o código mudar; alterações em `config/`, `personal/` e `data/` não precisam disso.

Os comandos que abrem o navegador precisam de `--service-ports` e podem ser acompanhados em <http://localhost:6080/vnc.html>.

### Rodar sem Docker

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m playwright install firefox
.venv\Scripts\python -m job_applier
```

- O Firefox abre numa janela normal, e Ctrl+C interrompe a execução.
- O login fica em `profile/`, separado do login do Docker.
- O WeasyPrint não roda no Windows sem o Pango. O PDF é impresso pelo Edge ou pelo Chrome; sem nenhum dos dois, rode `.venv\Scripts\python -m playwright install chromium`.

### Comandos

Prefixo no Docker: `docker compose run --rm --service-ports app python -m job_applier`. Sem Docker: `.venv\Scripts\python -m job_applier`.

| Comando | O que faz |
| --- | --- |
| `validar` | Verifica o navegador e valida os dados (padrão) |
| `login` | Abre o LinkedIn para o login manual |
| `buscar [--max-vagas N]` | Busca vagas e gera os currículos |
| `ensaiar [--max-vagas N] [--repetir-pendentes \| --repetir-todas]` | Preenche os formulários e descarta antes de enviar (padrão: 20 vagas) |
| `aplicar [--max-vagas N] [--repetir-pendentes \| --repetir-todas]` | **Envia** as candidaturas da fila |
| `buscar-e-aplicar [--max-vagas N]` | Busca e **envia** na mesma execução |
| `inhire [--max-vagas N] [--ensaio] [--repetir-todas]` | Preenche vagas da InHire e espera você enviar (padrão: 1 vaga). Com `--ensaio`, só preenche e guarda a imagem |
| `cv data/vagas` | Gera currículos a partir de arquivos `.txt` |
| `planilha` | Recria a planilha a partir do banco |
| `relatorio [--data AAAA-MM-DD]` | Mostra o resumo do dia |
| `entrevista` | Grava o texto da entrevista em `entrevista.txt` |
| `importar perfil.json` | Importa o perfil entregue pela IA |
| `painel [--porta 8765]` | Abre o painel no navegador, só nesta máquina (use sem Docker). Se a pasta já tem um aberto, só mostra a página dele |
| `regressao gravar\|comparar [nome]` | Grava ou compara a foto dos currículos e respostas |

`--repetir-pendentes` inclui as vagas travadas que já têm resposta para todas as perguntas; `--repetir-todas` inclui também as que ainda não têm. No `inhire`, as já respondidas entram sempre. No `ensaiar`, as duas opções também repetem as vagas com erro; o `aplicar` nunca repete essas.

Para usar outra pasta de dados, com `personal/`, `config/`, `data/` e `profile/` próprios, passe `--pasta` antes do comando:

```bat
.venv\Scripts\python -m job_applier --pasta perfis\maria buscar --max-vagas 10
```

### Como o envio se protege

- **Pergunta sem resposta segura:** a candidatura não é enviada e a vaga fica pendente.
- **Envio sem confirmação do LinkedIn:** o envio é registrado antes do clique. Se a confirmação não aparecer, ou se o programa for fechado no meio, a vaga nunca é reenviada sozinha e aparece no painel e no resumo do dia para você conferir no LinkedIn.
- **InHire:** o programa não tem código para anexar, aceitar termos nem enviar nesse site. O envio é registrado antes de a janela passar para a pessoa, e só a mensagem de sucesso do site o confirma.
- **Captcha, verificação ou restrição:** a execução para na hora.
- **Limite diário:** opcional, em `daily_submission_limit` no `config.json`. Conta também as candidaturas que você marcar com a data de hoje. Sem ele, só o `--max-vagas` limita os envios.

O banco `data/job_applier.db` é a fonte da verdade, e a planilha é recriada a partir dele. Antes de migrar um banco que já existe, o programa o copia para `data/copias-do-banco/`; sem a cópia, a migração não roda, e todas as migrações pendentes entram numa transação só. Para diagnóstico, veja `data/logs/` (andamento), `data/debug/` (HTML e imagens das páginas com problema), `data/ensaios/` e `data/envios/` (formulários preenchidos).

### Recomeçar do zero

Vagas registradas no banco não são abertas de novo. Para apagar o histórico, feche o Excel e rode:

```bat
del data\job_applier.db*
del data\candidaturas.xlsx
del data\cvs\*.pdf
rmdir /s /q data\ensaios data\envios data\debug data\logs
```

Isso apaga também o registro das candidaturas já enviadas. As cópias em `data\copias-do-banco` ficam; apague a pasta se não quiser mais nenhuma. O login e os dados de `personal/` continuam.

### Testes

```bat
docker compose run --rm app pytest
.venv\Scripts\python -m pytest
```

O GitHub Actions roda os testes a cada push na `main` e em cada pull request, direto no runner e dentro do Docker.

### Gerar o .exe

Cada tag `v*` publica uma versão em Releases ([release.yml](.github/workflows/release.yml)), nesta ordem:

1. Confere se a tag é `v` + a versão do `pyproject.toml`. Se não for, para ali.
2. Roda os testes no Linux e, ao mesmo tempo, gera o `.exe` num runner Windows.
3. Confere o `.exe` ([release_checks/](release_checks/)), só com dados fictícios: ele abre, cria um CV em PDF com o texto esperado e atualiza um banco da v0.1.0, com cópia de segurança e sem mudar os dados.
4. Publica, só se tudo passou. Se um teste falhar por instabilidade, use **Re-run failed jobs** na página da execução.

Rodar o workflow à mão (**Run workflow**) faz as mesmas conferências e gera só o artefato, sem publicar.

Para gerar e conferir localmente:

```bat
pip install ".[build]"
set PLAYWRIGHT_BROWSERS_PATH=0
playwright install firefox
cd packaging
pyinstaller --noconfirm job-applier.spec
cd ..
python -m release_checks.check_program packaging\dist\job-applier\job-applier.exe
```

O resultado fica em `packaging\dist\job-applier\`.

# TODO

Itens marcados com **(testado)** foram reproduzidos; os outros problemas vieram da leitura do código em 29/12/2026.

## Correções

### Prioridade alta

- [x] **Responder uma pergunta no painel pode travar o programa (testado).** `AnswerBookEditor` grava só o português. Com `en` em `job_languages`, os dados base ficam inválidos ("Textos sem inglês") e nenhum comando de busca ou envio roda. Pedir as duas versões ou aceitar resposta sem inglês, e validar o conjunto antes de gravar.
- [x] **Risco de candidatura repetida.** Se a execução parar entre o clique em enviar e o registro (botão Parar, Ctrl+C ou erro do navegador na espera da confirmação), a vaga continua na fila e volta no próximo `aplicar`. Registrar "envio iniciado" antes do clique e nunca repetir essa vaga sozinho.
- [x] **"Sim" indevido em pergunta com exigência de anos (testado).** "Do you have experience with Python (5+ years)?" recebe "Yes" com 2 anos no CV. Comparar os anos pedidos com os do CV.
- [x] **Vagas perdidas quando a leitura falha.** Uma busca sem nenhum card reconhecido, ou com vagas que não puderam ser lidas, conta como percorrida; a próxima só pede as publicadas depois dela. Diferenciar "sem resultados" de "layout não reconhecido" e não avançar a janela nesses casos.
- [x] **Vaga em outro idioma é tratada como português (testado com alemão e espanhol).** As buscas em `European Union` e `Worldwide` podem gerar CV e candidatura em português para elas. Reconhecer "outro idioma" e ignorar.

### Prioridade média

- [x] **Uma falha isolada encerra a execução inteira.** Acontece com queda de conexão (testado: só o tempo esgotado é tratado em `_go_to`), erro ao abrir o formulário e PDF do CV que sumiu de `data/cvs`. Registrar a falha na vaga, seguir para a próxima e manter o limite de falhas seguidas.
- [x] **Resposta salva que nunca é usada (testado).** Campo de busca com sugestões ignora a resposta gravada, e campo numérico descarta texto como "3 anos". Validar no painel pelo tipo do campo e avisar quando a pergunta só puder ser respondida no LinkedIn.
- [x] **Importar o perfil de novo descarta as respostas dadas no painel.** Elas ficam só na cópia de segurança. Juntar as respostas antigas às novas.
- [x] **Vaga com tipo de candidatura desconhecido fica esquecida.** Ganha CV e status `cv_gerado`, mas não entra em nenhuma fila nem no resumo do dia.
- [x] **Dois painéis abertos ao mesmo tempo (testado no Windows).** Abrir o `.exe` duas vezes sobe dois servidores na mesma porta. Detectar o painel aberto e só mostrar a página dele; impedir também duas execuções na mesma pasta.
- [x] **Execução interrompida registra 0 vagas vistas**, mesmo depois de processar várias (`ScanCommand`). Preservar a contagem e, ao iniciar, encerrar execuções antigas que ficaram "em andamento".

## Funcionalidades

- [x] Botão que gera carta de apresentação para as vagas que o usuário desejar. Ex: Vaga X pediu uma carta, usuário tem um botão que ao apertar ele consegue indicar informações da vaga e então o robo gera uma carta de apresentação com a opção de editar no proprio programa e também gerar um pdf
- [ ] Candidatar-se automaticamente às vagas da Gupy e da InHire. **Parcial:**
  - [x] InHire em modo assistido: o robô preenche, e a pessoa anexa o CV, aceita os termos e envia (o site usa captcha).
  - [ ] Gupy: adiada em 30/12/2026, segue manual (conta única para todas as empresas e área de candidatura vedada a robôs).
- [x] Tela de vagas no painel: lista com filtros, link da vaga, CV e observação, sem depender da planilha.
- [x] Marcar uma vaga pelo painel como aplicada manualmente, descartada ou conferida depois de um erro.
- [x] Acompanhar o retorno das empresas (em análise, entrevista, recusa, proposta), com data e anotações.
- [x] Estatísticas: envios por semana, taxa de resposta por busca, área e plataforma, e motivos mais comuns de vaga ignorada.
- [x] Termos mais pedidos que faltam no CV, somando as vagas do banco, para orientar os estudos e a revisão do glossário.
- [x] Repetir só as vagas pendentes cujas perguntas já têm resposta, em vez de reabrir todas.
- [ ] Rever, editar e apagar respostas pelo painel; esconder da lista a pergunta já respondida que espera nova tentativa.
- [ ] Escolher se o robô mantém ou desmarca "Seguir a empresa" (hoje fica como o LinkedIn deixou).

## Facilitar para novos usuários

- [ ] Criar a configuração inicial (`config/`) sozinho na primeira abertura do `.exe`, já compatível com o perfil da entrevista (só em português).
- [ ] Colocar um README explicando como rodar o programa para novos usuários.
- [ ] Editar buscas, cidades, filtros e empresas bloqueadas pelo painel, sem mexer no `config.json`.
- [ ] Incluir projetos e GitHub na entrevista: hoje o CV de quem usa o onboarding sai sem a seção de projetos.
- [ ] Aceitar inglês na entrevista, para quem também quer vagas em inglês.
- [ ] Modelos prontos de `termos.json` para outras profissões.
- [ ] Prévia do CV no painel depois de importar o perfil, antes da primeira busca.
- [ ] Limite de vagas e confirmação no botão "Tentar de novo as vagas com perguntas já respondidas", que hoje envia a fila inteira.
- [ ] Conferir antes de rodar se o perfil, o login e o navegador do PDF estão prontos, mostrando no painel o que falta.
- [ ] Avisar no painel quando houver versão nova.
- [ ] Traduzir para português simples os erros de `config.json` e `termos.json`, que hoje aparecem no formato do Pydantic.

## Manutenção

- [ ] Descobrir qual teste de `tests/linkedin` falha de vez em quando (visto uma vez em 29/12/2026, com vários Firefox abertos ao mesmo tempo).
- [ ] Rodar os testes também no Windows no CI: o `.exe` é para Windows, e só o Linux é testado.
- [x] Rodar os testes antes de publicar uma versão, conferir se a tag bate com a versão do `pyproject.toml` e gerar um PDF de verdade com o `.exe`.
- [ ] Adicionar Ruff, verificação de tipos e cobertura de testes ao CI.
- [ ] Acelerar os testes (cerca de 3min30 no Windows): medir os mais lentos e avaliar execução em paralelo.
- [ ] Reaproveitar o mesmo navegador para gerar os PDFs no Windows: hoje um Chromium abre e fecha a cada CV.
- [x] Copiar o banco antes de aplicar migrações e manter alguns backups automáticos.
- [ ] Limpar arquivos antigos de `data/debug`, `data/logs`, `data/ensaios` e `data/envios`, que crescem sem limite e guardam dados pessoais.
- [ ] Separar a montagem dos objetos da leitura dos argumentos em `cli.py` (360 linhas, a maior classe do projeto).
- [ ] Atualizações automáticas de dependências (Dependabot), que estão fixadas em versões exatas.

## Portfólio

- [ ] Escolher uma licença e adicionar o arquivo `LICENSE`.
- [ ] Colocar imagens ou um GIF do painel e um CV de exemplo no README, com dados fictícios.
- [ ] Adicionar um diagrama da arquitetura e do fluxo de uma vaga ao README.

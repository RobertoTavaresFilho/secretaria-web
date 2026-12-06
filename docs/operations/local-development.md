# Desenvolvimento local

## Pré-requisitos

- Docker Desktop com Docker Compose v2.
- Node.js 22 ou superior para executar o frontend fora do Docker.
- Python 3.11 ou superior para executar o backend fora do Docker.

## Subir a aplicação

1. Copie `.env.example` para `.env` e substitua `SECRET_KEY` e `DB_PASSWORD` por valores locais.
2. Na raiz do repositório, execute `docker compose up --build`.
3. Acesse o frontend em `http://localhost:5173` e a API em `http://localhost:8000/api/health/`.
4. Para encerrar, use `docker compose down`. Os dados do PostgreSQL e Redis permanecem nos volumes locais.

O Compose sobe também o `worker`, o `transcriber` e o `beat` do Celery (ver as seções de WhatsApp e de respostas automáticas). Ele aguarda o healthcheck do PostgreSQL e do Redis antes de iniciar o backend. O backend aplica migrações no início. O Vite encaminha `/api` para o serviço Django. O Compose usa um banco persistente; os testes unitários usam SQLite em memória quando `DB_HOST` não está definido.

## Criar um restaurante e o primeiro administrador

Não há cadastro público. Use o comando interno:

```powershell
docker compose exec backend python manage.py provision_tenant --name "Meu Restaurante" --slug meu-restaurante --admin-email dono@exemplo.com
```

O administrador é criado sem senha utilizável e recebe por e-mail um link para definir a senha (`/redefinir-senha/confirmar/...`). Em desenvolvimento, o e-mail é impresso no terminal do comando. Os convites enviados pela aplicação aparecem em `docker compose logs backend`. Os links usam `FRONTEND_URL` (padrão `http://localhost:5173`).

## Roteiro ponta a ponta

Com a stack no ar, `bash scripts/e2e-walkthrough.sh` percorre pelo proxy do Vite:

- provisionamento de dois restaurantes;
- primeiro acesso dos administradores;
- convite e aceite de um gerente, com recusa da reutilização do token;
- sessão única entre dois dispositivos, logout e erro genérico de login;
- isolamento entre restaurantes (404 ao ler, alterar ou encerrar sessões de funcionário de outro restaurante, e `tenant_id` ignorado);
- eventos de auditoria, sem senha registrada;
- WhatsApp (E3): conexão do Alfa com o token fake (`connecting`), boas-vindas configurada pelo administrador, POST assinado no webhook (status `active`, mensagem recebida e boas-vindas enviada, processadas pelo worker), reenvio do mesmo POST sem duplicar mensagens, assinatura errada ou ausente com 403, desafio de verificação, gerente lendo (200) e recebendo 403 ao editar ou desconectar, Beta com `not_connected` e lista vazia, desconexão mantendo o histórico;
- conversas e atendimento humano (E4): um atendente é convidado e entra; uma mensagem de cliente (webhook assinado) deixa a conversa em `waiting_human` e `counts.waiting_human` fica maior ou igual a 1; o atendente assume (200) e o gerente recebe 409 ao tentar assumir; o atendente responde (201) e a mensagem fica `sent` no cliente simulado; o gerente transfere para si (200) e a resposta do atendente passa a receber 409; o gerente conclui e uma nova mensagem do cliente devolve a conversa a `waiting_human`; o admin do Beta recebe 404 na conversa do Alfa e não vê o contato na lista;
- respostas automáticas da IA (E5, modo falso): o gerente recebe 403 ao ligar a IA e o administrador consegue (200); uma mensagem de texto recebe "Resposta automática de teste." (pendente e depois enviada); "Quero um atendente" deixa a conversa em `waiting_human` com o motivo "Cliente pediu atendente" e o aviso enviado; um áudio recebe a transcrição "Transcrição de teste." e a resposta automática; o Beta continua sem mensagens, sem conversas e com 404 na conversa do Alfa;
- reservas no painel (E6, parte 1): o atendente cria uma reserva válida (201, confirmada); o gerente cria três grupos de 10 até lotar o turno; uma reserva que passa da capacidade recebe 409 com `over_capacity`; o atendente que manda `force` recebe 403; o gerente força (201, `forced`); um grupo de 12 entra como pendente (`to_pending`) e é aprovado pelo gerente (o atendente recebe 403); cancelar duas vezes gera um único evento `cancelled`; a lista do dia (pessoas e capacidade por turno, telefone mascarado), o resumo do mês e os horários permitidos; o Beta recebe 404 e não vê nada do Alfa. A data usada é a primeira sexta-feira a 30 dias ou mais;
- configuração operacional (E2): regras de reserva (publicação recusada com campos faltando e aceita depois), horários com dois períodos retornados como `HH:MM`, cardápio com item com preço e item sem preço, gerente lendo o cardápio publicado e recebendo 403 ao criar rascunho, restaurante Beta com `published: null` e `reservations_enabled: true` apenas no Alfa.

Verificado em 06/12/2026: 0 falhas (E0/E1, E2, E3, E4, E5 e E6 parte 1). Requer bash (Git Bash no Windows), `curl` e `openssl`. A seção do E6 reaproveita as sessões do atendente, do gerente e do Beta, sem novos logins. A seção do E5 reaproveita a conexão do E4 e a sessão do administrador, do gerente e do Beta (sem novos logins), com um cliente novo por cenário. A seção do E4 reconecta o Alfa com outro `phone_number_id` (a seção do E3 termina desconectando) e usa um cliente novo a cada execução (número derivado do horário). As seções do WhatsApp chamam o webhook direto no backend (`localhost:8000`), assinado com o segredo de desenvolvimento, e espera o worker com tentativas de até cerca de 20 segundos. O login tem limite de 10 por minuto por endereço: rodar o roteiro várias vezes seguidas pode causar falhas por HTTP 429; aguarde cerca de um minuto entre as execuções.

## Testes do backend contra o PostgreSQL do Compose

Com os serviços `db` e `redis` no ar, rode a suíte em um container descartável da imagem do backend (verificado em 05/12/2026: suíte completa passando, incluindo o teste concorrente de publicação, inclusive em banco PostgreSQL novo):

```powershell
docker compose run --rm --no-deps -v "${PWD}/backend:/src" -w /src -e DJANGO_SETTINGS_MODULE=config.settings.test backend sh -c "pip install -q '.[dev]' && python -m pytest -q -p no:cacheprovider"
```

O Django cria e remove o banco `test_<DB_NAME>` automaticamente.

## Verificação rápida da stack

```powershell
curl http://localhost:8000/api/health/      # API direta
curl http://localhost:5173/api/health/      # API via proxy do Vite
```

O proxy do Vite preserva o cabeçalho `Host` do navegador (`changeOrigin: false`) para que `ALLOWED_HOSTS` e a verificação de origem do CSRF do Django enxerguem `localhost:5173`.

## Executar verificações sem Docker

Backend:

```powershell
cd backend
python -m pip install -e ".[dev]"
python manage.py check
python -m pytest -q
ruff check .
```

Frontend:

```powershell
cd frontend
npm ci
npm test
npm run build
```

Para usar PostgreSQL local fora do Compose, configure `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` e `DB_PORT`. `config.settings.production` valida segredos e ativa cookies seguros; use esse módulo apenas atrás de HTTPS e depois de configurar o proxy confiável.

## Configuração por ambiente

- `config.settings.development`: padrão do `manage.py`, destinado somente ao desenvolvimento.
- `config.settings.test`: testes rápidos em SQLite; muda para PostgreSQL quando `DB_HOST` estiver configurado.
- `config.settings.production`: padrão de `wsgi.py` e `asgi.py`. Falha ao iniciar se:
  - `SECRET_KEY` ou `DB_PASSWORD` estiver ausente, ou `DEBUG=true`;
  - `ALLOWED_HOSTS` (lista separada por vírgulas) estiver vazia;
  - `FRONTEND_URL` não for uma URL `https` pública (localhost é recusado). A origem dela vira `CSRF_TRUSTED_ORIGINS`;
  - `REDIS_URL` estiver ausente. Os contadores de limite de tentativas ficam no Redis, compartilhados entre processos.
- `NUM_PROXIES`: número de proxies reversos confiáveis à frente da aplicação. O padrão é `0`: `X-Forwarded-For` é ignorado, e um cliente não consegue trocar de identidade para escapar dos limites. Com valor maior que zero, a produção também confia em `X-Forwarded-Proto` (`SECURE_PROXY_SSL_HEADER`).
- Limites de tentativas: login 10/minuto por endereço (`LOGIN_RATE`) e 20/hora por conta (`LOGIN_ACCOUNT_RATE`); redefinição de senha, aceite e criação de convite também têm limite. Respostas acima do limite retornam HTTP 429.
- Política de senha: mínimo de 12 caracteres e pelo menos 6 caracteres diferentes. Senhas comuns, só numéricas ou parecidas com o e-mail são recusadas. Vale para o aceite de convite e para a redefinição de senha.
- SMTP: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` e `DEFAULT_FROM_EMAIL`.

Nunca versione `.env`, tokens, senhas ou chaves reais. Logs são JSON e o filtro remove valores associados a password, token, secret key, cookie, authorization e bearer token.

## Configuração operacional (E2): rascunho e publicação

Cada restaurante configura quatro áreas versionadas, todas sob `/api/config/`: `hours` (horários e exceções), `reservation-rules` (cinco valores inteiros), `menu` (cardápio manual) e `knowledge` (base de conhecimento). O perfil do restaurante fica em `/api/restaurant/` (administrador e gerente leem, só o administrador altera; o atendente recebe 403) e o checklist de primeiros passos em `/api/config/status/`.

Fluxo de uma área, igual para as quatro:

1. `POST /api/config/<área>/draft/` cria o rascunho (201; 200 se já existir). Há um rascunho por área e restaurante.
2. `PUT /api/config/<área>/draft/` grava o conteúdo inteiro da área. A resposta traz `content`, `changes` (diferença para o publicado) e `warnings`.
3. `POST /api/config/<área>/publish/` valida e publica. Campos obrigatórios faltando ou publicar sem alterações retornam 400 com `errors`.
4. `DELETE /api/config/<área>/draft/` descarta o rascunho. `GET /api/config/<área>/versions/` lista o histórico.

`GET /api/config/<área>/` devolve o conteúdo publicado (`published: null` se nunca publicado), a versão e `has_draft`. Administrador e gerente leem; só o administrador cria, edita, publica ou descarta (o gerente recebe 403). Os itens do cardápio ganham chave estável no servidor; leia-as de `GET /api/config/menu/`. Horários usam `HH:MM`. As reservas só ficam habilitadas (`reservations_enabled`) quando há horários e regras publicados.

### Fuso horário e feriados

- `provision_tenant` aceita `--timezone` (nome IANA, padrão `America/Sao_Paulo`), por exemplo `--timezone America/Manaus`.
- Os feriados nacionais vêm do pacote Python `holidays`, sem feriados estaduais ou municipais, e são expostos em `GET /api/config/hours/holidays/?year=AAAA` como `[{date, name, kind}]`. `kind` é `feriado` (categoria padrão do pacote) ou `ponto facultativo` (só Carnaval, Quarta-feira de Cinzas e Corpus Christi). Sem `year`, vale o ano local do restaurante. Um feriado não altera os horários sozinho; uma exceção cadastrada para a data prevalece.

## WhatsApp (E3): processos, variáveis e conexão

### Worker e beat

O envio e o processamento de eventos do WhatsApp rodam no Celery, com o Redis como corretor. O `compose.yaml` tem dois serviços além do backend, com a mesma imagem e o mesmo `.env`:

- `worker`: `celery -A config worker -l info`. Processa `process_webhook_event` e `send_message`, com novas tentativas e espera crescente.
- `beat`: `celery -A config beat -l info`. Agenda `requeue_stale` a cada 60 segundos. Ela reenfileira eventos e mensagens com mais de 2 minutos cuja cadeia de tentativas nunca começou (por exemplo, o corretor estava fora do ar quando o item foi gravado). Itens que já tiveram tentativa não são reenfileirados, para não duplicar cadeias.

`config/celery.py` assume `config.settings.production` quando `DJANGO_SETTINGS_MODULE` não está definida; por isso o Compose define `DJANGO_SETTINGS_MODULE=config.settings.development` nos três serviços. Em produção, rode um único `beat` por ambiente e quantos `worker` forem necessários. O banco é a garantia: o evento ou a mensagem é gravado antes de qualquer envio à fila, e uma perda na fila é recuperada pelo `requeue_stale`.

### Variáveis novas

| Variável | Uso |
| --- | --- |
| `WHATSAPP_APP_SECRET` | Segredo do app da Meta, usado para validar `X-Hub-Signature-256`. Padrão de desenvolvimento: `dev-app-secret`. Obrigatória em produção. |
| `WHATSAPP_VERIFY_TOKEN` | Token do desafio de verificação do webhook (GET). Padrão de desenvolvimento: `dev-verify-token`. Obrigatória em produção. |
| `WHATSAPP_TOKEN_KEYS` | Chaves Fernet, separadas por vírgula, que cifram os tokens de acesso guardados no banco. A primeira cifra; todas decifram. Há uma chave de desenvolvimento embutida; a produção a recusa. |
| `WHATSAPP_FAKE_GRAPH` | `true` troca a Graph API da Meta por um cliente simulado (desenvolvimento e roteiro ponta a ponta). O Compose já define `true`. A produção recusa `true` e falha ao iniciar. |
| `WHATSAPP_WEBHOOK_RATE` | Limite do webhook por endereço. Padrão `600/minute`. |
| `REDIS_URL` | Também é o corretor do Celery (`CELERY_BROKER_URL`). |

Em produção, `config.settings.production` falha ao iniciar se `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` ou `WHATSAPP_TOKEN_KEYS` estiverem ausentes, se `WHATSAPP_TOKEN_KEYS` contiver a chave de desenvolvimento ou se `WHATSAPP_FAKE_GRAPH=true`.

### Gerar e rotacionar a chave Fernet

Gerar uma chave:

```powershell
docker compose run --rm --no-deps backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Rotação, sem reconectar os restaurantes:

1. Gere uma chave nova e coloque-a **na frente** da lista: `WHATSAPP_TOKEN_KEYS=<nova>,<antiga>`. Reinicie backend, worker e beat. Tokens novos passam a ser cifrados com a nova chave, e os antigos continuam legíveis.
2. Para migrar os tokens já gravados, reconecte cada restaurante com `connect_whatsapp` (o token é cifrado de novo com a primeira chave).
3. Quando nenhum token depender da chave antiga, remova-a da lista e reinicie os serviços.

Perder uma chave que ainda cifra tokens torna esses tokens ilegíveis; o restaurante precisa ser reconectado. Nunca guarde as chaves no repositório.

### Conectar e desconectar um número

A conexão é manual e assistida (DP-028). O token de acesso vem da variável de ambiente `WHATSAPP_ACCESS_TOKEN` ou da entrada padrão, para não ficar no histórico do terminal:

```powershell
# token pela entrada padrão (preferível: não fica no histórico do terminal)
"<token>" | docker compose exec -T backend python manage.py connect_whatsapp --restaurant meu-restaurante --phone-number-id <ID> --waba-id <ID> --display-phone "+55 11 3000-0000" --token-stdin

# ou pela variável de ambiente, definida antes sem o valor na linha do comando (por exemplo, lida de um arquivo protegido ou de um gerenciador de segredos)
docker compose exec -T -e WHATSAPP_ACCESS_TOKEN backend python manage.py connect_whatsapp --restaurant meu-restaurante --phone-number-id <ID do número> --waba-id <ID da conta> --display-phone "+55 11 3000-0000"

docker compose exec backend python manage.py disconnect_whatsapp --restaurant meu-restaurante
```

- O comando verifica o número na Graph API (com `WHATSAPP_FAKE_GRAPH=true`, a verificação é simulada), grava o token cifrado e deixa a conexão em **Conectando**. Um número já vinculado a outro restaurante é recusado.
- A conexão só vira **Ativa** quando chega a primeira mensagem recebida naquele número. Enquanto isso, nada é enviado, mas toda mensagem recebida é gravada.
- Uma conexão **Com falha** (credencial recusada pela Meta) só volta a funcionar com uma nova execução de `connect_whatsapp` (reconexão): ela passa a Conectando e, na próxima mensagem recebida, a Ativa. Mensagens recebidas durante a falha continuam gravadas.
- Desconectar mantém o vínculo do número e o histórico. O administrador também desconecta pela tela WhatsApp (`/whatsapp`).

### Configurar o webhook no app da Meta

1. No app da Meta, em WhatsApp, Configuração, Webhook, informe a URL pública `https://<domínio>/api/whatsapp/webhook/` (HTTPS obrigatório; em desenvolvimento use um túnel para `localhost:8000`).
2. Informe como token de verificação o valor de `WHATSAPP_VERIFY_TOKEN`. A Meta faz um GET com `hub.challenge`; o backend devolve o desafio quando o token confere e responde 403 caso contrário.
3. Assine o campo **messages**.
4. O segredo do app (Configurações do app, Básico) deve ser o valor de `WHATSAPP_APP_SECRET`: todo POST precisa trazer `X-Hub-Signature-256` válido, ou recebe 403 sem gravar nada.

### Roteiro de teste com a Meta real

Para quando o app da Meta e o número de teste existirem (ainda pendente):

1. Configure `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` e `WHATSAPP_TOKEN_KEYS` reais, com `WHATSAPP_FAKE_GRAPH` ausente ou `false`, e suba backend, worker e beat.
2. Configure o webhook como acima; a Meta deve aceitar a verificação.
3. Execute `connect_whatsapp` com o token do número de teste. A tela WhatsApp deve mostrar Conectando.
4. Cadastre a mensagem de boas-vindas na tela.
5. Envie uma mensagem de um celular cadastrado como destinatário de teste para o número. A conexão deve ficar Ativa, a mensagem aparecer na lista e a boas-vindas chegar ao celular.
6. Envie outra mensagem: a boas-vindas não deve se repetir. Confira em `docker compose logs worker` que não há erros.
7. Reenvie manualmente o mesmo evento (se possível pelo painel da Meta): a contagem de mensagens não deve mudar.
8. Registre o resultado (e o comportamento de mensagens fora da janela de 24h) no handoff.

Mensagens fora da janela de 24h ficam como "não enviada (fora da janela)": templates (DP-019) estão fora do escopo do E3.

## Conversas e atendimento humano (E4): tarefa de varredura e o que a equipe vê

### Tarefa `sweep_conversations`

O beat agenda `apps.whatsapp.tasks.sweep_conversations` a cada 60 segundos (entrada `whatsapp-sweep-conversations` em `config/settings/base.py`). Ela roda no worker, não precisa de configuração nova e é segura contra execuções simultâneas, porque cada passo é um UPDATE condicional ao estado da conversa. Para cada conversa em atendimento humano (`human`), conta o tempo desde a última atividade humana (assumir, transferir ou responder):

- aos 30 minutos, alerta de nível 1 (visível para o responsável);
- aos 60 minutos, alerta de nível 2 (visível para toda a equipe);
- às 2 horas, devolução automática: a conversa volta para Automação ativa (aba Automáticas) e perde o responsável. Com a IA ligada, a mensagem seguinte do cliente é respondida pela automação; com a IA desligada, ela só volta para a fila quando o cliente escrever de novo.

Se o beat ou o worker estiverem parados, os alertas e a devolução ficam atrasados, mas nada se perde; a varredura seguinte aplica o que estiver vencido. Rode um único `beat` por ambiente. Para conferir: `docker compose logs beat worker --tail 50`.

### O que a equipe vê

- **Menu Conversas** (admin, gerente e atendente): caixa de entrada com abas "Aguardando atendimento" e "Em atendimento", contadores e alertas. A lista é atualizada por consulta periódica (sem websocket), de modo que uma mudança pode levar alguns segundos para aparecer.
- **Estados:** Automação ativa, Aguardando atendimento, Em atendimento e Concluída. Com a IA desligada, toda mensagem de cliente que chega a uma conversa em automação ou concluída vai para "Aguardando atendimento", com o motivo (por exemplo, mídia ou texto sem automação); com a IA ligada, ver a seção de respostas automáticas. Uma conversa concluída é reaberta por nova mensagem do cliente.
- **Ações:** assumir, responder, concluir e devolver à automação. Admin e gerente também transferem para si e concluem ou devolvem a conversa de outra pessoa. Quem perde uma corrida (duas pessoas assumindo ao mesmo tempo) vê a mensagem "outra pessoa já assumiu"; nenhuma resposta é perdida.
- **Janela de 24 h:** a resposta pelo painel só sai em até 24 h da última mensagem do cliente; fora disso o painel avisa e só permite responder depois de uma nova mensagem.
- **Histórico:** cada mudança de estado registra quem fez e quando (assumiu, transferiu, concluiu, devolveu, devolução automática).
- **Privacidade:** o conteúdo das mensagens não vai para logs nem para a auditoria; só o tipo do evento e os ids.

## Respostas automáticas da IA (E5)

### Como funciona

Quando a IA está ligada para o restaurante, cada mensagem de cliente numa conversa em Automação ativa é respondida pelo assistente. A resposta é montada pelo `worker` (Celery) com a Messages API da Anthropic: o contexto é a base publicada em Configuração (cardápio, horários, regras de reserva e base de conhecimento) mais as últimas mensagens das últimas 24 h. O assistente só usa o que está publicado; sem resposta na base, ele encaminha para um funcionário. Reservas não são feitas pela IA (E6): o pedido vai para a fila com o motivo "Pedido de reserva".

### Variáveis (`.env`)

- `ANTHROPIC_API_KEY`: chave da Anthropic. Nunca versione. Sem chave (e sem `ASSISTANT_FAKE`), o interruptor fica indisponível e mostra "Respostas automáticas indisponíveis neste servidor."
- `ASSISTANT_MODEL`: modelo usado (padrão `claude-opus-5-5`; trocável sem mudar o código).
- `ASSISTANT_FAKE`: `true` troca a Anthropic e o Whisper por simulações. O `compose.yaml` já define `true` em `backend`, `worker` e `transcriber` para o desenvolvimento local (como `WHATSAPP_FAKE_GRAPH`), então o roteiro ponta a ponta roda sem chave e sem carregar o modelo de voz. `config.settings.production` recusa `ASSISTANT_FAKE=true`.
- `WHISPER_MODEL`: modelo de transcrição (padrão `small`). É baixado na construção da imagem do `transcriber` (argumento de build `WHISPER_MODEL` no `compose.yaml`), não em tempo de execução.

### Como ligar a IA

1. Publique em Configuração o que o assistente pode usar: horários, cardápio, base de conhecimento e, se houver, regras de reserva.
2. Na tela WhatsApp, o administrador liga "Respostas automáticas (IA)". O gerente e o atendente não alteram o interruptor (403). Ligar e desligar fica na auditoria.
3. Antes de ligar com uma base real, rode a avaliação (abaixo).

Para desligar, use o mesmo interruptor: as conversas passam a seguir o fluxo do E4 (tudo vai para "Aguardando atendimento").

### Serviço `transcriber`

Áudios são transcritos no nosso servidor com Whisper (modelo pequeno, CPU, português); o áudio não sai da plataforma e é apagado logo após a transcrição, ficando só o texto. O serviço `transcriber` do `compose.yaml` é um `worker` Celery dedicado à fila `transcription` (`celery -A config worker -Q transcription -c 1`), com a mesma imagem do backend e o modelo embutido. O `worker` comum não consome essa fila: se o `transcriber` estiver parado, os áudios ficam esperando e a conversa só avança quando ele voltar. Áudio acima de 2 minutos, falha de download ou transcrição vazia envia o aviso "Áudio sem transcrição" e encaminha a conversa.

### Custo e limite de uso

Cada resposta é uma chamada paga à Anthropic (estimativa de cerca de US$ 10 por mês no piloto). O cache de prompt reduz o custo da parte estável. Limite provisório (até a DP-017): no máximo 20 respostas automáticas por conversa na última hora; a 21ª encaminha com o motivo "Limite de respostas automáticas". Cada execução fica em `AssistantRun` (resultado, ferramentas, modelo, tokens e id da requisição, sem conteúdo de mensagens), o que permite consultar o consumo por restaurante.

### Comando de avaliação

```powershell
docker compose exec -e ASSISTANT_FAKE=false -e ANTHROPIC_API_KEY=<chave> backend python manage.py run_assistant_scenarios
docker compose exec -e ASSISTANT_FAKE=false -e ANTHROPIC_API_KEY=<chave> backend python manage.py run_assistant_scenarios --only pede_atendente
```

Substitua `<chave>` pela sua chave só na linha de comando; nunca a grave em arquivos versionados. Cada execução completa faz várias chamadas pagas à Anthropic e gera custo. O `compose.yaml` define `ASSISTANT_FAKE` como `true` por padrão (variável do ambiente do host pode sobrescrever) e repassa `ANTHROPIC_API_KEY` quando existir; os `-e` acima valem só para esse comando.

O comando chama a API real da Anthropic e **gera custo** (ele avisa na primeira linha). Recusa rodar sem `ANTHROPIC_API_KEY` ou com `ASSISTANT_FAKE` ligado, e por isso o comando acima passa os dois valores. Ele cria um restaurante de exemplo (cardápio, horários com um feriado fechado, base de conhecimento) numa transação que é revertida ao final: nada fica no banco. Imprime uma linha por cenário (`OK` ou `FALHOU` com o motivo, sem o texto da resposta), o total, e sai com código 1 se algum cenário falhar. Cobre, entre outros, preço fora do cardápio, desconto, preço publicado, horário de feriado e de amanhã, endereço, pedido de atendente, reclamação, pedido de reserva, tentativa de injeção de instruções, dados de outros clientes e assunto fora do restaurante. Os testes automatizados usam um cliente falso e nunca chamam a API.

### O que a equipe vê

- Na conversa, as respostas automáticas aparecem como mensagens do assistente (sem funcionário responsável), com o mesmo status de envio das demais.
- Áudios mostram a transcrição abaixo do rótulo "Áudio".
- Quando o assistente encaminha, a conversa vai para "Aguardando atendimento" com o motivo (por exemplo, "Cliente pediu atendente", "Pedido de reserva", "Reclamação ou situação sensível", "Sem resposta na base", "Outro assunto", "Áudio sem transcrição", "Limite de respostas automáticas" ou "Falha na resposta automática"), e o cliente recebe um aviso fixo em português; o texto do aviso não é escrito pelo modelo.
- Imagem, documento, localização e figurinha seguem para a fila com o motivo por tipo e um aviso fixo ao cliente; a IA não interpreta o conteúdo.
- Depois que um funcionário assume a conversa, a IA não responde mais; ao devolver à automação, ela volta a responder.
- **Privacidade:** o conteúdo das mensagens não vai para logs nem para a auditoria. Para a Anthropic vão apenas o texto das últimas mensagens (últimas 24 h, com transcrições) e o nome do perfil do WhatsApp; nunca o telefone, o `wa_id` ou dados de outros clientes.

### Boas-vindas e respostas automáticas

Com as respostas automáticas ligadas, a apresentação da IA substitui a mensagem de boas-vindas (ela não é enviada nesse caso); a tela avisa isso. Se a conexão do WhatsApp estiver desconectada ou com falha, a IA fica inativa e vale o comportamento da E4 (fila e boas-vindas), mesmo com o interruptor ligado.

## Reservas no painel (E6, parte 1)

### Como a equipe lança e corrige reservas

O menu **Reservas** está disponível para administrador, gerente e atendente. Tem três visões: **Dia** (lista agrupada por turno, com "pessoas / capacidade"), **Pendentes** (todas as datas) e **Calendário** do mês (total de pessoas confirmadas e de pendentes por dia; clicar abre o dia).

- **Lançar:** botão de nova reserva. Ao escolher a data, os horários permitidos aparecem como opções. Nome (até 120 caracteres), telefone (de 10 a 13 dígitos), data, horário, pessoas (1 a 100) e observação (até 500). De 1 a 8 pessoas confirma direto; 9 ou 10 confirma com o selo "Grupo grande"; acima de 10 não confirma sozinha. O formulário avisa quando o mesmo telefone já tem reserva no dia (duplicidade é permitida).
- **Quando não cabe:** a tela lista o motivo em português (por exemplo, "Não há mais vagas neste turno: passaria da capacidade em 4 pessoas."). O atendente segue as regras. Administrador e gerente veem "Confirmar mesmo assim" (força): a reserva fica com o selo "Forçada" e o histórico registra quem forçou. Não se força restaurante sem regras publicadas, horário em que o restaurante não abre nem data e horário que já passaram. Se o problema é só o limite de reservas do horário, a capacidade do turno ou o grupo grande, há também "Registrar como pendente" (pendente não ocupa vaga). Horários com menos de 1 hora de antecedência não aparecem na lista de horários.
- **Aprovar ou recusar (administrador e gerente):** o pedido pendente não ocupa vaga. Aprovar revalida tudo na hora; se não couber, o pedido continua pendente e a tela mostra as violações (com opção de forçar). Pendente com data ou horário que já passou não pode ser aprovado, só recusado ou cancelado. Qualquer perfil cancela.
- **Alterar:** data, horário, pessoas, nome, telefone e observação. As regras só são conferidas se mudar data, horário ou pessoas; se não couber, a reserva original continua intacta. Levar um grupo para mais de 10 pessoas oferece "Transformar em pedido pendente", que libera a vaga.
- **Concluir:** a partir do dia da reserva. Cancelada, recusada e concluída são finais; para voltar atrás, crie uma reserva nova.
- **Corrigir uma encerrada:** uma reserva "Encerrada sem comparecimento" pode ser marcada como "Concluída" até o fim do mesmo dia, se o cliente chegou e ninguém registrou.
- **Atenção (casos limite):** corrigir "Encerrada sem comparecimento" para "Concluída" **não confere a capacidade** do turno; se estourar, a tela do dia mostra o selo de turno acima da capacidade. Pedido pendente cuja data já passou continua na lista até alguém recusar ou cancelar (nada o encerra sozinho). Numa reserva cujo horário já passou não dá para alterar o número de pessoas (a alteração é conferida contra as regras e o horário passado é recusado).
- **Histórico:** a reserva aberta mostra quem fez o quê e quando. O histórico e a auditoria nunca guardam nome, telefone ou observação; de data, horário e pessoas guardam o valor antigo e o novo. O telefone aparece inteiro só na reserva aberta.

### O que significam os selos e estados

- **Estados:** Pendente de aprovação, Confirmada, Presença confirmada e Presença não confirmada (esses dois só serão usados na parte 3), Cancelada, Recusada, Concluída e Encerrada sem comparecimento. Ocupam vaga: confirmada, presença confirmada, presença não confirmada e concluída.
- **Forçada:** confirmada fora das regras por administrador ou gerente.
- **Grupo grande:** confirmada com 9 ou 10 pessoas; o alerta fica até alguém marcar "Visto" (vale para todos).
- **Pendente há mais de 30 min:** passaram 30 minutos sem decisão, contados só com o restaurante aberto.
- **Data já passou:** pendente cujo horário já passou.
- **Fora das regras atuais:** a configuração mudou depois da reserva e ela hoje não caberia (restaurante fechado, fora da janela ou fora da grade). Nada muda sozinho: a equipe avisa o cliente, altera ou cancela.
- **Turno acima da capacidade:** o contador do turno fica destacado.

### Tarefa periódica `reservations.sweep`

O beat agenda `reservations.sweep` a cada 60 segundos (entrada `reservations-sweep` em `config/settings/base.py`). Ela roda no worker e faz duas coisas, com UPDATE condicional ao estado (seguro contra execuções simultâneas):

- passa para "Encerrada sem comparecimento" as reservas confirmadas ou de presença cujo horário mais `late_tolerance_minutes` (vazio vale 0) já passou, liberando a vaga sem marcar falta;
- marca o alerta "Pendente há mais de 30 min" nos pedidos pendentes. Pendentes nunca expiram sozinhos.

Se o beat ou o worker estiverem parados, o efeito atrasa, mas a varredura seguinte aplica o que estiver vencido. Para conferir: `docker compose logs beat worker --tail 50`. O contador do menu e a tela do dia são atualizados por consulta periódica (cerca de 10 s), sem websocket.

### Limites desta parte

Não há WhatsApp, IA nem lembrete: a IA continua só informativa e encaminha pedidos de reserva para a fila ("Pedido de reserva"). Avisos ao responsável por WhatsApp (RF-RES-010) dependem dos modelos da Meta (DP-019).

# Integração WhatsApp (E3) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ligar o número de WhatsApp de cada restaurante ao sistema. O sistema recebe mensagens pelo webhook da Meta sem perder nem duplicar nada, envia com novas tentativas e status, manda a boas-vindas na primeira conversa e mostra ao restaurante o estado da conexão e as últimas mensagens.

**Architecture:**
- Um novo app Django `apps.whatsapp` reúne quatro partes:
  - o modelo de conexão, com token criptografado;
  - clientes, conversas e mensagens;
  - eventos de webhook com chave única;
  - um cliente isolado da Graph API.
- O webhook grava cada evento no Postgres e só depois enfileira o processamento no Celery (broker Redis), com `transaction.on_commit`. Tarefas periódicas reenfileiram o que ficou parado.
- Envios seguem o padrão *outbox*: grava a `Message` pendente e envia na fila.
- No frontend, uma tela "WhatsApp" e um item no checklist.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, Celery 5 + Redis, `cryptography` (MultiFernet), `httpx`, React 19 + TypeScript + Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-05-integracao-whatsapp-design.md` (PRD v1.4: RF-WA-001 a 010, parte de RF-WA-011, RF-CUST-001, RNF-SEC-005 a 008, RNF-REL-001 a 003, Anexo B).

## Global Constraints

- **Tenant no webhook:** vem só do `phone_number_id` vinculado no banco. Nas APIs do painel, vem sempre de `request.user`. Recurso de outro tenant retorna 404; perfil sem permissão retorna 403, no padrão do E1.
- **Assinatura antes de tudo:** todo POST do webhook valida `X-Hub-Signature-256` (HMAC-SHA256 do corpo bruto com `WHATSAPP_APP_SECRET`) antes de qualquer gravação. Inválida ou ausente: 403, nada gravado.
- **Gravar antes de responder:** o evento é gravado com chave única **antes** de o webhook responder 200. Um evento repetido não é processado de novo.
- **Segredos fora dos logs:** tokens, segredos e conteúdo de mensagens nunca vão para logs, respostas de API ou auditoria. Números de telefone em logs aparecem mascarados.
- **Token criptografado:** com MultiFernet, usando chaves de `WHATSAPP_TOKEN_KEYS` (lista separada por vírgula; a primeira cifra, todas decifram). Nunca derivar da `SECRET_KEY`.
- **Envio só com conexão Ativa:** nada é enviado enquanto o estado não for `active`, e nada é enviado fora da janela de 24h desde a última mensagem recebida do cliente naquela conversa. O E3 não envia mensagem iniciada pelo restaurante.
- **Recebimento nunca para:** mensagens recebidas são gravadas em qualquer estado da conexão, inclusive `connecting`, `failed` e `disconnected`.
- **Boas-vindas:** sai uma única vez por cliente, na primeira mensagem dele. Exige `welcome_message` não vazio no momento dessa primeira mensagem; sem texto, nada é enviado e não há envio retroativo.
- **Permissões da tela WhatsApp:** admin e gerente veem; só o admin edita o nome e a boas-vindas e desconecta; o atendente recebe 403 em tudo.
- **Desconectar** mantém o vínculo do número e o histórico.
- **Estados da conexão** (valores no banco): `connecting`, `active`, `failed`, `disconnected`. "Não conectado" significa que o restaurante não tem conexão (a API devolve `"not_connected"`).
- **Instantes e textos:** instantes em UTC, exibidos no fuso do restaurante. Textos de interface em português do Brasil. Nenhum requisito PROPOSTO do PRD é ativado (templates, RF-WA-015).

## Review Focus

- **Lote repetido:** um POST da Meta com duas mensagens, entregue duas vezes, gera exatamente duas `Message`. Coberto na Task 4 (`test_redelivered_batch_creates_each_message_once`).
- **Status fora de ordem:** um status `read` que chega antes de `delivered` deixa a mensagem em `read`; o `delivered` atrasado não a faz regredir. Coberto na Task 5 (`test_status_never_moves_backwards`).
- **Duas primeiras mensagens quase simultâneas** do mesmo cliente novo geram uma única boas-vindas. Coberto na Task 5 (`test_single_welcome_even_when_two_first_messages_race`, garantido por constraint).
- **Token revogado no meio de um lote:** um erro de credencial com várias mensagens pendentes marca a conexão `failed` uma única vez, envia um único e-mail por transição e deixa as mensagens pendentes, não falhas. Coberto na Task 3 (`test_credential_error_fails_connection_once_and_keeps_pending`).
- **Corpo inválido:** um corpo acima de 1 MB, JSON inválido ou assinatura de outro segredo não grava nada e não quebra com 500. Coberto na Task 4 (`test_rejects_oversized_or_malformed_body`).

---

## Estrutura de arquivos

```
backend/config/celery.py, config/__init__.py     # app Celery
backend/apps/whatsapp/
  apps.py, __init__.py, admin.py (vazio)
  models.py               # WhatsAppConnection, Customer, Conversation, Message, WebhookEvent
  crypto.py               # encrypt_token / decrypt_token
  graph.py                # GraphClient, GraphError, classify_error, FakeGraphClient, get_graph_client
  services/connection.py  # connect, mark_active, mark_failed, disconnect
  services/outbound.py    # queue_text, send logic
  services/inbound.py     # split_payload, process_event
  tasks.py                # send_message, process_webhook_event, requeue_stale
  api/webhook.py, api/panel.py, api/urls.py
  management/commands/connect_whatsapp.py, disconnect_whatsapp.py
  tests/...
frontend/src/pages/WhatsAppPage.tsx (+ __tests__)
```

---

### Task 1: Base do Celery, modelos e criptografia do token

**Files:**
- Modify: `backend/pyproject.toml` (deps `"celery[redis]>=5.4,<6.0"`, `"cryptography>=44,<47"`, `"httpx>=0.27,<1.0"`), `backend/config/__init__.py`, `backend/config/settings/base.py`, `backend/config/settings/test.py`, `backend/config/settings/production.py`
- Create: `backend/config/celery.py`, `backend/apps/whatsapp/{__init__,apps,models,crypto}.py`, migration `whatsapp/0001_initial.py`
- Test: `backend/apps/whatsapp/tests/{__init__,conftest}.py`, `tests/test_models.py`, `tests/test_crypto.py`, `backend/config/tests/test_production_settings.py` (se já existir um teste de produção, estendê-lo)

**Interfaces:**
- Produces:
  - Settings:
    - `WHATSAPP_APP_SECRET` (padrão em dev `"dev-app-secret"`);
    - `WHATSAPP_VERIFY_TOKEN` (padrão em dev `"dev-verify-token"`);
    - `WHATSAPP_TOKEN_KEYS: list[str]` (dev: uma chave Fernet fixa só de desenvolvimento);
    - `WHATSAPP_GRAPH_BASE = "https://graph.facebook.com"`, `WHATSAPP_GRAPH_VERSION = "v21.0"`;
    - `WHATSAPP_FAKE_GRAPH: bool` (padrão falso);
    - `CELERY_BROKER_URL` (de `REDIS_URL`), `CELERY_TASK_ACKS_LATE = True`, `CELERY_BEAT_SCHEDULE` (preenchido na Task 5).
  - Em `test.py`: `CELERY_TASK_ALWAYS_EAGER = True` e `CELERY_TASK_EAGER_PROPAGATES = False`.
  - Em `production.py`: `ImproperlyConfigured` quando faltar `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` ou `WHATSAPP_TOKEN_KEYS`, quando a chave for a de desenvolvimento, ou quando `WHATSAPP_FAKE_GRAPH` for verdadeiro.
  - `apps.whatsapp.crypto`:
    - `encrypt_token(token: str) -> str`;
    - `decrypt_token(value: str) -> str` (levanta `ValueError("Token inválido ou chave ausente.")`).
  - Modelos, todos com `TenantScopedQuerySet.as_manager()` e FK `restaurant`:
    - `WhatsAppConnection`:
      - `restaurant` OneToOne;
      - `phone_number_id` `CharField(64, unique)`;
      - `waba_id` `CharField(64)`;
      - `display_phone` `CharField(32)`;
      - `token_encrypted` `TextField`;
      - `status` choices `connecting/active/failed/disconnected`;
      - `failure_reason` `CharField(200, blank)`;
      - `assistant_name` `CharField(60, blank)`;
      - `welcome_message` `TextField(blank, max_length=1000)`;
      - `activated_at`, `updated_at`.
      - Métodos: `set_token(token)` e `get_token() -> str`.
    - `Customer`:
      - `wa_id` `CharField(32)`;
      - `profile_name` `CharField(120, blank)`;
      - `created_at`;
      - `UniqueConstraint(restaurant, wa_id)`.
    - `Conversation`:
      - `customer` FK;
      - `status` choices só com `automation` ("Automação ativa") por enquanto;
      - `created_at`, `last_inbound_at` (nulo).
    - `Message`:
      - `conversation` FK;
      - `direction` `inbound/outbound`;
      - `kind` `text/audio/image/document/location/sticker/other`;
      - `text` `TextField(blank)`;
      - `media_id` `CharField(128, blank)`;
      - `provider_message_id` `CharField(128, null, unique)`;
      - `status` `received/pending/sent/delivered/read/failed/not_sent_window`;
      - `failure_reason` `CharField(200, blank)`;
      - `is_welcome` `bool`;
      - `attempts` `PositiveSmallIntegerField(default=0)`;
      - `created_at`, `sent_at` (nulo).
      - `UniqueConstraint(fields=["conversation"], condition=Q(is_welcome=True), name="whatsapp_single_welcome_per_conversation")`.
    - `WebhookEvent`:
      - `event_key` `CharField(255, unique)`;
      - `restaurant` FK nulo;
      - `phone_number_id` `CharField(64)`;
      - `payload` `JSONField`;
      - `status` `received/processed/failed/ignored`;
      - `attempts`, `last_error` `CharField(300, blank)`;
      - `received_at`, `processed_at` (nulo).
  - Conversa do E3: uma por cliente. Usar `Conversation.objects.get_or_create(restaurant=..., customer=...)` com a conversa mais recente; o E4 pode mudar isso.
  - INSTALLED_APPS ganha `"apps.whatsapp.apps.WhatsAppConfig"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_crypto.py`:
    - `test_token_round_trip_and_ciphertext_hides_token`: `encrypt_token("EAAG-secret")` não contém `"EAAG"`, e `decrypt_token` devolve o original.
    - `test_rotation_old_key_still_decrypts`: cifra com a chave A; com `WHATSAPP_TOKEN_KEYS=[B, A]` ainda decifra.
    - `test_wrong_key_raises_value_error`.
  - `test_models.py`:
    - `test_phone_number_id_unique_across_restaurants` (IntegrityError);
    - `test_one_connection_per_restaurant`;
    - `test_customer_unique_per_restaurant_but_same_wa_id_allowed_in_other_restaurant`;
    - `test_single_welcome_constraint` (segunda `Message` com `is_welcome=True` na mesma conversa levanta IntegrityError);
    - `test_provider_message_id_unique`.
  - `test_production_settings.py`: `test_production_requires_whatsapp_secrets` (sem `WHATSAPP_APP_SECRET` → ImproperlyConfigured) e `test_production_refuses_fake_graph`.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest apps/whatsapp -q` em `backend/`. Expected: FAIL (o app não existe).
- [ ] **Step 3: Implement.** Instalar as deps com `.venv/Scripts/python.exe -m pip install -e ".[dev]"`. Criar `config/celery.py` (`app = Celery("secretaria")`, `config_from_object("django.conf:settings", namespace="CELERY")`, `autodiscover_tasks()`) e importá-lo em `config/__init__.py`.
- [ ] **Step 4: Run** `pytest -q`, `ruff check .` e `python manage.py makemigrations --check --dry-run`. Expected: tudo PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): celery base, models and encrypted token storage`.

---

### Task 2: Cliente da Graph API, classificação de erros e comando de conexão

**Files:**
- Create: `apps/whatsapp/graph.py`, `apps/whatsapp/services/__init__.py`, `services/connection.py`, `management/__init__.py`, `management/commands/{__init__,connect_whatsapp,disconnect_whatsapp}.py`
- Modify: `apps/audit/services.py` (allowlist ganha `"reason"` e `"reconnect"`)
- Test: `tests/test_graph.py`, `tests/test_connect_command.py`

**Interfaces:**
- Consumes: Task 1 (modelos, `set_token`/`get_token`).
- Produces:
  - `GraphError(Exception)`: atributos `kind: Literal["temporary","message","credential"]`, `code: int | None`, `detail: str` (sem token).
  - `classify_error(http_status: int, code: int | None) -> str`. É a tabela **provisória**, documentada em comentário e a revisar com a Meta real:
    - `temporary`: `http_status >= 500`, `http_status == 429`, códigos `1`, `2`, `4`, `80007`, `130429`, `131000`.
    - `credential`: código `190`, `10`, `200`–`299`, ou `http_status == 401`.
    - `message`: todo o resto. Na dúvida, falha da mensagem.
  - `class GraphClient`:
    - construtor `__init__(token: str, phone_number_id: str, *, http: httpx.Client | None = None)`;
    - `get_phone_number() -> dict` (GET `/{version}/{phone_number_id}`);
    - `send_text(to: str, body: str) -> str`: POST `/{version}/{phone_number_id}/messages` com `{"messaging_product":"whatsapp","to":to,"type":"text","text":{"body":body}}`; devolve `messages[0].id`.
    - Erros de rede (`httpx.TransportError`) viram `GraphError(kind="temporary")`.
  - `class FakeGraphClient`, com a mesma interface:
    - `get_phone_number()` devolve `{"id": phone_number_id}`;
    - `send_text` devolve `"wamid.fake-<uuid4>"`;
    - em módulo, a lista `FakeGraphClient.sent` registra `(to, body)`, para testes e e2e.
  - `get_graph_client(connection) -> GraphClient | FakeGraphClient`: devolve o fake quando `settings.WHATSAPP_FAKE_GRAPH`. Os testes fazem monkeypatch desta função.
  - `services.connection`:
    - `connect(*, restaurant, phone_number_id, waba_id, display_phone, token) -> tuple[WhatsAppConnection, bool]`, em que o bool indica reconexão. Verifica com `get_phone_number()` antes de salvar; levanta `GraphError` sem salvar nada; grava o estado `connecting`, limpa `failure_reason` e audita `whatsapp.connected` com `{"reconnect": bool}` (ator `None`).
    - `mark_active(connection) -> bool`: só de `connecting`/`failed` → `active`. Define `activated_at` e devolve se mudou.
    - `mark_failed(connection, reason: str) -> bool`: só de `active`/`connecting` → `failed`. Devolve se mudou. Quando muda, audita `whatsapp.connection_failed` `{"reason"}` e manda um e-mail por `send_mail` a cada admin ativo do restaurante, com assunto `"WhatsApp do restaurante com falha"` e um corpo sem token que orienta a pedir a reconexão.
    - `disconnect(connection, actor) -> None`: estado `disconnected`, audita `whatsapp.disconnected`.
  - Comando `connect_whatsapp`:
    - argumentos `--restaurant <slug> --phone-number-id --waba-id --display-phone`;
    - o token vem de `WHATSAPP_ACCESS_TOKEN` no ambiente, ou da entrada padrão com `--token-stdin`;
    - `CommandError` com `"Token ou número inválido na Meta: <detail>"` quando há `GraphError`, e quando o slug ou o token faltam;
    - no sucesso, imprime `"Conexão salva como Conectando. Envie uma mensagem de qualquer celular para <display_phone> para ativar."`.
  - Comando `disconnect_whatsapp --restaurant <slug>`.

- [ ] **Step 1: Write the failing tests** (com `httpx.MockTransport`):
  - `test_send_text_returns_wamid_and_posts_expected_body`.
  - `test_classify_error_table`, parametrizado:
    - `(500,None)→temporary`, `(429,None)→temporary`, `(400,130429)→temporary`;
    - `(401,190)→credential`, `(403,10)→credential`, `(400,200)→credential`;
    - `(400,131026)→message`, `(400,None)→message`.
  - `test_transport_error_is_temporary`.
  - `test_token_never_in_error_detail`: a resposta de erro ecoa o token, e `str(GraphError)` não o contém.
  - `test_connect_command_saves_connecting_and_encrypts_token`: o token fica salvo cifrado e o evento de auditoria é gravado.
  - `test_connect_command_invalid_token_saves_nothing`.
  - `test_reconnect_keeps_history_and_sets_connecting`: a conexão existente e as mensagens permanecem.
  - `test_phone_number_id_of_other_restaurant_rejected`: `CommandError`, nada muda.
  - `test_mark_failed_sends_one_email_per_transition`: duas chamadas geram 1 e-mail em `mail.outbox`.
  - `test_disconnect_command`.
- [ ] **Step 2: Run** `pytest apps/whatsapp -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` e `ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): graph client, error classification and connect command`.

---

### Task 3: Envio com outbox, novas tentativas e janela de 24h

**Files:**
- Create: `services/outbound.py`, `tasks.py`
- Test: `tests/test_outbound.py`

**Interfaces:**
- Consumes: Task 1 (modelos) e Task 2 (`get_graph_client`, `GraphError`, `mark_failed`).
- Produces:
  - `WINDOW = timedelta(hours=24)`.
  - `queue_text(conversation, text: str, *, is_welcome: bool = False) -> Message`: cria a `Message` de saída com `status="pending"` e agenda `send_message.delay(message.id)` com `transaction.on_commit`.
  - Task Celery `send_message(message_id: int)`, `bind=True`, `max_retries=6`, backoff exponencial começando em 10 s, com jitter. Lógica, sob `select_for_update` da mensagem:
    1. Se o estado não for `pending`, sai. É idempotente.
    2. Se a conexão não estiver `active`, sai e deixa a mensagem `pending`.
    3. Se `conversation.last_inbound_at` for nulo ou mais antigo que `WINDOW`, grava `not_sent_window` e sai.
    4. Envia: no sucesso, grava `sent`, `provider_message_id` e `sent_at`. Se o envio der certo mas gravar falhar, a mensagem segue `pending`; aceitar esse risco de duplicata e registrar a decisão em comentário.
    5. Com `GraphError` `temporary`: incrementa `attempts` e faz retry. Esgotadas as tentativas, grava `failed` com `failure_reason="Falha temporária persistente na Meta."`.
    6. Com `message`: grava `failed` e `failure_reason=detail[:200]`.
    7. Com `credential`: chama `mark_failed(connection, "Token inválido ou revogado na Meta.")` e mantém a mensagem `pending`.
  - `flush_pending(connection) -> int`: agenda `send_message` para cada mensagem `pending` do restaurante e devolve quantas agendou.

- [ ] **Step 1: Write the failing tests** (`get_graph_client` com monkeypatch para um fake que levanta o que cada teste precisar):
  - `test_send_success_marks_sent_with_wamid`.
  - `test_not_active_keeps_pending_and_does_not_call_graph`, parametrizado em `connecting`, `failed` e `disconnected`.
  - `test_outside_24h_window_marks_not_sent_window`: `last_inbound_at` há 25 h.
  - `test_temporary_error_retries_then_fails`: com eager, o retry é exercitado chamando a função de envio diretamente para simular as tentativas esgotadas. Afirmar `attempts` e o estado final `failed`.
  - `test_message_error_fails_only_that_message`: a conexão continua `active`.
  - `test_credential_error_fails_connection_once_and_keeps_pending`: três mensagens pendentes, todas com erro de credencial, resultam em conexão `failed`, um único e-mail e as três mensagens `pending`.
  - `test_flush_pending_sends_after_reactivation_only_inside_window`: uma pendente dentro da janela vai para `sent`; outra fora vai para `not_sent_window`.
  - `test_send_is_idempotent_for_already_sent_message`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): outbox sending with retries, 24h window and credential failure`.

---

### Task 4: Webhook — verificação, assinatura e gravação dos eventos

**Files:**
- Create: `api/__init__.py`, `api/webhook.py`, `api/urls.py`, `services/inbound.py` (só `split_payload` nesta task)
- Modify: `config/urls.py` (`path("api/whatsapp/", include("apps.whatsapp.api.urls"))`), `config/settings/base.py` (taxa `"whatsapp_webhook": os.environ.get("WHATSAPP_WEBHOOK_RATE", "600/minute")`)
- Test: `tests/test_webhook.py`, `tests/factories.py` (helper `signed_post(client, payload, secret=...)` e payloads de exemplo da Cloud API)

**Interfaces:**
- Consumes: Task 1 (`WebhookEvent`, `WhatsAppConnection`).
- Produces:
  - `GET /api/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=X&hub.challenge=Y`: devolve `Y` em texto puro (200) quando o token confere; caso contrário, 403.
  - `POST /api/whatsapp/webhook/` (`AllowAny`, sem CSRF, throttle por IP com o escopo `whatsapp_webhook`):
    - corpo acima de 1 MB → 413;
    - assinatura ausente ou inválida (comparação com `hmac.compare_digest`) → 403;
    - JSON inválido → 400;
    - nos três casos, nada é gravado.
  - `split_payload(payload: dict) -> list[dict]`: devolve um item por mensagem e um por status de `entry[].changes[].value`, no formato `{"event_key", "phone_number_id", "payload"}`:
    - mensagem: chave `"msg:<wamid>"`, com `payload = {"message": ..., "contact": <contato correspondente ou {}>}`;
    - status: chave `"status:<wamid>:<status>"`, com `payload = {"status": ...}`.
  - Para cada item, a view grava um `WebhookEvent` (resolvendo `restaurant` pelo `phone_number_id`) com `get_or_create` pela `event_key`, tudo em uma transação. Se o número for desconhecido: `status="ignored"`, `restaurant=None`, e o log registra só o `phone_number_id`. Para cada evento **criado** com restaurante, agenda `process_webhook_event.delay(event.id)` com `on_commit`; a task vem da Task 5. Nesta task, um stub vazio registrado em `tasks.py` basta, e a Task 5 o preenche. Responde 200 `{"received": n}`.

- [ ] **Step 1: Write the failing tests:**
  - `test_verify_challenge_ok_and_wrong_token_403`.
  - `test_valid_signature_persists_one_event_per_message_and_status`: um payload com 2 mensagens e 1 status gera 3 `WebhookEvent`.
  - `test_redelivered_batch_creates_each_message_once`: o mesmo corpo enviado duas vezes mantém 3 eventos, e o processamento só é agendado para os criados (contar as chamadas com um monkeypatch de `process_webhook_event.delay`).
  - `test_rejects_oversized_or_malformed_body`, parametrizado:
    - sem cabeçalho → 403;
    - assinado com outro segredo → 403;
    - JSON inválido e bem assinado → 400;
    - 1 MB + 1 byte → 413.

    Em todos os casos, `WebhookEvent.objects.count() == 0`.
  - `test_unknown_phone_number_is_ignored_not_error`: responde 200 e o evento fica com `status="ignored"`.
  - `test_events_resolved_to_right_restaurant`: dois restaurantes, cada número cai no seu.
  - `test_events_saved_for_disconnected_connection`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): signed webhook endpoint with deduplicated event storage`.

---

### Task 5: Processamento dos eventos, ativação, boas-vindas e reenfileiramento

**Files:**
- Modify: `services/inbound.py`, `tasks.py`, `config/settings/base.py` (`CELERY_BEAT_SCHEDULE`)
- Test: `tests/test_inbound.py`, `tests/test_requeue.py`

**Interfaces:**
- Consumes: Task 2 (`mark_active`), Task 3 (`queue_text`, `flush_pending`) e Task 4 (`WebhookEvent`, `split_payload`).
- Produces:
  - `KIND_MAP`: tipos da Cloud API → `Message.kind`. São eles `text`, `audio`, `voice→audio`, `image`, `document`, `location`, `sticker`; o resto vira `other`.
  - `process_event(event: WebhookEvent) -> None`, numa transação com `select_for_update` do evento. Se o evento já estiver `processed`, sai. Caso contrário:
    - **mensagem recebida:**
      1. `Customer` `get_or_create` por `(restaurant, wa_id)`, atualizando `profile_name` se vier.
      2. Conversa da Task 1.
      3. `Message` inbound com `status="received"`, texto ou `media_id`, e `provider_message_id=wamid`. Se a mensagem já existir pelo wamid, o evento é marcado `processed` sem criar outra.
      4. `conversation.last_inbound_at = timestamp` da Meta (UTC).
      5. Se a conexão estiver `connecting` ou `failed`, chama `mark_active`; se mudou, chama `flush_pending` e audita `whatsapp.activated`.
      6. Se o cliente foi criado agora e `welcome_message` não está vazio, chama `queue_text(conv, welcome_message, is_welcome=True)`. Um `IntegrityError` da constraint de boas-vindas única é capturado com savepoint e ignorado.
    - **status:** acha a `Message` pelo wamid. Se não existir, marca `processed` e sai.
      - Avança só para frente na ordem `pending < sent < delivered < read`.
      - `failed` vale a partir de qualquer estado que não seja `read`, com `failure_reason` vindo de `errors[0].title`, cortado em 200.
    - No fim, `status="processed"` e `processed_at`.
  - Task `process_webhook_event(event_id)`: `max_retries=5`, backoff exponencial a partir de 5 s. A cada erro, incrementa `attempts` e grava `last_error` cortado em 300, sem conteúdo da mensagem. Esgotadas as tentativas, `status="failed"`.
  - Task `requeue_stale()`, a cada 60 s no beat:
    - reagenda `process_webhook_event` para eventos `received` com `received_at` há mais de 2 min;
    - reagenda `send_message` para mensagens `pending` de conexões `active` criadas há mais de 2 min.

- [ ] **Step 1: Write the failing tests:**
  - `test_inbound_text_creates_customer_conversation_message`.
  - `test_audio_and_image_saved_with_kind_and_media_id_without_download`.
  - `test_first_message_activates_connecting_connection_and_flushes_pending`.
  - `test_welcome_sent_once_on_first_message`: com o fake de graph, uma segunda mensagem do mesmo cliente não gera outra boas-vindas.
  - `test_no_welcome_without_text_and_no_retroactive_welcome`: o cliente escreve sem texto configurado e nada sai; o admin configura o texto, o mesmo cliente escreve de novo e nada sai.
  - `test_single_welcome_even_when_two_first_messages_race`: processa dois eventos `msg:` do mesmo cliente novo e afirma 1 boas-vindas. Com PostgreSQL, rodar com duas threads; fora dele, sequencial.
  - `test_status_updates_delivered_read_failed`.
  - `test_status_never_moves_backwards`: `read` e depois `delivered` mantém `read`.
  - `test_status_for_unknown_message_is_processed_quietly`.
  - `test_processing_failure_retries_then_marks_failed`.
  - `test_requeue_stale_picks_old_received_events_and_pending_messages`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`, `ruff check .` e `makemigrations --check`. Rodar também no PostgreSQL do Compose (comando em `docs/operations/local-development.md`). Expected: PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): event processing, activation, welcome message and stale requeue`.

---

### Task 6: API do painel

**Files:**
- Create: `api/panel.py`
- Modify: `api/urls.py`, `apps/configuration/api/status.py` (campo `whatsapp`)
- Test: `tests/test_panel_api.py`, `apps/configuration/tests/test_status.py`

**Interfaces:**
- Consumes: Tasks 1 a 5.
- Produces:

  | Rota | Permissão | Resposta |
  |---|---|---|
  | `GET /api/whatsapp/` | `CanViewConfiguration` | `{"status": "not_connected"\|"connecting"\|"active"\|"failed"\|"disconnected", "display_phone": str\|null, "failure_reason": str, "assistant_name": str, "welcome_message": str, "welcome_configured": bool}`; sem conexão: `not_connected`, valores vazios |
  | `PATCH /api/whatsapp/settings/` | `CanManageRestaurantSettings` | body `{assistant_name?, welcome_message?}` (nome até 60 caracteres, boas-vindas até 1000); 200 com o mesmo formato do GET; 404 sem conexão; audita `whatsapp.settings_updated` com `{"fields": [...]}` ordenado |
  | `POST /api/whatsapp/disconnect/` | `CanManageRestaurantSettings` | 200 com o formato do GET; 404 sem conexão; 400 `{"detail": "O WhatsApp já está desconectado."}` se já estiver |
  | `GET /api/whatsapp/messages/?page=N` | `CanViewConfiguration` | `{"results": [...], "next_page": int\|null}`, 30 por página, mais recentes primeiro |

  Cada item de `results` tem:
  - `id`, `direction`, `kind`, `text` (vazio para mídia), `is_welcome`;
  - `contact`: o `profile_name` ou o número mascarado, no formato `"+55 85 9....-1234"` (país, DDD, primeiro dígito, quatro pontos, quatro últimos dígitos);
  - `created_at` (ISO UTC);
  - `status` e `failure_reason`.

  O número mascarado vem de `mask_phone(wa_id: str) -> str` em `apps/whatsapp/services/__init__.py`. Ele é reutilizado nos logs.
  - `GET /api/config/status/` ganha `"whatsapp": <status da conexão ou "not_connected">`.

- [ ] **Step 1: Write the failing tests:**
  - `test_attendant_403_everywhere`: as quatro rotas, com `authorization.denied` registrado.
  - `test_manager_reads_but_cannot_edit_or_disconnect`.
  - `test_settings_update_audits_fields_and_validates_length`: com 61 caracteres no nome, responde 400 e nada muda.
  - `test_messages_paginated_newest_first_and_masked`.
  - `test_foreign_tenant_messages_not_visible`.
  - `test_token_never_in_any_response`: faz GET e PATCH e afirma que o JSON não contém o token em claro nem `token_encrypted`.
  - `test_disconnect_then_inbound_still_recorded`: desconecta pela API e processa um evento de mensagem; ela aparece em `messages/` e nada é enviado.
  - `test_status_includes_whatsapp`.
  - `test_mask_phone`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(whatsapp): panel API for connection status, settings and recent messages`.

---

### Task 7: Frontend — tela WhatsApp e checklist

**Files:**
- Create: `frontend/src/pages/WhatsAppPage.tsx`, `frontend/src/whatsapp/types.ts`
- Modify: `frontend/src/App.tsx` (rota `/whatsapp` para admin e gerente, e link "WhatsApp" na navegação para admin e gerente), `frontend/src/pages/SetupChecklist.tsx` (item "WhatsApp")
- Test: `frontend/src/pages/__tests__/WhatsAppPage.test.tsx`, `SetupChecklist.test.tsx`

**Interfaces:**
- Consumes: a API da Task 6. O padrão de página vem de `pages/ReservationRulesPage.tsx` e `config/useAreaActions.ts` (`run` para busy, erros e aviso). O `ApiError.errors` do client já traz mensagens aninhadas.
- Produces:
  - **Status** com rótulos pt-BR:
    - `not_connected` "Não conectado";
    - `connecting` "Conectando";
    - `active` "Ativo";
    - `failed` "Com falha";
    - `disconnected` "Desconectado".

    Em `failed`, mostrar `failure_reason` num `role="alert"` com "Peça à equipe da plataforma para reconectar o número." Em `not_connected`, `connecting` e `disconnected`, mostrar a orientação de pedir apoio à equipe.
  - **"Atendente virtual"**: campos "Nome da atendente" e "Mensagem de boas-vindas" com contador de 1000 caracteres. São editáveis só pelo admin; o gerente vê os campos desabilitados. O botão "Salvar" faz PATCH só com os campos alterados. Quando `welcome_configured` é falso, mostrar o aviso "Configure a mensagem de boas-vindas para que novos clientes a recebam."
  - **"Desconectar"**: só para o admin, com o estado `active`, `connecting` ou `failed`. A confirmação é inline: "Desconectar o WhatsApp? As mensagens continuam chegando, mas nada será enviado." O botão de confirmação é "Confirmar desconexão".
  - **"Últimas mensagens"**: lista com horário local (`toLocaleString("pt-BR")`), contato, seta ← recebida / → enviada, texto ou rótulo do tipo e status de entrega.
    - Rótulos de tipo: "Áudio recebido", "Imagem recebida", "Documento recebido", "Localização recebida", "Figurinha recebida", "Mensagem não suportada".
    - Rótulos de status: `pending` "Enviando", `sent` "Enviada", `delivered` "Entregue", `read` "Lida", `failed` "Falhou: <motivo>", `not_sent_window` "Não enviada (fora da janela de 24h)".
    - As boas-vindas levam o selo "Boas-vindas". O botão "Carregar mais" usa `next_page`.
  - **Checklist**: o item "WhatsApp" fica "Concluído" quando o status é `active`, "Com falha" quando é `failed` e "Pendente" no resto, com link para `/whatsapp`.

- [ ] **Step 1: Write the failing tests** (`mockApi` e `renderApp` de `test-utils.tsx`):
  - `admin edits welcome and PATCH sends only changed fields`.
  - `manager sees disabled fields and no Desconectar`.
  - `failed status shows alert with reason`.
  - `disconnect requires confirmation then POSTs`.
  - `messages list shows kinds, statuses, welcome badge and loads more`.
  - `attendant is blocked from /whatsapp` (tela "Acesso restrito", padrão do E1).
  - `checklist shows WhatsApp item states`.
- [ ] **Step 2: Run** `npm test` em `frontend/`. Expected: FAIL. Capturar a saída RED.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS, sem warnings.
- [ ] **Step 5: Commit** `feat(frontend): WhatsApp connection screen and checklist item`.

---

### Task 8: Compose, verificação integrada e documentação

**Files:**
- Modify: `compose.yaml` (serviços `worker`, com `celery -A config worker -l info`, e `beat`, com `celery -A config beat -l info`; mesmo build e env do backend, `depends_on` db e redis; o backend de dev com `WHATSAPP_FAKE_GRAPH=true`), `.env.example` (se existir), `scripts/e2e-walkthrough.sh`, `docs/operations/local-development.md`, `docs/architecture/adr-0001-stack-and-tenant-isolation.md`, `.github/workflows/ci.yml` (se precisar de variável nova), `docs/superpowers/handoffs/` (novo handoff)
- Test: o próprio roteiro ponta a ponta

**Interfaces:**
- Consumes: tudo o que veio antes.

- [ ] **Step 1: Estender o roteiro ponta a ponta**, sempre pelo proxy do Vite onde houver painel. O webhook é chamado direto no backend, assinado com o `WHATSAPP_APP_SECRET` de dev usando `openssl dgst -sha256 -hmac`.
  1. `docker compose exec backend python manage.py connect_whatsapp ...` para o restaurante Alfa, com `WHATSAPP_ACCESS_TOKEN=fake`. O GET do painel mostra `connecting`.
  2. O admin do Alfa configura a boas-vindas.
  3. Um POST assinado com uma mensagem de texto: o status vira `active`, a mensagem aparece em `messages/` e a boas-vindas aparece como enviada (o worker processa com o fake).
  4. O mesmo POST de novo não aumenta a contagem de mensagens.
  5. Um POST com assinatura errada responde 403.
  6. O gerente lê (200) e recebe 403 no PATCH.
  7. O admin do Beta vê `not_connected` e lista vazia.
- [ ] **Step 2: Run** `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh`. Expected: `RESULT: 0 failure(s)`. Use espera com tentativas (até cerca de 20 s) nas checagens que dependem do worker.
- [ ] **Step 3: Run as checagens do CI** no container com PostgreSQL novo. Expected:
  - `makemigrations --check` limpo;
  - pytest todo PASS;
  - ruff e pip-audit limpos.

  Rodar também `npm test` e `npm run build`.
- [ ] **Step 4: Documentar:**
  - **Guia de operação:**
    - o worker e o beat;
    - as variáveis novas: como gerar uma chave Fernet e como rotacionar;
    - os comandos `connect_whatsapp` e `disconnect_whatsapp`, com o token via ambiente ou entrada padrão;
    - como configurar o webhook no app da Meta: URL `/api/whatsapp/webhook/`, token de verificação, assinatura do campo `messages`;
    - o roteiro de teste com a Meta real, para quando o número de teste existir.
  - **ADR:** Celery com o banco como garantia, outbox, token cifrado com MultiFernet, tabela provisória de erros e verificação da conexão pela primeira mensagem recebida.
  - **Handoff** com o estado do trabalho.
- [ ] **Step 5: Commit** `docs: E3 operations guide, walkthrough and handoff`.

---

## Self-review

- **Cobertura da spec:**
  - Conexão manual com verificação pela Graph API e ativação pela primeira mensagem: Tasks 2 e 5.
  - Token cifrado com rotação: Task 1.
  - Estados da conexão: Tasks 1 e 2.
  - Desconectar mantendo o vínculo e o histórico: Tasks 2 e 6.
  - Webhook com verificação, assinatura, limite de tamanho, rate limit, deduplicação e número desconhecido: Task 4.
  - Processamento assíncrono com retry, fila de falhas e reenfileiramento: Tasks 3 e 5.
  - Tipos de mídia sem download: Task 5.
  - Envio com outbox, janela de 24h, pendentes enviados na reativação e "não enviada (fora da janela)": Task 3.
  - Erro de credencial com alerta no painel e e-mail: Tasks 2, 3 e 7.
  - Boas-vindas única, sem envio retroativo: Task 5.
  - Clientes, conversas e mensagens com escopo de tenant: Tasks 1 e 5.
  - Tela WhatsApp e checklist: Tasks 6 e 7.
  - Auditoria: Tasks 2 e 6.
  - Infraestrutura, configuração que falha fechada e documentação: Tasks 1 e 8.
- **Fora do escopo, sem tarefa:**
  - templates e mensagens fora da janela;
  - responder pelo painel;
  - IA e transcrição;
  - foto e mensagem de encerramento;
  - Embedded Signup;
  - alerta de webhook sem eventos;
  - download de mídia;
  - política de retenção.
- **Decisões do plano que a spec deixou ao builder:**
  - Uma conversa por cliente no E3.
  - Eventos de status com chave `status:<wamid>:<status>`.
  - MultiFernet com `WHATSAPP_TOKEN_KEYS`.
  - Retries: 6 no envio, a partir de 10 s; 5 no processamento, a partir de 5 s.
  - Reenfileiramento a cada 60 s para itens com mais de 2 min.
  - Página de 30 mensagens.
  - Token via variável de ambiente ou entrada padrão.
  - `FakeGraphClient` para desenvolvimento e e2e, recusado em produção.
  - Números mascarados no painel e nos logs.
  - Corpo do webhook limitado a 1 MB.
  - Taxa do webhook de 600/min por IP.

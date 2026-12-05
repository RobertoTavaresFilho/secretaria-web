# Conversas e atendimento humano (E4) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dar à equipe uma caixa de entrada de conversas do WhatsApp no painel. A equipe assume uma conversa, responde pelo painel, conclui ou devolve à automação, recebe alertas de inatividade e tem a devolução automática em 2 h. Automação e humano nunca respondem ao mesmo tempo.

**Architecture:**
- O estado do §11.2 fica na própria `Conversation` (`apps.whatsapp`), com transições atômicas e condicionais num serviço único, `services/conversations.py`, e um histórico em `ConversationEvent`.
- O roteamento da mensagem recebida é uma função isolada, que o E5 vai trocar pela IA.
- O envio automático confere o estado da conversa sob lock, no momento do envio.
- Uma tarefa do beat cuida dos alertas e da devolução.
- O frontend ganha a tela "Conversas", com consulta periódica.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, Celery 5 + Redis, React 19 + TypeScript + Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-05-conversas-atendimento-humano-design.md` (PRD v1.4: RF-CHAT-001 a 011, §11.2, Anexo A).

## Global Constraints

- **Tenant:** vem sempre de `request.user`. Conversa de outro restaurante retorna 404; perfil sem permissão retorna 403, com `authorization.denied` registrado, no padrão do E1.
- **Quem pode:**
  - admin, gerente e atendente veem, assumem, respondem (só o responsável atual), concluem e devolvem as próprias conversas;
  - admin e gerente também transferem para si, e concluem ou devolvem a conversa de outra pessoa.
- **Estados** (valores no banco): `automation` "Automação ativa", `waiting_human` "Aguardando atendimento", `human` "Em atendimento", `closed` "Concluída".
- **Transições:** toda transição é um UPDATE condicional ao estado de origem (e ao responsável, quando importa). Quem perde a corrida recebe 409 com a mensagem pt-BR da tabela da Task 1.
- **Exclusão:** uma mensagem automática (`sent_by` nulo) nunca é enviada com a conversa em `human`. Se for o caso, vira `cancelled`.
- **Janela de 24h:** resposta humana só dentro de 24 h desde `last_inbound_at`. Fora disso, 400 com "Fora da janela de 24h do WhatsApp: só é possível responder depois que o cliente mandar uma nova mensagem."
- **Tempos:**
  - alerta nível 1 aos 30 min sem atividade humana;
  - nível 2 aos 60 min;
  - devolução automática às 2 h.

  Atividade humana = assumir, transferir ou responder.
- **Privacidade:** conteúdo de mensagem nunca vai para logs nem para auditoria; na auditoria entram só o tipo do evento e os ids.
- **Interface:** textos em português do Brasil; horários no fuso do restaurante (`timezone` do restaurante, como na tela WhatsApp do E3).

## Review Focus

- **Duas pessoas clicam "Assumir" juntas:** só uma vira responsável; a outra recebe 409 "Outra pessoa já assumiu esta conversa." Coberto na Task 3 (`test_two_staff_assume_concurrently_only_one_wins`, PostgreSQL com threads).
- **Boas-vindas na fila quando alguém assume:** a boas-vindas pendente é cancelada e não é enviada. Coberto na Task 2 (`test_automatic_message_cancelled_when_conversation_is_human`).
- **Devolução automática enquanto o atendente responde:** se a resposta atualiza `last_human_activity_at` antes, a devolução não acontece. Se a devolução vence, a resposta recebe 409. Coberto na Task 3 (`test_auto_return_does_not_race_a_reply`).
- **Cliente escreve numa conversa concluída ou devolvida:** a mesma conversa volta para "Aguardando atendimento", com novo motivo e novo `waiting_since`. Coberto na Task 2 (`test_inbound_reopens_closed_conversation_into_queue`).
- **Resposta fora da janela ou vazia:** 400 com a mensagem da janela, ou erro de validação. Nada é gravado. Coberto na Task 4 (`test_reply_outside_window_or_blank_rejected`).

---

## Estrutura de arquivos

```
backend/apps/whatsapp/
  models.py                     # Conversation (novos campos e estados), ConversationEvent, Message.sent_by, Message.Status.CANCELLED
  migrations/000X_*.py
  services/conversations.py     # route_inbound, assume, transfer, close, return_to_automation, queue_human_reply, sweep_inactive, ConversationConflict
  services/inbound.py           # chama route_inbound
  services/outbound.py          # deliver cancela automática em `human`
  tasks.py                      # sweep_conversations (beat)
  api/conversations.py, api/urls.py
  tests/test_conversations_service.py, test_conversation_sweep.py, test_conversations_api.py
frontend/src/conversations/{types.ts, api.ts}
frontend/src/pages/{ConversationsPage.tsx, ConversationPage.tsx} (+ __tests__)
```

---

### Task 1: Modelo de estados e serviço de transições

**Files:**
- Modify: `backend/apps/whatsapp/models.py`, `backend/apps/audit/services.py` (a allowlist ganha `"from_status"`, `"to_status"`, `"reason_code"`)
- Create: migration, `backend/apps/whatsapp/services/conversations.py`
- Test: `backend/apps/whatsapp/tests/test_conversations_service.py`

**Interfaces:**
- Produces:
  - `Conversation.Status`: `AUTOMATION`, `WAITING_HUMAN = "waiting_human"`, `HUMAN = "human"`, `CLOSED = "closed"`, com os rótulos dos Global Constraints. Campos novos:
    - `assigned_to` (FK `identity.User`, nulo, `on_delete=SET_NULL`);
    - `handoff_reason` (`CharField(120, blank)`);
    - `waiting_since`, `assigned_at` e `last_human_activity_at` (datas, nulas);
    - `alert_level` (`PositiveSmallIntegerField(default=0)`).
  - `Message.sent_by` (FK `identity.User`, nulo, `SET_NULL`) e `Message.Status.CANCELLED = "cancelled"`, rótulo "Cancelada: atendimento humano".
  - `ConversationEvent`:
    - `restaurant` FK com `TenantScopedQuerySet.as_manager()`, `conversation` FK e `actor` FK `User` nulo;
    - `kind` choices: `handoff`, `assigned`, `transferred`, `closed`, `returned`, `auto_returned`, `alert`;
    - `from_status`, `to_status`, `reason` (`CharField(120, blank)`) e `created_at`.
  - `services.conversations`:
    - `class ConversationConflict(Exception)`, com `.detail: str` (mensagem pt-BR).
    - `REASON_NO_AUTOMATION = "Sem resposta automática disponível"`.
    - `REASONS_BY_KIND`: `audio` "Áudio recebido", `image` "Imagem recebida", `document` "Documento recebido", `location` "Localização recebida", `sticker` "Figurinha recebida", `other` "Mensagem não suportada".
    - `route_inbound(conversation, message) -> bool`: decide o que fazer com a mensagem recebida. Numa conversa `automation` ou `closed`, passa para `waiting_human` com o motivo (pelo tipo, ou `REASON_NO_AUTOMATION` para texto), `waiting_since=now`, `alert_level=0`, `assigned_to=None` e evento `handoff`. Numa conversa `waiting_human` ou `human`, não muda nada. Devolve se mudou. **É o ponto que o E5 troca pela IA**; deixar um comentário dizendo isso.
    - `assume(conversation_id, user) -> Conversation`: de `automation`/`waiting_human`/`closed` para `human`, com `assigned_to=user`, `assigned_at=now`, `last_human_activity_at=now` e `alert_level=0`; evento `assigned`. Se a conversa já estiver em `human` → `ConversationConflict("Outra pessoa já assumiu esta conversa.")` (ou `"Você já está atendendo esta conversa."` se o responsável for o próprio usuário).
    - `transfer(conversation_id, user) -> Conversation`: só de `human` com outro responsável, só admin ou gerente (`PermissionError` caso contrário; a API traduz para 403); evento `transferred`; conta como atividade.
    - `close(conversation_id, user) -> Conversation`: `human` → `closed`. Só o responsável, admin ou gerente. Limpa `assigned_to`. Evento `closed`.
    - `return_to_automation(conversation_id, user) -> Conversation`: de `human` (o responsável, o admin ou o gerente) ou de `waiting_human` (só o admin ou o gerente, porque a conversa ainda não tem responsável) para `automation`; evento `returned`.
    - Conflitos de estado nas três últimas → `ConversationConflict("Esta conversa mudou de estado. Atualize a página.")`.
  - Todas as transições: `select_for_update` da conversa dentro de `transaction.atomic`, conferem o estado de origem, gravam o evento e auditam `conversation.<kind>` (`target_type="conversation"`, metadata `from_status`/`to_status`) com o ator.

- [ ] **Step 1: Write the failing tests:**
  - `test_route_inbound_text_moves_to_waiting_with_reason`.
  - `test_route_inbound_media_uses_kind_reason`, parametrizado nos seis tipos.
  - `test_route_inbound_noop_when_waiting_or_human`.
  - `test_assume_from_each_allowed_state`.
  - `test_assume_conflict_messages` (outra pessoa / você mesmo).
  - `test_transfer_only_admin_or_manager`.
  - `test_close_and_return_permissions`: o atendente não fecha a conversa de outro; o gerente fecha.
  - `test_transitions_record_event_and_audit_without_content`.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest apps/whatsapp/tests/test_conversations_service.py -q` em `backend/`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`, `ruff check .` e `makemigrations --check --dry-run`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(conversations): conversation states, events and atomic transitions`.

---

### Task 2: Roteamento da mensagem recebida e exclusão no envio

**Files:**
- Modify: `backend/apps/whatsapp/services/inbound.py`, `services/outbound.py`, `services/conversations.py`
- Test: `backend/apps/whatsapp/tests/test_conversation_routing.py`

**Interfaces:**
- Consumes: Task 1 (`route_inbound`, estados, `Message.sent_by`, `CANCELLED`).
- Produces:
  - `_process_message` chama `route_inbound(conversation, message)` depois de gravar a mensagem e atualizar `last_inbound_at`. A ordem com a boas-vindas fica: a boas-vindas é enfileirada normalmente, mesmo com a conversa já em `waiting_human`.
  - `deliver`: além do lock da mensagem, trava a conversa (`select_for_update`). Se `message.sent_by_id is None` e a conversa estiver em `human`, grava `status=cancelled` e não envia. Mensagens humanas saem em qualquer estado da conversa.
  - `queue_human_reply(conversation_id, user, text) -> Message` (em `services/conversations.py`):
    - sob lock, exige a conversa em `human` com `assigned_to == user`; senão, `ConversationConflict("Assuma a conversa para responder.")`;
    - exige `text.strip()` com no máximo 4096 caracteres; senão, `ValueError` com a mensagem pt-BR;
    - exige a janela de 24h; senão, `ValueError` com a mensagem da janela dos Global Constraints;
    - cria a mensagem via `outbound.queue_text` com `sent_by=user` (estender `queue_text` com o kwarg `sent_by=None`);
    - atualiza `last_human_activity_at` e zera `alert_level`.

- [ ] **Step 1: Write the failing tests:**
  - `test_inbound_text_routes_conversation_to_queue` (pelo webhook assinado, `factories`).
  - `test_inbound_reopens_closed_conversation_into_queue`: novo motivo e novo `waiting_since`.
  - `test_welcome_still_sent_while_waiting`.
  - `test_automatic_message_cancelled_when_conversation_is_human`: a boas-vindas pendente e a conversa assumida resultam em `cancelled`, e nada sai no fake.
  - `test_human_reply_sent_and_counts_as_activity`.
  - `test_human_reply_requires_assignee_window_and_text`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS (incluindo os testes do E3).
- [ ] **Step 5: Commit** `feat(conversations): route inbound to the human queue and never send automation during human handling`.

---

### Task 3: Alertas, devolução automática e concorrência

**Files:**
- Modify: `services/conversations.py`, `tasks.py`, `config/settings/base.py` (beat `"whatsapp-sweep-conversations"` a cada 60 s)
- Test: `backend/apps/whatsapp/tests/test_conversation_sweep.py`, `test_conversation_concurrency.py`

**Interfaces:**
- Consumes: Tasks 1 e 2.
- Produces:
  - `ALERT_OWNER_AFTER = timedelta(minutes=30)`, `ALERT_ALL_AFTER = timedelta(minutes=60)`, `AUTO_RETURN_AFTER = timedelta(hours=2)`.
  - `sweep_inactive(now=None) -> dict`, que devolve `{"alerted": n, "returned": m}`. Para conversas `human`:
    - inativa há 2 h ou mais: UPDATE condicional `status=human AND last_human_activity_at=<valor lido>` → `automation`, limpando `assigned_to`; evento `auto_returned`, com auditoria de ator `None`;
    - senão, há 60 min ou mais com `alert_level < 2` → nível 2;
    - senão, há 30 min ou mais com `alert_level < 1` → nível 1.

    Cada subida de nível grava um evento `alert` com `reason` igual a "30 min sem atividade" ou "60 min sem atividade".
  - Task Celery `sweep_conversations()`, que chama `sweep_inactive()`.

- [ ] **Step 1: Write the failing tests:**
  - `test_alert_levels_at_30_and_60_minutes` (com `now` injetado).
  - `test_auto_return_after_two_hours_clears_assignee_and_records_event`.
  - `test_activity_resets_alert_and_postpones_return`.
  - `test_auto_return_does_not_race_a_reply`: lê, aplica uma resposta e chama o UPDATE condicional, que não devolve. O caso contrário dá 409 na resposta.
  - `test_two_staff_assume_concurrently_only_one_wins`: PostgreSQL com duas threads (`transaction=True`); fora dele, `skip`.
  - `test_automation_send_vs_assume_concurrently_never_both`: PostgreSQL. `deliver` de uma mensagem automática corre contra `assume`; no fim, ou a mensagem saiu e a conversa ficou `human`, ou ela foi `cancelled`. Afirmar que nunca há envio depois de `assigned_at`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` no SQLite e os testes de `apps/whatsapp` no PostgreSQL do Compose (comando em `docs/operations/local-development.md`). Expected: PASS, sem `skip` no PostgreSQL.
- [ ] **Step 5: Commit** `feat(conversations): inactivity alerts, automatic return and concurrency tests`.

---

### Task 4: API das conversas

**Files:**
- Create: `backend/apps/whatsapp/api/conversations.py`
- Modify: `backend/apps/whatsapp/api/urls.py`
- Test: `backend/apps/whatsapp/tests/test_conversations_api.py`

**Interfaces:**
- Consumes: Tasks 1 a 3, `mask_phone` (E3) e o `timezone` do restaurante.
- Produces (todas `RestaurantMember`; as ações traduzem `ConversationConflict` → 409 `{"detail"}`, `PermissionError` → 403 e `ValueError` → 400 `{"detail"}`):

  | Rota | Resposta |
  |---|---|
  | `GET /api/whatsapp/conversations/?status=<estado>&page=N` | `{"results": [ConversationItem], "next_page": int\|null, "counts": {"waiting_human": n, "human": n, "mine_alerts": n, "all_alerts": n}}`, 30 por página. `waiting_human` vem por `waiting_since` crescente; os outros estados por última mensagem decrescente. `status` inválido → 400. |
  | `GET /api/whatsapp/conversations/<id>/` | `ConversationItem` + `"messages": [...]` (as 50 mais recentes, em ordem cronológica) + `"older_page": int\|null` + `"window_open": bool` + `"timezone": str` + `"can": {"assume","transfer","close","return","reply": bool}` para o usuário atual |
  | `GET /api/whatsapp/conversations/<id>/messages/?page=N` | mensagens mais antigas, mesmo formato do E3 + `sent_by_name` |
  | `POST .../<id>/assume/`, `transfer/`, `close/`, `return/` | 200 com o detalhe atualizado |
  | `POST .../<id>/reply/` body `{"text"}` | 201 com a mensagem criada |

  - `ConversationItem` tem:
    - `id`, `status`, `contact` (`profile_name` ou número mascarado), `handoff_reason`;
    - `waiting_since`, `assigned_to` (`{"id","name"}` ou `null`);
    - `last_message` (`{"preview": até 80 caracteres, ou o rótulo do tipo, "direction", "created_at"}`);
    - `alert_level`, `alert_visible` (`true` quando nível ≥ 2, ou nível 1 e responsável = usuário).
  - `counts.mine_alerts` conta as conversas do usuário com nível ≥ 1; `all_alerts` conta as de nível ≥ 2.

- [ ] **Step 1: Write the failing tests:**
  - `test_list_filters_order_and_counts`.
  - `test_foreign_conversation_404_on_every_route`.
  - `test_unauthenticated_or_no_restaurant_denied`.
  - `test_attendant_can_assume_reply_close_own_but_not_transfer`.
  - `test_assume_conflict_returns_409_detail`.
  - `test_reply_outside_window_or_blank_rejected` (sem `Message` nova).
  - `test_detail_can_flags_per_role_and_state`.
  - `test_alert_visibility_owner_then_all`.
  - `test_no_token_or_raw_phone_in_responses`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Usar `select_related` e anotar a última mensagem com subquery, sem N+1. Fazer o clamp de página como no E3 (`MAX_PAGE`).
- [ ] **Step 4: Run** `pytest -q` e `ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(conversations): inbox and conversation API`.

---

### Task 5: Frontend — caixa de entrada

**Files:**
- Create: `frontend/src/conversations/types.ts`, `frontend/src/conversations/api.ts`, `frontend/src/pages/ConversationsPage.tsx`
- Modify: `frontend/src/App.tsx`: rota `/conversas` para admin, gerente e atendente, e link "Conversas" na navegação com contador `(n)` de `counts.waiting_human` mais o selo "!" quando há alerta visível, buscando a lista a cada 10 s.
- Test: `frontend/src/pages/__tests__/ConversationsPage.test.tsx`, `App.test.tsx`

**Interfaces:**
- Consumes: Task 4.
- Produces:
  - Abas "Aguardando atendimento" (padrão), "Em atendimento", "Automáticas" e "Concluídas", que trocam o filtro `status`.
  - Cada linha tem:
    - contato e motivo;
    - "Esperando há X min" em `waiting_human`;
    - "Com <nome>" em `human`;
    - prévia;
    - selo "Sem atividade há 30 min" ou "Sem atividade há 60 min" quando `alert_visible`.

    Cada linha leva a `/conversas/<id>`.
  - "Carregar mais" usa `next_page` e faz dedup por `id`.
  - Recarrega a cada 10 s com `setInterval`, limpando no unmount. Os testes usam fake timers.

- [ ] **Step 1: Write the failing tests:**
  - `lists waiting conversations by default with reason and wait time`.
  - `tabs switch status filter`.
  - `shows alert badge only when alert_visible`.
  - `polls every 10 seconds`.
  - `nav shows waiting count for attendant too`.
- [ ] **Step 2: Run** `npm test` em `frontend/`. Expected: FAIL. Capturar a saída RED.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS, sem warnings.
- [ ] **Step 5: Commit** `feat(frontend): conversations inbox with tabs, alerts and polling`.

---

### Task 6: Frontend — conversa aberta

**Files:**
- Create: `frontend/src/pages/ConversationPage.tsx`
- Modify: `frontend/src/App.tsx` (rota `/conversas/:id`)
- Test: `frontend/src/pages/__tests__/ConversationPage.test.tsx`

**Interfaces:**
- Consumes: Task 4 e os rótulos de tipo e status de entrega do E3 (`pages/WhatsAppPage.tsx`). Extrair esses rótulos para `frontend/src/whatsapp/labels.ts` e reutilizá-los nas duas telas, adicionando `cancelled` "Cancelada: atendimento humano".
- Produces:
  - Cabeçalho com contato, estado (rótulos dos Global Constraints), motivo e responsável.
  - Botões conforme `can`: "Assumir", "Transferir para mim", "Concluir" e "Devolver à automação". Erros 409 aparecem em `role="alert"`, seguidos de um recarregamento.
  - Histórico em ordem cronológica, com horário no fuso `timezone`, seta ← ou →, "por <sent_by_name>" nas humanas e o rótulo "Automática" nas outras enviadas, além do status de entrega. Há o botão "Mensagens anteriores", que usa `older_page`.
  - Caixa de resposta só quando `can.reply`, com contador de 4096 e o botão "Enviar". Com `window_open` falso, a caixa fica desabilitada e aparece a mensagem da janela dos Global Constraints. Depois do envio, limpa o texto e recarrega.
  - Recarrega a cada 10 s, mas não enquanto houver texto digitado na resposta, para não perder o que foi escrito. O estado do texto é preservado entre recarregamentos.

- [ ] **Step 1: Write the failing tests:**
  - `attendant assumes then reply box appears`.
  - `conflict on assume shows alert`.
  - `reply posts text and clears box`.
  - `window closed disables reply with explanation`.
  - `manager sees transfer for someone else's conversation`.
  - `history shows author, automatic label, statuses and timezone`.
  - `loads older messages`.
- [ ] **Step 2: Run** `npm test`. Expected: FAIL. Capturar a saída RED.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS, sem warnings.
- [ ] **Step 5: Commit** `feat(frontend): conversation view with assume, reply, close and return`.

---

### Task 7: Roteiro ponta a ponta e documentação

**Files:**
- Modify: `scripts/e2e-walkthrough.sh`, `docs/operations/local-development.md`, `docs/architecture/adr-0001-stack-and-tenant-isolation.md`
- Create: `docs/superpowers/handoffs/2026-12-05-conversas-atendimento-humano-e4.md`

- [ ] **Step 1: Estender o roteiro** (nova seção, no estilo das seções do E3, com webhook assinado e o painel pelo proxy do Vite):
  1. Uma mensagem de cliente põe a conversa em `waiting_human`, e a lista mostra `counts.waiting_human ≥ 1`.
  2. O atendente assume (200); o gerente tenta assumir e recebe 409.
  3. O atendente responde; com espera de até ~20 s, a mensagem fica `sent` no fake.
  4. O gerente transfere para si (200); o atendente tenta responder e recebe 409.
  5. O gerente conclui; uma nova mensagem do cliente devolve a conversa a `waiting_human`.
  6. O admin do Beta recebe 404 na conversa do Alfa.
- [ ] **Step 2: Run** `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh`. Expected: `RESULT: 0 failure(s)`.
- [ ] **Step 3: Run as checagens do CI** com PostgreSQL novo (makemigrations, pytest, ruff, pip-audit) e, no frontend, `npm test` e `npm run build`. Expected: tudo limpo.
- [ ] **Step 4: Documentar:**
  - **Guia de operação:** a tarefa `sweep_conversations` e o que a equipe vê.
  - **ADR:**
    - estado na conversa com transições condicionais;
    - exclusão no envio;
    - roteamento isolado para o E5;
    - consulta periódica em vez de websocket.
  - **Handoff**, com as pendências:
    - E5 troca o `route_inbound`;
    - templates (DP-019);
    - mídia;
    - notificações externas.
- [ ] **Step 5: Commit** `docs: E4 walkthrough, operations and handoff`.

---

## Self-review

- **Cobertura da spec:**
  - Estados e transições: Task 1.
  - Roteamento antes da IA, motivos por tipo e reabertura: Task 2.
  - Exclusão automação × humano: Tasks 2 e 3.
  - Resposta pelo painel e janela de 24h: Tasks 2, 4 e 6.
  - Alertas em dois degraus e devolução de 2 h: Task 3.
  - Histórico com responsável e horários (RF-CHAT-008): Task 1.
  - Caixa de entrada com abas, contador e consulta periódica: Tasks 4 e 5.
  - Conversa aberta com ações por perfil: Tasks 4 e 6.
  - Concorrência real no PostgreSQL: Task 3.
  - Permissões e isolamento por endpoint: Task 4.
  - Documentação: Task 7.
- **Fora do escopo:** IA e transcrição, templates, mídia, notificações externas, dashboard e respostas rápidas.
- **Decisões do plano:**
  - Mensagem humana sai em qualquer estado da conversa (já foi escrita por uma pessoa).
  - Concluir e devolver: só o responsável, o admin ou o gerente.
  - `transfer` sem escolher destino (só "para mim").
  - 50 mensagens no detalhe e 30 conversas por página.
  - Prévia de 80 caracteres.
  - A conversa aberta não recarrega enquanto há texto digitado.

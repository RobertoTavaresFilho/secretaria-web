# Reservas no painel (E6, parte 1) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O motor de reservas do restaurante e as telas da equipe: lançar, consultar, alterar, cancelar, aprovar e concluir reservas, com vagas calculadas pelas regras publicadas e sem overbooking.

**Architecture:**
- Novo app `apps.reservations` com:
  - `availability.py`: funções puras sem escrita que calculam turnos, horários permitidos e violações;
  - `services.py`: transições com a trava `ReservationDay` (`select_for_update`) dentro de `transaction.atomic`;
  - `tasks.py`: tarefa periódica de tolerância e alerta de pendentes;
  - `api/`: rotas DRF no padrão das conversas do E4.
- Frontend: pasta `frontend/src/reservations/` (api e tipos) e páginas "Reservas" (dia e calendário) e "Reserva" (formulário, detalhe e histórico).
- As regras vêm de `apps.configuration.services.read`: `effective_hours`, `published_reservation_rules` e `reservations_enabled`.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, Celery beat, React 19 + TypeScript + Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-05-reservas-painel-design.md` (PRD v1.4 RF-RES-001 a 018, 025 a 028, 030 e 031). O PRD está na raiz.

## Global Constraints

- **Ocupa vaga:** `confirmed`, `presence_confirmed`, `presence_unconfirmed`, `completed`. Não ocupa: `pending`, `cancelled`, `declined`, `expired`.
- **Rótulos dos estados:**

  | Código | Rótulo |
  |---|---|
  | `pending` | Pendente de aprovação |
  | `confirmed` | Confirmada |
  | `presence_confirmed` | Presença confirmada |
  | `presence_unconfirmed` | Presença não confirmada |
  | `cancelled` | Cancelada |
  | `declined` | Recusada |
  | `completed` | Concluída |
  | `expired` | Encerrada sem comparecimento |

- **Turno:** cada período `(opens_at, closes_at)` de `effective_hours(restaurant, date)`.
  - **Janela:** de `opens_at` até `opens_at + booking_window_minutes`, inclusive nas duas pontas, e nunca depois de `closes_at`.
  - **Grade:** `(time − opens_at)` precisa ser múltiplo de `slot_interval_minutes`.
  - **Campo de regra nulo:** aquela regra não limita. Janela nula vai até `closes_at`, intervalo nulo é 15, tolerância nula é 0.
- **Violações**, na ordem de checagem, com a mensagem exata (`{…}` são valores interpolados; horários em `HH:MM`):
  - `no_rules`: "As reservas ainda não estão configuradas: publique os horários e as regras de reserva."
  - `in_past`: "Esta data e horário já passaram."
  - `closed`: "O restaurante não abre neste horário."
  - `outside_window`: "O horário {hora} está fora da janela de reservas ({inicio} às {fim})."
  - `off_grid`: "Os horários de reserva são de {n} em {n} minutos a partir de {inicio}."
  - `too_soon`: "Reservas precisam de pelo menos 1 hora de antecedência."
  - `large_group`: "Grupos acima de 10 pessoas precisam de aprovação."
  - `slot_full`: "O horário {hora} já tem o máximo de {n} reservas."
  - `over_capacity`: "Não há mais vagas neste turno: passaria da capacidade em {k} pessoas."
- **Não forçáveis:** `no_rules`, `in_past`, `closed`. Forçar é exclusivo de admin e gerente. O atendente que manda `force: true` recebe 403 "Só administrador ou gerente pode confirmar fora das regras."
- **Grupos:** de 1 a 8 confirma; de 9 a 10 confirma com `large_group_alert=True`; acima de 10 vira `large_group`. Limites: `party_size` entre 1 e 100.
- **Campos:**
  - `customer_name`: de 1 a 120 caracteres, sem espaços nas pontas;
  - `contact_phone`: só dígitos, de 10 a 13. O serviço remove tudo que não for dígito antes de validar;
  - `notes`: até 500 caracteres.
- **Privacidade:** nome, telefone e observação nunca em logs, auditoria ou `ReservationEvent.changes`. `changes` só guarda `{"date"|"time"|"party_size": [antigo, novo]}` e, para os outros campos, apenas o nome do campo em `changed_fields`.
- **Tenant:** sempre de `request.user`. Reserva de outro restaurante dá 404. Perfil sem permissão dá 403 (padrão E1/E4).
- **Tempo:** "agora" e todas as datas e horários no fuso `restaurant.timezone`. `date` e `time` são guardados como horário local (`DateField` e `TimeField`).
- **Interface:** textos pt-BR. O telefone aparece mascarado nas listas e inteiro só no detalhe.
- **Fora desta parte:** nada de WhatsApp, IA ou lembrete. O assistente do E5 não muda.

## Review Focus

1. **Alteração que não cabe:** a reserva original fica intacta (mesmos campos e estado) e nenhum evento é criado. Teste `test_update_violation_leaves_original_untouched` (Task 2).
2. **Mesmo horário dentro da grade de dois turnos, ou na borda exata da janela e do fechamento:** a borda é inclusiva e o turno é o primeiro que contém o horário. Testes `test_window_edges_inclusive` e `test_time_after_close_is_closed` (Task 1).
3. **Mudança de dia com troca de data:** dois dias travados em ordem crescente, sem deadlock contra criações simultâneas nos dois dias. Teste `test_move_between_days_concurrent_no_deadlock` (Task 2, PostgreSQL).
4. **Pendente com data já passada:** aprovar dá 409 `in_past` mesmo com `force`, e o pedido continua pendente. Teste `test_approve_past_pending_refused_even_forced` (Task 2).
5. **Exceção de data publicada que fecha o dia com reservas:** a tela do dia marca as reservas com "Fora das regras atuais" e nada muda de estado. Teste `test_day_flags_out_of_rules_after_exception` (Task 4).

---

### Task 1: App, modelos e cálculo de vagas

**Files:**
- Create: `backend/apps/reservations/{__init__,apps,models,availability}.py`, a migration, `backend/apps/reservations/tests/__init__.py` e `backend/apps/reservations/tests/factories.py` (helpers para publicar horários e regras e criar reservas)
- Modify: `backend/config/settings/base.py` (`INSTALLED_APPS += "apps.reservations.apps.ReservationsConfig"`)
- Test: `backend/apps/reservations/tests/test_availability.py`

**Interfaces:**
- Produces:
  - **`Reservation`** (`TenantScopedQuerySet.as_manager()`):
    - `restaurant`, `customer_name`, `contact_phone`, `date`, `time`, `party_size` (`PositiveSmallIntegerField`), `notes`;
    - `source` (`panel` "Painel", `whatsapp` "WhatsApp");
    - `customer` (FK `whatsapp.Customer`, nula, `SET_NULL`);
    - `status` (choices dos Global Constraints, padrão `confirmed`);
    - `forced` (bool), `forced_reasons` (`JSONField(default=list)`);
    - `large_group_alert` (bool), `large_group_seen_at`, `seen_by` (FK User, nula);
    - `pending_alerted_at` (nula);
    - `created_by` (FK User, nula, `SET_NULL`), `created_at`, `updated_at`.
    - Índices: `(restaurant, date, status)` e `(restaurant, status, created_at)`.
    - `Reservation.OCCUPYING = frozenset({...})`, com os quatro estados que ocupam vaga.
  - **`ReservationEvent`**:
    - `restaurant`, `reservation` FK e `actor` (FK User, nulo);
    - `kind` choices: `created`, `updated`, `approved`, `declined`, `cancelled`, `completed`, `expired`, `forced`, `alert_seen`;
    - `from_status`, `to_status` (blank), `changes` (`JSONField(default=dict)`), `created_at`.
  - **`ReservationDay`**: `restaurant` e `date`, com `UniqueConstraint(restaurant, date)`. Só existe para a trava.
  - **`availability`**:
    - `@dataclass(frozen=True) class Violation: code: str; message: str`.
    - `@dataclass(frozen=True) class Shift: opens_at: time; closes_at: time; window_end: time`.
    - `shifts(restaurant, day: date) -> list[Shift]`: lista vazia se fechado ou sem horários publicados.
    - `shift_for(shifts: list[Shift], at: time) -> Shift | None`: o primeiro turno com `opens_at <= at < closes_at`.
    - `allowed_times(restaurant, day: date) -> list[dict]`: `[{"time": "12:00", "reservations": n, "limit": n|None, "shift_people": n, "capacity": n|None}]`, só horários da grade dentro das janelas.
    - `check(restaurant, *, day: date, at: time, party_size: int, now: datetime, exclude_id: int | None = None) -> list[Violation]`. Sem escrita. Não levanta exceção para entrada válida. Conta só os estados `OCCUPYING` do mesmo turno e exclui `exclude_id`. Um `no_rules`, `in_past` ou `closed` encerra a lista: as checagens de vaga não rodam depois deles.
    - `FORCEABLE = frozenset({"outside_window", "off_grid", "too_soon", "large_group", "slot_full", "over_capacity"})`.
    - `shift_people(restaurant, day, shift, exclude_id=None) -> int`.

- [ ] **Step 1: Write the failing tests.** Fixture: horários de segunda 12:00–15:00 e 19:00–23:00; regras com capacidade 40, limite de 3 por horário, intervalo de 15 e janela de 30. "Agora" é fixo, dois dias antes da data testada.
  - `test_valid_slot_has_no_violations`: segunda às 12:15 com 4 pessoas, resultado `[]`.
  - `test_window_edges_inclusive`: 12:30 e 19:30 são válidos. 12:45 dá `outside_window` com a mensagem "O horário 12:45 está fora da janela de reservas (12:00 às 12:30)."
  - `test_time_after_close_is_closed`: 15:00 e 16:00 dão `closed`.
  - `test_off_grid`: 12:10 dá `off_grid` com "Os horários de reserva são de 15 em 15 minutos a partir de 12:00."
  - `test_too_soon_and_in_past`: agora 11:30 do mesmo dia, 12:15 dá `too_soon`. Agora 12:20, 12:15 dá só `in_past`.
  - `test_group_sizes`: 8 e 10 sem violação; 11 dá `large_group`.
  - `test_slot_full_counts_reservations_not_people`: três reservas de 2 pessoas às 12:00, um novo pedido às 12:00 dá `slot_full`, às 12:15 passa.
  - `test_over_capacity_sums_shift`: 38 pessoas confirmadas no almoço, mais 4 dá "Não há mais vagas neste turno: passaria da capacidade em 2 pessoas." O mesmo pedido no jantar passa.
  - `test_non_occupying_states_ignored`: reservas `pending`, `cancelled`, `declined` e `expired` não contam.
  - `test_exclude_id_ignores_self`.
  - `test_null_rules_do_not_limit`: capacidade e limite nulos não geram violação. Janela nula aceita 14:45. Intervalo nulo usa 15.
  - `test_exception_date_overrides_week`: uma exceção fechada dá `closed`.
  - `test_no_rules`: sem regras publicadas, a única violação é `no_rules`.
  - `test_allowed_times_lists_grid_with_occupancy`.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest apps/reservations -q` em `backend/`. Expected: FAIL (import).
- [ ] **Step 3: Implement** os modelos, a migration e `availability.py`.
- [ ] **Step 4: Run** `pytest apps/reservations -q`, `ruff check .` e `makemigrations --check --dry-run`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reservations): reservation model and availability rules`.

---

### Task 2: Serviço de reservas com trava e concorrência

**Files:**
- Create: `backend/apps/reservations/services.py`
- Modify: `backend/apps/audit/services.py` (se necessário, a allowlist ganha `"from_status"`, `"to_status"` e `"forced_reasons"`; as duas primeiras já podem existir)
- Test: `backend/apps/reservations/tests/test_services.py` e `backend/apps/reservations/tests/test_concurrency.py` (PostgreSQL, no padrão de `apps/whatsapp/tests/test_conversations_concurrency.py`)

**Interfaces:**
- Consumes: Task 1.
- Produces, em `services`:
  - `class ReservationRejected(Exception)`, com `.violations: list[Violation]` e `.detail: str` (a mensagem da primeira violação).
  - `class ReservationConflict(Exception)`, com `.detail`. Usada para estado inválido: "Esta reserva mudou de estado. Atualize a página."
  - `@dataclass class ReservationInput: customer_name: str; contact_phone: str; date: date; time: time; party_size: int; notes: str = ""`. Ela valida e normaliza com `.clean() -> ReservationInput`, levantando `ValueError` com mensagem pt-BR.
  - `create(restaurant, data: ReservationInput, *, actor, source="panel", force=False, to_pending=False, now=None) -> Reservation`.
  - `update(reservation_id, restaurant, data: ReservationInput, *, actor, force=False, to_pending=False, now=None) -> Reservation`.
  - `approve(reservation_id, restaurant, *, actor, force=False, now=None) -> Reservation`.
  - `decline`, `cancel` e `complete(reservation_id, restaurant, *, actor, now=None) -> Reservation`.
  - `mark_large_group_seen(reservation_id, restaurant, *, actor) -> Reservation`.
  - `duplicate_warning(restaurant, contact_phone, day, exclude_id=None) -> str | None`: devolve "Este telefone já tem uma reserva neste dia às {hora}." ou `None`.
- **Regras:**
  - **`create`:**
    1. Trava o dia (`ReservationDay.objects.get_or_create` e depois `select_for_update`) e roda `check`.
    2. Violação não forçável: `ReservationRejected`, mesmo com `force`.
    3. Com `to_pending=True` e violações só em `{"slot_full", "large_group"}`: grava `pending` e não força. É o único jeito de gravar pendente pelo painel.
    4. Sem violações: `confirmed`.
    5. Com violações forçáveis e `force=True`: `PermissionError` se o ator for atendente. Senão grava `confirmed`, `forced=True`, `forced_reasons=[códigos]` e os eventos `created` e `forced`.
    6. Com violações e sem `force` nem `to_pending`: `ReservationRejected`.
    - `party_size` 9 ou 10 confirmado marca `large_group_alert=True`.
  - **`update`:**
    - Só de `pending`, `confirmed` e `presence_*`. Fora disso, `ReservationConflict`.
    - Se mudaram data, horário ou pessoas: trava os dias envolvidos em ordem crescente e roda `check` com `exclude_id`.
    - Uma reserva `pending` que continua pendente não recebe `check` de vaga, só o das não forçáveis.
    - Força e `to_pending` funcionam como no `create`. Com `to_pending=True`, uma reserva confirmada passa a `pending`.
    - `forced` e `forced_reasons` são recalculados (limpos se não houver violação).
    - Mudança só de nome, telefone ou observação não chama `check`.
    - Evento `updated` com `changes`.
  - **`approve`:** só de `pending` (senão `ReservationConflict`). Trava o dia e roda `check` com `exclude_id`. `in_past` é sempre rejeitado. Os forçáveis precisam de `force` e de admin ou gerente.
  - **`decline`:** só de `pending`, por admin ou gerente.
  - **`cancel`:** de `pending`, `confirmed` e `presence_*`. Cancelar o que já está `cancelled` devolve a reserva sem evento (idempotente). Outros estados levantam `ReservationConflict`.
  - **`complete`:**
    - De `confirmed` e `presence_*`, a partir do dia da reserva. Antes disso: `ValueError("Só é possível concluir a partir do dia da reserva.")`.
    - De `expired` só no mesmo dia.
    - Não roda `check`.
  - `decline`, `approve`, `cancel` e `complete` são `UPDATE ... WHERE status IN (...)` condicionais ou `select_for_update` da reserva. Nenhuma trava reserva e depois dia: a ordem é sempre dia e depois reserva.
  - **Auditoria:** cada transição audita `reservation.<kind>`, com `target_type="reservation"` e metadata só `from_status`/`to_status` (e `forced_reasons` em `forced`).
  - **Permissões:** `decline`, `approve` e qualquer `force` só para admin e gerente. Para os outros, `PermissionError`.

- [ ] **Step 1: Write the failing tests** (`test_services.py`):
  - `test_create_confirms_and_records_event_and_audit_without_pii`: a auditoria não contém nome nem telefone.
  - `test_create_large_group_alert_for_9_and_10`.
  - `test_create_rejected_lists_violations`.
  - `test_create_to_pending_only_for_slot_full_or_large_group`: `too_soon` com `to_pending` continua rejeitado.
  - `test_force_by_manager_records_reasons`.
  - `test_force_by_attendant_permission_error`.
  - `test_force_cannot_override_closed_or_past`.
  - `test_update_violation_leaves_original_untouched`.
  - `test_update_name_only_skips_rules`: com o turno lotado, mudar só o nome funciona.
  - `test_update_reforce_and_clear_forced_flags`.
  - `test_update_to_more_than_10_requires_to_pending_or_force`.
  - `test_update_changes_never_include_name_phone_notes`.
  - `test_approve_revalidates_and_keeps_pending_on_conflict`.
  - `test_approve_past_pending_refused_even_forced`.
  - `test_decline_only_admin_manager`.
  - `test_cancel_idempotent_no_second_event`.
  - `test_complete_rules_and_expired_correction_same_day_only`.
  - `test_input_clean_normalizes_phone_and_rejects_invalid`: `"(11) 98765-4321"` vira `"11987654321"`. Nove dígitos, nome vazio e 101 pessoas levantam `ValueError`.
  - `test_duplicate_warning`.
- [ ] **Step 2: Write the failing PostgreSQL tests** (`test_concurrency.py`, marcados como os do E4 e pulados no SQLite):
  - `test_two_creates_last_seat_only_one_wins`: capacidade restante 4 e duas threads pedindo 4. Uma confirma e a outra dá `ReservationRejected` `over_capacity`. Total de pessoas = capacidade.
  - `test_approve_vs_create_last_seat`.
  - `test_move_between_days_concurrent_no_deadlock`: uma alteração de D1 para D2 contra criações simultâneas em D1 e D2. Todas terminam em até 10 s, e as contas fecham.
- [ ] **Step 3: Run** `pytest apps/reservations -q`. Expected: FAIL.
- [ ] **Step 4: Implement** `services.py`.
- [ ] **Step 5: Run** `pytest apps/reservations -q` e `ruff check .`. Rodar também a concorrência no PostgreSQL, como o E4 documenta em `docs/operations/local-development.md` (`docker compose run --rm backend pytest apps/reservations -q`). Expected: PASS, sem skip no PostgreSQL.
- [ ] **Step 6: Commit** `feat(reservations): transactional reservation service with day lock`.

---

### Task 3: Tolerância e alerta de pendentes (tarefa periódica)

**Files:**
- Create: `backend/apps/reservations/tasks.py` e `backend/apps/reservations/alerts.py`
- Modify: `backend/config/settings/base.py` (`CELERY_BEAT_SCHEDULE["reservations-sweep"]`, a cada 60 s)
- Test: `backend/apps/reservations/tests/test_sweep.py`

**Interfaces:**
- Consumes: Tasks 1 e 2.
- Produces:
  - `alerts.open_minutes_between(restaurant, start: datetime, end: datetime) -> int`: soma os minutos dos turnos de `effective_hours` entre `start` e `end`, no fuso do restaurante, atravessando dias. São no máximo 8 dias; depois disso devolve o valor acumulado.
  - `PENDING_ALERT_MINUTES = 30`.
  - `tasks.sweep_reservations()`, tarefa Celery `reservations.sweep`. Para cada restaurante com reservas ativas, e com cada item isolado em try/except e log só do id (padrão do sweep do E4):
    - **Expira:** reservas em `confirmed` e `presence_*` cujo `datetime(date, time) + late_tolerance_minutes <= now`, com `UPDATE` condicional, evento `expired` (ator nulo) e auditoria.
    - **Alerta:** pendentes sem `pending_alerted_at` com `open_minutes_between(created_at, now) >= 30` recebem `pending_alerted_at=now`.
  - `alerts.counts(restaurant, user) -> dict`: `{"pending": n, "pending_overdue": n, "large_group_unseen": n}`. É zero para atendente nos três, porque os alertas são de admin e gerente.

- [ ] **Step 1: Write the failing tests:**
  - `test_expire_after_tolerance_only_occupying`: tolerância de 30. A reserva das 12:00 continua às 12:29 e expira às 12:30. As `completed`, `pending` e `cancelled` não mudam.
  - `test_expire_null_tolerance_is_zero`.
  - `test_expire_records_event_without_actor`.
  - `test_open_minutes_skip_closed_time`: pedido criado às 15:20 de segunda, com o restaurante fechado, e o jantar às 19:00. Às 19:29 são 29 min, às 19:30 são 30.
  - `test_open_minutes_across_days`.
  - `test_pending_alert_set_once`.
  - `test_counts_by_role`.
  - `test_sweep_isolates_failing_item`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest apps/reservations -q` e `ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reservations): tolerance expiry and pending alerts`.

---

### Task 4: API de reservas

**Files:**
- Create: `backend/apps/reservations/api/{__init__,views,urls}.py`
- Modify: `backend/config/urls.py` (`path("api/reservations/", include(...))`)
- Test: `backend/apps/reservations/tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 1 a 3, `mask_phone` (`apps.whatsapp.services`) e `RestaurantMember` (`apps.tenants.permissions`).
- **Erros:** todas as rotas usam `RestaurantMember`.
  - `ReservationRejected` vira 409 `{"detail", "violations": [{"code","message"}], "forceable": bool}`. `forceable` é verdadeiro se todas as violações estão em `FORCEABLE` e o usuário pode forçar.
  - `ReservationConflict` vira 409 `{"detail"}`, `PermissionError` vira 403 `{"detail"}`, e `ValueError` vira 400 `{"detail"}`.
- **Rotas:**

  | Rota | Resposta |
  |---|---|
  | `GET /api/reservations/?date=YYYY-MM-DD` | `{"date", "timezone", "shifts": [{"opens_at","closes_at","window_end","people","capacity","over_capacity": bool}], "reservations": [Item], "counts": alerts.counts}` |
  | `GET /api/reservations/?status=pending&page=N` | `{"results": [Item], "next_page", "counts"}`, 30 por página, ordem `date, time` |
  | `GET /api/reservations/month/?month=YYYY-MM` | `{"days": [{"date","people","pending": n,"closed": bool}]}` |
  | `GET /api/reservations/times/?date=YYYY-MM-DD` | `{"times": availability.allowed_times(...)}` |
  | `GET /api/reservations/<id>/` | `Item` + `contact_phone` inteiro + `notes` + `events: [{kind, actor_name, from_status, to_status, changes, created_at}]` + `"can": {"edit","approve","decline","cancel","complete","force","seen"}` |
  | `POST /api/reservations/` | body `{customer_name, contact_phone, date, time, party_size, notes?, force?, to_pending?}`. Responde 201 com o detalhe e `"warning": str\|null` (duplicidade) |
  | `PATCH /api/reservations/<id>/` | mesmo body, responde 200 com o detalhe |
  | `POST .../<id>/approve/` (body `{force?}`), `decline/`, `cancel/`, `complete/`, `seen/` | 200 com o detalhe |

- **`Item`:**
  - `id`, `date`, `time` (`"HH:MM"`), `customer_name`, `contact_phone_masked`, `party_size`, `status`, `status_label`, `source`;
  - `forced`, `forced_reasons`, `large_group_alert`, `large_group_seen`;
  - `pending_overdue` (bool), `past_pending` (bool);
  - `out_of_rules` (bool: hoje teria `closed`, `outside_window` ou `off_grid` não forçados. Só na lista por data).
- **Validação:** `date` e `month` inválidos dão 400. `page` faz clamp como o E3 (`MAX_PAGE`).

- [ ] **Step 1: Write the failing tests:**
  - `test_day_view_groups_shifts_and_counts`.
  - `test_pending_list_paginated_all_dates`.
  - `test_month_summary`.
  - `test_times_endpoint`.
  - `test_create_201_with_warning_on_duplicate`.
  - `test_create_409_violations_forceable_flag_per_role`: o gerente recebe `forceable` verdadeiro e o atendente falso.
  - `test_attendant_force_403`.
  - `test_patch_and_actions_status_codes`.
  - `test_foreign_reservation_404_on_every_route`.
  - `test_unauthenticated_denied`.
  - `test_masked_phone_in_lists_full_in_detail`.
  - `test_day_flags_out_of_rules_after_exception`: publica uma exceção fechando o dia que já tem reserva. A lista mostra `out_of_rules` verdadeiro e o estado continua `confirmed`.
  - `test_detail_can_flags_per_role_and_state`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Sem N+1: usar `select_related("created_by")` e `prefetch` dos eventos só no detalhe.
- [ ] **Step 4: Run** `pytest -q` (suite inteira) e `ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reservations): reservations API`.

---

### Task 5: Frontend — tela "Reservas" (dia, pendentes e calendário)

**Files:**
- Create: `frontend/src/reservations/{api,types,labels}.ts` e `frontend/src/pages/ReservationsPage.tsx`
- Modify: `frontend/src/App.tsx` (rota `/reservas` e item de menu "Reservas" com contador, no mesmo lugar e padrão de "Conversas")
- Test: `frontend/src/pages/__tests__/ReservationsPage.test.tsx`

**Interfaces:**
- Consumes: a API da Task 4.
- Produces:
  - `types.ts`: `ReservationItem`, `ReservationDetail`, `Violation`, `DayView`, `MonthDay` e `Counts`, que espelham a Task 4.
  - `api.ts`: `getDay(date)`, `getPending(page)`, `getMonth(month)`, `getTimes(date)`, `getReservation(id)`, `createReservation(body)`, `updateReservation(id, body)` e `action(id, name, body?)`. Usam o cliente de API existente com CSRF.
  - `labels.ts`: os rótulos de estado dos Global Constraints e os selos:
    - "Forçada";
    - "Grupo grande";
    - "Pendente há mais de 30 min";
    - "Data já passou";
    - "Fora das regras atuais";
    - "WhatsApp" (origem).
- **Tela:**
  - Abas "Dia" (padrão), "Pendentes" e "Calendário".
  - **Dia:** seletor de data (hoje no fuso devolvido), com cada turno mostrando "{people} / {capacity} pessoas" (ou "{people} pessoas" se a capacidade for nula) e as linhas da reserva. Cada linha tem horário, nome, pessoas, telefone mascarado, estado e selos, e leva a `/reservas/:id`.
  - **Calendário:** a grade do mês, com os dias fechados apagados. Cada dia mostra o total de pessoas e o número de pendentes, e clicar abre a aba Dia naquela data.
  - Botão "Nova reserva", que leva a `/reservas/nova`.
  - Recarrega a cada ~10 s, como as conversas.
  - O menu mostra o contador `pending + large_group_unseen` só para admin e gerente.

- [ ] **Step 1: Write the failing tests:**
  - `renders day grouped by shift with occupancy`.
  - `shows badges for forced, large group, overdue and out of rules`.
  - `pending tab lists all dates`.
  - `calendar click opens day`.
  - `menu counter only for admin and manager`.
  - `no act() warnings`.
- [ ] **Step 2: Run** `npm test` em `frontend/`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): reservations day, pending and calendar views`.

---

### Task 6: Frontend — formulário e reserva aberta

**Files:**
- Create: `frontend/src/pages/ReservationPage.tsx` (detalhe) e `frontend/src/pages/ReservationForm.tsx` (nova e alterar)
- Modify: `frontend/src/App.tsx` (rotas `/reservas/nova` e `/reservas/:id`)
- Test: `frontend/src/pages/__tests__/ReservationPage.test.tsx` e `frontend/src/pages/__tests__/ReservationForm.test.tsx`

**Interfaces:**
- Consumes: Task 5 (`api.ts`, `types.ts`, `labels.ts`).
- **Formulário:**
  - Campos com rótulos "Nome", "Telefone de contato", "Data", "Horário", "Pessoas" e "Observação".
  - "Horário" é um `<select>` com os `times` da data escolhida, cada opção no formato "12:15 (2 de 3 reservas)" quando existe limite.
  - **Ao salvar, com 409 e violações:** mostra a lista em `role="alert"`.
    - Se `forceable`: botão "Confirmar mesmo assim", que reenvia com `force: true`.
    - Se as violações forem só `slot_full` ou `large_group`: botão "Registrar como pedido pendente", que reenvia com `to_pending: true`. Na alteração o texto é "Transformar em pedido pendente", com o aviso "A reserva deixa de ocupar vaga até alguém aprovar."
  - `warning` de duplicidade aparece depois de salvar, na reserva aberta.
- **Reserva aberta:**
  - Dados (telefone inteiro), estado, selos e histórico. O histórico mostra o rótulo do evento, o autor ("Sistema" se nulo), a mudança de estado e, quando houver, "Data: 10/12 → 11/12", "Horário: …" e "Pessoas: …".
  - **Botões conforme `can`:**
    - "Alterar";
    - "Aprovar" (com o mesmo fluxo de 409 e force);
    - "Recusar" (com confirmação);
    - "Cancelar reserva" (com confirmação "Cancelar a reserva de {nome} em {data} às {hora}?");
    - "Marcar como concluída";
    - "Visto" (grupo grande).
  - Erros 409 e 403 aparecem em `role="alert"`, com o `detail`.

- [ ] **Step 1: Write the failing tests:**
  - `form lists allowed times for date`.
  - `create success navigates to detail`.
  - `violations shown and force button only when forceable`.
  - `to_pending offered only for slot_full or large_group`.
  - `detail shows history with changes and system author`.
  - `buttons follow can flags`.
  - `cancel asks confirmation`.
  - `approve conflict shows violations`.
- [ ] **Step 2: Run** `npm test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` (sem avisos de act) e `npm run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): reservation form and detail`.

---

### Task 7: Roteiro ponta a ponta e documentação

**Files:**
- Modify: `scripts/e2e-walkthrough.sh` (seção 11), `docs/operations/local-development.md` e o ADR usado pelos épicos anteriores
- Create: `docs/superpowers/handoffs/2026-12-05-reservas-painel-e6.md`, no estilo do handoff do E5

- [ ] **Step 1: Seção 11 do roteiro.** Com o admin, publica horários e regras se ainda não houver, numa data futura. Passos:
  - cria uma reserva válida (201);
  - cria uma que estoura a capacidade (409 com `over_capacity`);
  - força com o gerente (201, `forced`);
  - cria um grupo de 12 com `to_pending` e aprova;
  - cancela duas vezes, conferindo que só há um evento `cancelled`;
  - confere a lista do dia e o resumo do mês;
  - confere que o atendente recebe 403 ao forçar.
  - Respeitar o limite de logins (10/min) reutilizando sessões.
- [ ] **Step 2: Run** `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh`. Expected: `RESULT: 0 failure(s)`.
- [ ] **Step 3: Docs.**
  - **Operação:** como a equipe lança, força, aprova e corrige uma reserva, o que significa cada selo, e a tarefa periódica.
  - **ADR:** trava por dia, cálculo na hora e o estado `expired`.
  - **Handoff com as pendências:**
    - parte 2 (IA e reservas, RF-RES-019/020/029, C.5 nº 3 a 12);
    - parte 3 (lembretes, RF-RES-021 a 024, depende de DP-019);
    - avisos por WhatsApp ao responsável (RF-RES-010);
    - PRs #2 a #5 aguardando integração, com esta branch empilhada sobre `feat/e5-ia`.
- [ ] **Step 4: Run** as checagens de CI de `docs/operations/local-development.md`: PostgreSQL limpo, `makemigrations --check`, `pytest`, `ruff`, `pip-audit`, `npm test` e `npm run build`. Expected: tudo verde.
- [ ] **Step 5: Commit** `test: E6 part 1 section in end-to-end walkthrough` e `docs: E6 part 1 operations, ADR and handoff`.

# Configuração operacional do restaurante (E2) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permitir que o administrador cadastre e publique perfil, horários, regras de reserva, cardápio e base de conhecimento. A IA e as reservas devem enxergar somente o que foi publicado.

**Architecture:**
- Um novo app Django `apps.configuration` traz um núcleo de versionamento genérico e quatro "áreas" que se registram nele.
- Cada área tem tabelas relacionais ligadas a uma versão com estado `draft`, `published` ou `archived`.
- Uma única API genérica, `/api/config/<area>/...`, atende as quatro áreas.
- O perfil do restaurante ganha campos no modelo `tenants.Restaurant`, sem versionamento.
- O frontend React tem um hook e uma barra de rascunho reutilizados pelas quatro telas.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, pacote `holidays` (feriados nacionais), React 19 + TypeScript + Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-03-configuracao-operacional-restaurante-design.md` (PRD v1.4: RF-KB-*, RF-MENU-001/002/011, RF-HOL-*, RF-RES-006/007/008/031, §7, Anexo A).

## Global Constraints

- Somente conteúdo publicado é consumido. Um rascunho nunca aparece nas funções de leitura nem na resposta `published` da API.
- Cada área tem no máximo um rascunho e no máximo uma versão publicada por restaurante, garantido por constraint no banco.
- Criar, editar, descartar e publicar rascunho, ver o histórico são exclusivos do admin. Ler o conteúdo publicado é permitido a admin e gerente. O atendente recebe 403 em tudo.
- O tenant vem sempre de `request.user`. Recurso de outro tenant retorna 404, e perfil sem permissão retorna 403, no padrão do E1.
- Dinheiro em centavos inteiros (`price_cents`), opcional e maior que zero quando informado. Item sem preço significa "incluído no rodízio".
- Horários em hora local (`HH:MM`), interpretados no fuso IANA `Restaurant.timezone`. Instantes em UTC.
- Regras de reserva não têm valor padrão. Publicar exige os cinco valores inteiros maiores que zero.
- Feriado nacional sem exceção cadastrada não altera o funcionamento. Exceção do restaurante prevalece sobre o feriado.
- ~~"Acabou hoje" vale só para a data local em que foi marcado.~~ **Removido em 2026-12-05** (decisão do responsável do produto: itens do cardápio não acabam; o cardápio é só referência).
- Período de funcionamento que atravessa a meia-noite é recusado (fechamento maior que abertura). *(Decisão do plano, que a spec deixou ao builder.)*
- Textos de interface em português do Brasil. Nenhum requisito PROPOSTO do PRD é ativado.

## Review Focus

- Duas publicações simultâneas da mesma área não podem gerar duas versões vigentes nem pular números. Coberto na Task 2 (`test_concurrent_publish_keeps_single_published_version`, com PostgreSQL).
- PUT de um rascunho com conteúdo inválido (horário sobreposto, chave de item duplicada, preço zero ou negativo) não pode alterar nada do rascunho salvo. Coberto nas Tasks 3 e 4.
- ~~Uma chave de item de outro restaurante, ou que não está no cardápio publicado, não pode ter a disponibilidade alterada (404). Coberto na Task 4.~~ **Removido em 2026-12-05** junto com o "acabou hoje".
- Uma exceção de data em feriado deve prevalecer sobre o feriado, e o feriado sozinho não fecha o dia. Coberto na Task 3.
- ~~O "acabou hoje" marcado às 23:30 no horário local não pode continuar valendo depois da meia-noite local. Também não pode virar o dia pela meia-noite UTC. Coberto na Task 4.~~ **Removido em 2026-12-05** junto com o "acabou hoje".

---

## Estrutura de arquivos

```
backend/apps/configuration/
  apps.py, __init__.py
  models/__init__.py      # reexporta os modelos
  models/base.py          # AreaVersion (abstrato) + version_constraints()
  models/rules.py         # ReservationRulesVersion
  models/hours.py         # HoursVersion, WeeklyPeriod, DateException, ExceptionPeriod
  models/menu.py          # MenuVersion, MenuCategory, MenuItem, MenuItemUnavailability
  models/knowledge.py     # KnowledgeVersion, KnowledgeSection, FaqEntry
  areas/base.py           # Area (classe base) + Changes + registry AREAS
  areas/rules.py, areas/hours.py, areas/menu.py, areas/knowledge.py
  services/versioning.py  # start/save/discard/publish/published/history/changes
  services/clock.py       # local_today, local_now
  services/read.py        # contrato de leitura para E5/E6
  api/views.py, api/urls.py, api/menu_availability.py, api/status.py
  tests/...
backend/apps/tenants/  (perfil: campos novos, api/profile.py, validators.py)
frontend/src/config/   (types.ts, useVersionedArea.ts, DraftToolbar.tsx, VersionHistory.tsx)
frontend/src/pages/    (RestaurantProfilePage, HoursPage, ReservationRulesPage, MenuPage, KnowledgePage)
```

---

### Task 1: Perfil do restaurante e fuso horário

**Files:**
- Modify: `backend/apps/tenants/models.py`, `backend/apps/identity/services/provisioning.py`, `backend/apps/identity/management/commands/provision_tenant.py`, `backend/apps/audit/services.py` (allowlist), `backend/config/urls.py`
- Create: `backend/apps/tenants/validators.py`, `backend/apps/tenants/api/__init__.py`, `backend/apps/tenants/api/profile.py`, migration `tenants/000X_restaurant_profile.py`
- Test: `backend/apps/tenants/tests/test_profile.py`, `backend/apps/identity/tests/test_provision_tenant.py`

**Interfaces:**
- Produces:
  - `Restaurant` ganha os campos `phone` (`CharField(32, blank)`), `address` (`CharField(255, blank)`), `cnpj` (`CharField(14, blank)`, só dígitos) e `timezone` (`CharField(64, default="America/Sao_Paulo")`).
  - `Restaurant.profile_complete -> bool`: verdadeiro quando `name`, `phone`, `address` e `cnpj` não estão vazios.
  - `normalize_cnpj(value: str) -> str`: devolve os 14 dígitos ou levanta `ValidationError`; aceita entrada com máscara e string vazia (que devolve `""`).
  - `validate_timezone(value: str) -> None`: aceita apenas nomes de `zoneinfo.available_timezones()`.
  - `provision_tenant(*, name, slug, admin_email, timezone="America/Sao_Paulo")`; o comando ganha `--timezone`.
  - `GET /api/restaurant/` (permissão `RestaurantMember`) e `PATCH /api/restaurant/` (`CanManageRestaurantSettings`). Resposta: `{"name","phone","address","cnpj","timezone","profile_complete"}`.

- [ ] **Step 1: Write the failing tests** in `test_profile.py`:
  - `test_cnpj_normalization`: `normalize_cnpj("11.222.333/0001-81") == "11222333000181"`; `"11222333000182"`, `"11111111111111"` e `"123"` levantam `ValidationError`; `normalize_cnpj("") == ""`.
  - `test_admin_updates_profile_and_audit_lists_fields`: PATCH `{"phone":"85 99999-0000","cnpj":"11.222.333/0001-81","timezone":"America/Fortaleza"}` retorna 200 com `cnpj == "11222333000181"`. O `AuditEvent` com `action="restaurant.profile_updated"` tem `metadata == {"fields": ["cnpj","phone","timezone"]}` (lista ordenada).
  - `test_invalid_timezone_is_rejected`: `"Mars/Base"` retorna 400 e nada muda.
  - `test_profile_permissions`: o gerente faz GET (200) mas não PATCH (403); o atendente faz GET (200) e PATCH (403); o PATCH negado não altera nada.
  - `test_profile_complete_flag`: falso para um restaurante criado só com nome; verdadeiro depois do PATCH com telefone, endereço e CNPJ.
- [ ] **Step 2: Run** `pytest apps/tenants/tests/test_profile.py -q`. Expected: FAIL (`normalize_cnpj` e a rota não existem).
- [ ] **Step 3: Implement** os campos, a migration (os restaurantes existentes recebem `"America/Sao_Paulo"`), os validadores (dígitos verificadores do CNPJ pelo algoritmo módulo 11, recusando os 14 dígitos iguais), a view de perfil, a chave `"fields"` (que já está na allowlist) e a rota `path("api/restaurant/", ...)`.
- [ ] **Step 4: Add the failing test** `test_provision_tenant_sets_timezone` em `test_provision_tenant.py` (o comando com `--timezone America/Manaus` grava esse fuso; sem a opção, grava `America/Sao_Paulo`; um fuso inválido gera `CommandError`). Run: FAIL. Implement. Run: PASS.
- [ ] **Step 5: Run** `pytest -q`. Expected: tudo PASS.
- [ ] **Step 6: Commit** `feat(tenants): restaurant profile, CNPJ validation and timezone`.

---

### Task 2: Núcleo de versionamento e área de regras de reserva

**Files:**
- Create: `apps/configuration/` (`apps.py`, `models/base.py`, `models/rules.py`, `areas/base.py`, `areas/rules.py`, `services/versioning.py`, `api/views.py`, `api/urls.py`, migrations)
- Modify: `config/settings/base.py` (`INSTALLED_APPS += "apps.configuration.apps.ConfigurationConfig"`), `config/urls.py` (`path("api/config/", include("apps.configuration.api.urls"))`), `apps/tenants/permissions.py`, `apps/audit/services.py`
- Test: `apps/configuration/tests/conftest.py`, `tests/test_versioning.py`, `tests/test_rules_area.py`, `tests/test_config_api.py`

**Interfaces:**
- Produces:
  - `apps.tenants.permissions.CanViewConfiguration`: `allowed_roles = {"admin","manager"}`.
  - **`AreaVersion` (abstrato).** Campos:
    - `restaurant` (FK `Restaurant`, CASCADE, `related_name="+"`);
    - `status` (`draft`/`published`/`archived`);
    - `number` (`PositiveIntegerField`, nulo enquanto rascunho);
    - `created_by` e `published_by` (FK `User`, `SET_NULL`, nulos);
    - `created_at`, `published_at`.

    Usa `objects = TenantScopedQuerySet.as_manager()`.
  - `version_constraints(prefix: str) -> list[UniqueConstraint]`, aplicada no `Meta.constraints` de cada versão concreta. São três constraints: um `draft` por restaurante, um `published` por restaurante, e `(restaurant, number)` único quando `number` não é nulo.
  - **`ReservationRulesVersion(AreaVersion)`.** Campos `total_capacity`, `max_reservations_per_slot`, `slot_interval_minutes`, `booking_window_minutes` e `late_tolerance_minutes`, todos `PositiveIntegerField(null=True)`.
  - **`Changes`.** Dataclass `(added: int, changed: int, removed: int)` com `as_dict()` e `is_empty`.
  - **Classe base `Area`.**
    - Atributos: `slug: str` e `version_model`.
    - Métodos: `content_serializer` (classe DRF usada no PUT), `serialize(version) -> dict`, `write(version, content: dict) -> None` (substitui todo o conteúdo do rascunho), `copy(source, target) -> None`, `flatten(content: dict) -> dict[str, object]`, `publish_errors(version) -> list[str]` e `warnings(version) -> list[str]` (padrão `[]`).
    - Registro: `AREAS: dict[str, Area]` e `get_area(slug) -> Area` (levanta `Http404`).
  - `diff(old: dict | None, new: dict, area) -> Changes`. Usa `area.flatten` e compara chaves: chave só no novo conta como `added`, só no antigo como `removed`, nos dois com valor diferente como `changed`.
  - **`services.versioning`**, com toda escrita sob `Restaurant.objects.select_for_update()` do tenant:
    - `get_draft(area, restaurant)` e `published_version(area, restaurant)`, que devolvem a versão ou `None`;
    - `start_draft(area, user) -> tuple[version, bool]`: copia a versão publicada ou começa vazia; se já houver rascunho, devolve o existente com `False`;
    - `save_draft(area, user, content) -> version`;
    - `discard_draft(area, user) -> None`;
    - `publish_draft(area, user) -> version`;
    - `draft_changes(area, restaurant) -> Changes`;
    - `history(area, restaurant)`: queryset das versões publicadas e arquivadas, `-number`.

    Exceções: `NoDraft`, `NothingToPublish` e `PublishRejected(errors: list[str])`.
  - **Eventos de auditoria:**
    - `config.draft_created` e `config.draft_discarded`, com `{area}`;
    - `config.published`, com `{area, previous_number, number, added, changed, removed}`.

    A allowlist ganha `area`, `number`, `previous_number`, `added`, `changed` e `removed`.
  - **API**, com `<area>` limitado a `hours`, `reservation-rules`, `menu` e `knowledge`; outra área retorna 404:

    | Rota | Permissão | Resposta |
    |---|---|---|
    | `GET /api/config/<area>/` | `CanViewConfiguration` | `{"published": content\|null, "version": {"number","published_at","published_by"}\|null, "has_draft": bool}` |
    | `POST /api/config/<area>/draft/` | admin | 201 ao criar, 200 se já existia: `{"content","changes","warnings"}` |
    | `GET /api/config/<area>/draft/` | admin | o mesmo formato, ou 404 |
    | `PUT /api/config/<area>/draft/` | admin | o mesmo formato; 400 com os erros do serializer; 404 sem rascunho |
    | `DELETE /api/config/<area>/draft/` | admin | 204, ou 404 |
    | `POST /api/config/<area>/publish/` | admin | 200 `{"number"}`; 400 `{"detail","errors"}`; 404 sem rascunho |
    | `GET /api/config/<area>/versions/` | admin | lista |
    | `GET /api/config/<area>/versions/<int:number>/` | admin | `{"number","published_at","published_by","content"}` |

    "admin" aqui é `CanManageRestaurantSettings`.
  - **Conteúdo da área `reservation-rules`.** São os cinco campos, cada um `int|null`.
    - `flatten` devolve os campos não nulos.
    - `publish_errors` dá uma mensagem por campo ausente ou menor que 1: `"Preencha <rótulo>."`. Os rótulos são "capacidade total", "limite de reservas por horário", "intervalo entre horários", "janela após a abertura" e "tolerância de atraso".
    - `NothingToPublish` (400, `"Não há alterações para publicar."`) ocorre quando já existe versão publicada e o diff está vazio.

- [ ] **Step 1: Write the failing tests.**
  - `conftest.py`: as fixtures `tenants`, `people` e `client_for` no padrão de `apps/identity/tests/test_employees_api.py`.
  - `test_versioning.py`, usando a área de regras:
    - `test_first_draft_starts_empty_and_publish_requires_all_rules`: o publish retorna 400 com cinco erros.
    - `test_publish_promotes_draft_and_archives_previous`: os números são 1 e depois 2; a versão 1 fica `archived`; o evento `config.published` tem `previous_number` 1, `number` 2 e `changed` 1.
    - `test_new_draft_copies_published_content`.
    - `test_draft_never_visible_as_published`: depois de salvar o rascunho com outros valores, `GET /api/config/reservation-rules/` ainda devolve os valores publicados.
    - `test_discard_keeps_published`.
    - `test_publish_without_changes_is_rejected`.
    - `test_single_draft_constraint`: criar no ORM um segundo `draft` para o mesmo restaurante levanta `IntegrityError`.
  - `test_config_api.py`, parametrizado nas quatro áreas: no estado inicial, todas as quatro respondem a GET sem quebrar. Nesta task as três outras áreas ainda não existem, então o teste vê só `reservation-rules`; as Tasks 3 a 5 ampliam a parametrização.
    - `test_attendant_gets_403_everywhere`: as oito rotas retornam 403, e o mecanismo do E1 registra `authorization.denied`.
    - `test_manager_reads_published_only`: o gerente recebe 200 no GET publicado e 403 em draft, publish e versions.
    - `test_foreign_tenant_content_not_visible`: o tenant B publica; o admin do tenant A recebe `published: null`. `versions/1/` do tenant B pedido pelo admin do tenant A retorna 404.
    - `test_unknown_area_404`.
  - `test_concurrent_publish_keeps_single_published_version`: marcado `@pytest.mark.django_db(transaction=True)` e pulado fora do PostgreSQL. Duas threads publicam o mesmo rascunho; uma recebe sucesso e a outra `NoDraft`; existe exatamente uma versão `published`.
- [ ] **Step 2: Run** `pytest apps/configuration -q`. Expected: FAIL (o app não existe).
- [ ] **Step 3: Implement** os modelos, a migration, `Area`, o registro, `services.versioning` (com `select_for_update` no `Restaurant` antes de ler ou criar o rascunho e no publish), as views e as rotas. A permissão de escrita é `CanManageRestaurantSettings` para todas as áreas.
- [ ] **Step 4: Run** `pytest apps/configuration -q` e depois `pytest -q`. Expected: PASS. Rode o teste concorrente também no PostgreSQL do Compose (comando em `docs/operations/local-development.md`). Expected: PASS.
- [ ] **Step 5: Commit** `feat(configuration): versioning core and reservation rules area`.

---

### Task 3: Área de horários, exceções e feriados nacionais

**Files:**
- Create: `models/hours.py`, `areas/hours.py`, `services/clock.py`, `services/read.py` (funções de horário e de reservas), migration
- Modify: `backend/pyproject.toml` (`"holidays>=0.60,<1.0"`), `areas/rules.py` (warnings)
- Test: `tests/test_hours_area.py`, `tests/test_read_contract.py`

**Interfaces:**
- Consumes: Task 2 (`Area`, `AreaVersion`, `version_constraints`, `services.versioning`).
- Produces:
  - **Modelos.**
    - `HoursVersion(AreaVersion)`.
    - `WeeklyPeriod(version FK, weekday 0–6 com 0 = segunda, opens_at TimeField, closes_at TimeField)`, com `CheckConstraint(closes_at > opens_at)`.
    - `DateException(version FK, date, closed: bool, note CharField(120, blank))`, com `(version, date)` único.
    - `ExceptionPeriod(exception FK, opens_at, closes_at)`, com a mesma check constraint.
  - **Conteúdo:**
    ```json
    {"weekly": [{"weekday": 0, "opens_at": "12:00", "closes_at": "15:00"}],
     "exceptions": [{"date": "2026-12-25", "closed": true, "periods": [], "note": "Natal"}]}
    ```
  - **Validação no PUT (400, nada é gravado):**
    - `closes_at > opens_at`;
    - nenhuma sobreposição de períodos no mesmo dia ou na mesma exceção (períodos encostados, como 15:00/15:00, são permitidos);
    - `closed: true` exige `periods` vazio, e `closed: false` exige ao menos um período;
    - datas de exceção não se repetem.
  - `publish_errors`: nenhum. Publicar com todos os dias fechados é permitido.
  - `flatten`: `{"weekly:<d>": [(abre, fecha), ...] ordenado}` e `{"exception:<date>": (closed, períodos ordenados, note)}`.
  - **`services.clock`:** `local_now(restaurant, now=None) -> datetime` e `local_today(restaurant, now=None) -> date`, ambos com `ZoneInfo(restaurant.timezone)`.
  - **`services.read`:**
    - `EffectiveDay`, dataclass frozen com `date`, `periods: tuple[tuple[time, time], ...]`, `source: Literal["weekly","exception"]` e `holiday: str | None`.
    - `effective_hours(restaurant, day: date) -> EffectiveDay | None`. Devolve `None` sem versão publicada. Uma exceção prevalece; sem exceção, vale a semana padrão. `holiday` traz o nome do feriado nacional mesmo quando a semana padrão é aplicada.
    - `national_holidays(year: int) -> dict[date, str]`, com `holidays.country_holidays("BR", years=year)` só na categoria padrão: sem Carnaval e sem Corpus Christi, que no pacote são opcionais. Os feriados são calculados na leitura, não gravados.
    - `published_reservation_rules(restaurant) -> dict | None` e `reservations_enabled(restaurant) -> bool`, que exige horários **e** regras publicados.
  - `GET /api/config/hours/holidays/?year=YYYY` (`CanViewConfiguration`) devolve `[{"date","name"}]`. O ano padrão é o atual; se faltar ou for inválido, usa o atual.
  - **Aviso das regras.** `areas/rules.warnings` devolve `"A janela após a abertura (N min) é maior que o período de funcionamento mais curto (M min)."` quando a janela do rascunho é maior que o menor período publicado, contando semana padrão e exceções.

- [ ] **Step 1: Write the failing tests.**
  - `test_overlapping_periods_rejected_and_draft_unchanged`: salvar um rascunho válido; depois um PUT com 12:00–15:00 e 14:00–16:00 na segunda retorna 400; um GET do rascunho mostra o conteúdo anterior.
  - `test_crossing_midnight_rejected`: 22:00–01:00 retorna 400.
  - `test_closed_exception_with_periods_rejected`.
  - `test_all_closed_week_can_be_published`.
  - `test_exception_overrides_weekly_and_holiday`. Natal de 2026 cai numa sexta, com a semana padrão abrindo 12:00–15:00 às sextas:
    - sem exceção, `effective_hours` devolve os períodos da semana padrão, `source "weekly"` e `holiday "Natal"` (o nome exato vem do pacote; afirme `holiday is not None`);
    - com uma exceção `closed`, devolve `periods == ()` e `source "exception"`.
  - `test_two_periods_same_day`: 12:00–15:00 e 19:00–23:00, na ordem.
  - `test_effective_hours_none_without_published_version`: um rascunho existe e mesmo assim o resultado é `None`.
  - `test_national_holidays_excludes_optional`: `date(2026,4,21)` (Tiradentes) está presente; `date(2026,2,17)` (Carnaval) e `date(2026,6,4)` (Corpus Christi) não.
  - `test_reservations_enabled_requires_both_areas`: os quatro cenários de publicado e não publicado.
  - `test_rules_warning_when_window_exceeds_shortest_period`.
  - Estender `test_config_api.py` com a área `hours`.
- [ ] **Step 2: Run** `pytest apps/configuration -q`. Expected: FAIL.
- [ ] **Step 3: Implement** a área, os modelos e a migration, o clock, o read e a rota de feriados. Instalar `holidays` no venv: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`.
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(configuration): opening hours, date exceptions and national holidays`.

---

### Task 4: Área de cardápio e disponibilidade do dia

**Files:**
- Create: `models/menu.py`, `areas/menu.py`, `api/menu_availability.py`, migration
- Modify: `services/read.py`, `api/urls.py` (a rota de disponibilidade vem **antes** do padrão genérico `<area>/`), `apps/audit/services.py`
- Test: `tests/test_menu_area.py`

**Interfaces:**
- Consumes: Task 2 (núcleo) e Task 3 (`local_today`).
- Produces:
  - **Modelos.**
    - `MenuVersion(AreaVersion)`.
    - `MenuCategory(version FK, key UUIDField, name CharField(120), position PositiveIntegerField)`, com `(version, key)` único.
    - `MenuItem(version FK, category FK, key UUIDField, name CharField(160), description TextField(blank), price_cents PositiveIntegerField(null), position)`, com `(version, key)` único e `CheckConstraint(price_cents IS NULL OR price_cents > 0)`.
    - `MenuItemUnavailability(restaurant FK, item_key UUID, unavailable_on DateField, marked_by FK SET_NULL, created_at)`, com `(restaurant, item_key, unavailable_on)` único e `TenantScopedQuerySet`.
  - **Conteúdo:**
    ```json
    {"categories": [{"key": "uuid|null", "name": "Bebidas", "position": 0,
      "items": [{"key": "uuid|null", "name": "Suco", "description": "", "price_cents": 900, "position": 0}]}]}
    ```
    Chave `null` significa item ou categoria novos: o servidor atribui `uuid4`. Uma chave existente é mantida entre versões. `copy` preserva as chaves.
  - **Validação no PUT:**
    - nomes não vazios;
    - `price_cents` nulo ou maior ou igual a 1;
    - nenhuma chave repetida no rascunho, entre categorias e entre itens;
    - uma chave enviada que não existe no rascunho atual nem em nenhuma versão do restaurante retorna 400 ("Item desconhecido"). Isso impede adotar a chave de outro tenant.
  - `flatten`: `category:<key>` → `(name, position)` e `item:<key>` → `(name, description, price_cents, category_key, position)`.
  - `POST /api/config/menu/items/<uuid:item_key>/availability/` com body `{"available": bool}` (`CanManageMenu`). Devolve 200 `{"item_key","available"}`, ou 404 se a chave não estiver na versão publicada do tenant.
    - `available: false` cria o registro para `local_today` (idempotente).
    - `available: true` apaga o registro de hoje.
    - Grava `menu.item_availability_changed` com `{item_key, available}`; a allowlist ganha `item_key` e `available`.
  - **Leitura:**
    - `published_menu(restaurant, now=None) -> list[dict] | None`. Cada categoria vem com `items`, e cada item tem `key`, `name`, `description`, `price_cents`, `included_in_rodizio` (igual a `price_cents is None`) e `available`.
    - O `GET /api/config/menu/` acrescenta `available` a cada item publicado.

- [ ] **Step 1: Write the failing tests.**
  - `test_new_items_get_keys_and_keys_survive_publish`.
  - `test_item_without_price_is_included_in_rodizio`.
  - `test_zero_or_negative_price_rejected_and_draft_unchanged`.
  - `test_duplicate_key_rejected`.
  - `test_foreign_item_key_rejected_in_put`: uma chave do cardápio do tenant B, enviada no PUT do tenant A, retorna 400.
  - `test_sold_out_resets_at_local_midnight`:
    - restaurante em `America/Sao_Paulo`; marcar indisponível com o relógio em `2026-12-03T02:30Z`, que é 23:30 do dia 2 no horário local;
    - `published_menu(now=2026-12-03T02:45Z)` mostra `available False`;
    - `published_menu(now=2026-12-03T03:05Z)`, já 00:05 do dia 3 no horário local, mostra `available True`;
    - use `services.clock` com `now` injetado.
  - `test_availability_requires_published_item_of_own_tenant`: uma chave do tenant B, ou uma que só existe em rascunho, retorna 404.
  - `test_availability_is_admin_only_and_audited`: o gerente recebe 403; o admin gera o evento.
  - `test_unpublished_draft_items_not_in_published_menu`.
  - Estender `test_config_api.py` com a área `menu`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(configuration): manual menu with stable item keys and daily availability`.

---

### Task 5: Área de base de conhecimento e checklist de primeiros passos

**Files:**
- Create: `models/knowledge.py`, `areas/knowledge.py`, `api/status.py`, migration
- Modify: `services/read.py`, `api/urls.py`
- Test: `tests/test_knowledge_area.py`, `tests/test_status.py`

**Interfaces:**
- Consumes: Tasks 1 a 4.
- Produces:
  - **Modelos.**
    - `KnowledgeVersion(AreaVersion)`.
    - `KnowledgeSection(version FK, category, text TextField)`, com `(version, category)` único. `category` aceita `location`, `contact`, `parking`, `payment_methods`, `rodizio` e `additional_info`.
    - `FaqEntry(version FK, key UUID, question CharField(300), answer TextField, position)`, com `(version, key)` único.
  - **Conteúdo:**
    ```json
    {"sections": {"location": "", "contact": "", "parking": "", "payment_methods": "", "rodizio": "", "additional_info": ""},
     "faqs": [{"key": "uuid|null", "question": "", "answer": "", "position": 0}]}
    ```
    - Uma seção vazia não é gravada.
    - Uma FAQ exige pergunta e resposta não vazias.
    - As regras de chave de FAQ seguem as das chaves do cardápio.
  - `flatten`: `section:<cat>` → texto, só para seções não vazias, e `faq:<key>` → `(question, answer, position)`.
  - `published_knowledge(restaurant) -> dict | None`, no mesmo formato do conteúdo.
  - `GET /api/config/status/` (`CanManageRestaurantSettings`) devolve:
    ```json
    {"profile_complete": true,
     "areas": {"hours": {"published": true, "has_draft": false}, "reservation-rules": {...}, "menu": {...}, "knowledge": {...}},
     "reservations_enabled": true}
    ```

- [ ] **Step 1: Write the failing tests.**
  - `test_sections_and_faqs_round_trip`.
  - `test_empty_faq_rejected`.
  - `test_published_knowledge_ignores_draft`.
  - `test_status_reflects_publications`: o estado inicial é todo falso; depois de publicar horários e regras, `reservations_enabled` fica verdadeiro.
  - `test_status_admin_only`.
  - Estender `test_config_api.py` com a área `knowledge`. Agora as quatro áreas são exercitadas nos testes de permissão e isolamento.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q`, `ruff check .` e `python manage.py makemigrations --check --dry-run`. Expected: tudo PASS e sem migrations pendentes.
- [ ] **Step 5: Commit** `feat(configuration): knowledge base area and setup status`.

---

### Task 6: Frontend — base comum, perfil, regras de reserva e checklist

**Files:**
- Modify: `frontend/src/api/client.ts` (`Method` passa a aceitar `"PUT" | "DELETE"`; uma resposta 204 devolve `null`), `frontend/src/App.tsx` (rotas e navegação), `frontend/src/test-utils.tsx` (exportar `attendantUser`)
- Create: `frontend/src/config/types.ts`, `useVersionedArea.ts`, `DraftToolbar.tsx`, `VersionHistory.tsx`, `pages/RestaurantProfilePage.tsx`, `pages/ReservationRulesPage.tsx`, `pages/SetupChecklist.tsx`
- Test: `frontend/src/config/__tests__/DraftToolbar.test.tsx`, `pages/__tests__/ReservationRulesPage.test.tsx`, `pages/__tests__/RestaurantProfilePage.test.tsx`, `pages/__tests__/SetupChecklist.test.tsx`

**Interfaces:**
- Consumes: a API das Tasks 1 a 5.
- Produces:
  - `type AreaSlug = "hours" | "reservation-rules" | "menu" | "knowledge"`; `interface Changes { added: number; changed: number; removed: number }`; `interface VersionInfo { number: number; published_at: string; published_by: string | null }`.
  - **`useVersionedArea<C>(area)`** devolve:
    - estado: `published: C | null`, `version`, `draft: { content: C; changes: Changes; warnings: string[] } | null`, `loading`, `error: string | null`;
    - ações: `startDraft()`, `saveDraft(content: C)`, `discardDraft()`, `publish()` (que devolve `string[]` de erros, vazio quando dá certo) e `reload()`.

    Ao montar, faz `GET /api/config/<area>/`. Se `has_draft` for verdadeiro e o usuário for admin, faz também `GET .../draft/`.
  - **`<DraftToolbar>`.** Props: `changes`, `onPublish`, `onDiscard`, `busy` e `errors: string[]`.
    - Quando há alterações, mostra um `role="status"` com o texto "Alterações não publicadas: N adicionadas, N alteradas, N removidas".
    - O botão "Publicar" abre uma confirmação inline ("Publicar estas alterações?", com os botões "Confirmar publicação" e "Cancelar").
    - O botão "Descartar rascunho" tem uma confirmação equivalente ("Confirmar descarte").
    - Os erros aparecem em `role="alert"`.
  - `<VersionHistory area>`: um botão "Histórico" que carrega `versions/` e lista "Versão N — data — autor".
  - **Rotas e menu de navegação:**
    - `/restaurante` para todos; os campos ficam somente leitura para quem não é admin;
    - `/regras-de-reserva` para admin e gerente; o gerente vê só a versão publicada;
    - a navegação mostra "Restaurante", "Horários", "Regras de reserva", "Cardápio" e "Base de conhecimento" para admin e gerente.
  - **Checklist na `HomePage` (somente admin)**, alimentado por `/api/config/status/`. Itens: "Dados do restaurante", "Horários", "Regras de reserva", "Cardápio" e "Base de conhecimento". Cada um mostra "Concluído", "Rascunho não publicado" ou "Pendente", com um link para a tela.

- [ ] **Step 1: Write the failing tests** (com `mockApi` e `renderApp` de `test-utils.tsx`):
  - `DraftToolbar.test.tsx`: publicar exige confirmação, e `onPublish` só é chamado depois de "Confirmar publicação"; os erros aparecem em `alert`.
  - `ReservationRulesPage.test.tsx`:
    - o admin sem rascunho vê os valores publicados e o botão "Editar";
    - "Editar" faz POST `draft/`;
    - salvar faz PUT com os cinco campos como números;
    - publicar com 400 mostra as mensagens de `errors`;
    - o aviso de `warnings` aparece;
    - o gerente não vê "Editar".
  - `RestaurantProfilePage.test.tsx`: o admin envia um PATCH com os campos alterados; o gerente vê os campos desabilitados.
  - `SetupChecklist.test.tsx`: os três estados e os links.
- [ ] **Step 2: Run** `npm test` em `frontend/`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): versioned area toolkit, profile, reservation rules and setup checklist`.

---

### Task 7: Frontend — horários, cardápio e base de conhecimento

**Files:**
- Create: `pages/HoursPage.tsx`, `pages/MenuPage.tsx`, `pages/KnowledgePage.tsx`
- Modify: `App.tsx`
- Test: `pages/__tests__/HoursPage.test.tsx`, `MenuPage.test.tsx`, `KnowledgePage.test.tsx`

**Interfaces:**
- Consumes: Task 6 (`useVersionedArea`, `DraftToolbar`, `VersionHistory`) e a API das Tasks 3 a 5.
- Produces: as rotas `/horarios`, `/cardapio` e `/base-de-conhecimento` (admin edita; gerente só lê).

- [ ] **Step 1: Write the failing tests.**
  - **`HoursPage`:**
    - o admin adiciona um segundo período na segunda (rótulos "Abre" e "Fecha") e o PUT leva os dois períodos;
    - um erro de sobreposição devolvido pelo servidor (400) aparece em `alert`;
    - os feriados do ano aparecem na lista "Feriados nacionais";
    - criar uma exceção "Fechado o dia todo" envia `closed: true` com `periods: []`.
  - **`MenuPage`:**
    - um item com preço "9,00" é enviado como `price_cents: 900`;
    - um item sem preço aparece como "Incluído no rodízio";
    - o interruptor "Acabou hoje" de um item publicado faz POST em `items/<key>/availability/` com `{available:false}` e não exige publicação;
    - o gerente vê o cardápio sem os controles de edição e sem o interruptor.
  - **`KnowledgePage`:** o admin edita a seção "Estacionamento" e adiciona uma FAQ, e o PUT leva as duas; o gerente lê sem editar; o atendente acessando `/base-de-conhecimento` é redirecionado para `/`.
- [ ] **Step 2: Run** `npm test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use campos `type="time"` para os horários. O preço é digitado como texto em reais com vírgula ou ponto e convertido para centavos inteiros; texto inválido mostra um erro e bloqueia o envio.
- [ ] **Step 4: Run** `npm test` e `npm run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): opening hours, menu and knowledge base screens`.

---

### Task 8: Verificação integrada e documentação

**Files:**
- Modify: `scripts/e2e-walkthrough.sh`, `docs/operations/local-development.md`, `docs/architecture/adr-0001-stack-and-tenant-isolation.md`, `docs/superpowers/handoffs/` (um handoff novo)
- Test: o próprio roteiro ponta a ponta

**Interfaces:**
- Consumes: tudo o que foi entregue antes.

- [ ] **Step 1: Estender o roteiro ponta a ponta** com as checagens abaixo, sempre pelo proxy do Vite:
  - o admin do restaurante Alfa publica as regras: um publish com campos faltando retorna 400, e depois do preenchimento retorna 200;
  - ele publica horários com dois períodos, e um cardápio com uma bebida com preço e uma carne sem preço;
  - marca a bebida como "acabou hoje";
  - o gerente lê o cardápio publicado (200) e recebe 403 ao tentar criar um rascunho;
  - o admin do restaurante Beta recebe `published: null` no cardápio;
  - `status` mostra `reservations_enabled: true` para o Alfa.
- [ ] **Step 2: Run** `docker compose up -d --build` e depois `bash scripts/e2e-walkthrough.sh`. Expected: `RESULT: 0 failure(s)`.
- [ ] **Step 3: Run as checagens do CI** no container, com PostgreSQL novo. Expected: `makemigrations --check` limpo, pytest todo PASS (incluindo o teste concorrente), ruff e pip-audit limpos.
- [ ] **Step 4: Documentar:**
  - no guia de operação: o fluxo de rascunho e publicação, as áreas, `--timezone` no `provision_tenant` e o pacote `holidays`;
  - no ADR: o versionamento por área, os feriados só nacionais e o "acabou hoje" diário;
  - um handoff com o estado do trabalho.
- [ ] **Step 5: Commit** `docs: E2 operations guide, walkthrough and handoff`.

---

## Self-review

- **Cobertura da spec:**
  - perfil e fuso horário: Task 1;
  - regras comuns (um rascunho por área, publicar com bloqueio, histórico, descartar, auditoria, permissões): Task 2;
  - horários com períodos múltiplos, exceções, feriados nacionais sem efeito e exceção que prevalece: Task 3;
  - regras de reserva com cinco valores maiores que zero e aviso de janela: Tasks 2 e 3;
  - reservas indisponíveis sem horários e regras publicados: Task 3;
  - cardápio com preço opcional, item incluído no rodízio, chaves estáveis e "acabou hoje" diário: Task 4;
  - base de conhecimento sem duplicar horários: Task 5;
  - checklist: Tasks 5 e 6;
  - contrato de leitura: Tasks 3 a 5;
  - telas, com o gerente em modo leitura: Tasks 6 e 7.
- **Fora do escopo, sem tarefa:** restauração de versões, importação de cardápio, feriados estaduais e municipais e a tela "Atendente virtual".
- **Decisões do plano que a spec deixou ao builder:**
  - app único `apps.configuration`;
  - fuso padrão `America/Sao_Paulo`;
  - período que atravessa a meia-noite é recusado;
  - pacote `holidays` só com a categoria padrão;
  - edição da área inteira via PUT;
  - publicar sem alterações é recusado.

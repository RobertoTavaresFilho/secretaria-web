# Fundação, identidade e tenant — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Entregar a fundação executável da Secretaria Web e autenticação com autorização e isolamento seguro entre restaurantes.

**Architecture:** Monólito modular em monorepo. A API Django REST Framework usa PostgreSQL e sessão web HttpOnly; React/TypeScript consome a API no mesmo site. Tenant vem da associação autenticada do usuário e é aplicado no servidor em toda consulta e comando.

**Tech Stack:** React + TypeScript + Vite; Python + Django + Django REST Framework; PostgreSQL; Redis/Celery preparados para tarefas assíncronas futuras; Docker Compose; GitHub Actions como pipeline inicial (call técnica, confirmar se o repositório remoto usar outro provedor).

**Spec:** `docs/superpowers/specs/2026-12-02-fundacao-identidade-tenant-design.md` e `PRD_Secretaria_Web_v1_4_MVP.md` (RF-AUTH-001 a 010, RF-TEN-001 a 006, §§7 a 9, épicos E0/E1).

## Global Constraints

- A autenticação exige e-mail globalmente único e senha; senhas nunca são armazenadas em texto puro.
- Um usuário pertence a um restaurante nesta primeira versão; o tenant é derivado da associação autenticada, nunca de `tenant_id` enviado pelo cliente ou pela IA.
- Um novo login invalida a sessão anterior do mesmo funcionário; usuário e administrador podem encerrar sessões.
- Autorização ocorre no backend e segue a matriz inicial de permissões do PRD; não adicionar capacidades às linhas pendentes.
- Entidades de restaurante, consultas, comandos e eventos de auditoria são sempre escopados por tenant.
- Segredos não entram no repositório nem em logs; logs evitam dados pessoais não necessários.
- Não incluir cadastro público, painel de superadministrador, WhatsApp, IA, reservas ou funcionalidades comerciais.
- Convites de funcionários usam link de uso único para criação de senha.

## Review Focus

- Login com e-mail ausente, malformado ou senha incorreta deve falhar sem revelar se a conta existe; coberto na tarefa 5.
- Uma sessão antiga, mesmo com cookie previamente emitido, deve ser recusada depois de novo login ou logout; coberto na tarefa 5.
- Tentativa de acessar objeto de outro tenant por URL/ID deve negar acesso sem ler ou alterar o objeto; coberto na tarefa 6.
- Um convite expirado ou já consumido não pode ativar conta nem definir senha novamente; coberto na tarefa 4.
- Operação sensível negada por perfil não deve produzir alteração nem evento de sucesso; coberto nas tarefas 3 e 7.

---

## Estrutura de arquivos planejada

- `backend/manage.py`, `backend/config/`: configuração Django por ambiente, URLs e inicialização.
- `backend/apps/tenants/`: modelo do restaurante e contexto/escopo de tenant.
- `backend/apps/identity/`: usuário, vínculo único com restaurante, autenticação, sessão, convite, recuperação de senha e permissões.
- `backend/apps/audit/`: registro append-only de eventos sensíveis.
- `backend/tests/`: testes de API, permissões, sessão e isolamento.
- `frontend/src/`: cliente HTTP, estado de autenticação, rotas protegidas, login e usuários.
- `frontend/tests/`: testes de componentes e fluxos de autenticação.
- `compose.yaml`, `.env.example`: serviços locais e configuração não secreta.
- `.github/workflows/ci.yml`: verificações de backend e frontend em pull requests.
- `docs/architecture/adr-0001-stack-and-tenant-isolation.md`: decisão arquitetural validada.
- `docs/operations/`: execução local, migrações e procedimentos de backup/restauração.

### Task 1: Registrar arquitetura e iniciar o monorepo

**Files:**
- Create: `docs/architecture/adr-0001-stack-and-tenant-isolation.md`
- Create: `backend/pyproject.toml`, `backend/manage.py`, `backend/config/settings/base.py`, `backend/config/urls.py`
- Create: `frontend/package.json`, `frontend/vite.config.ts`, `frontend/src/main.tsx`, `frontend/src/App.tsx`
- Create: `.gitignore`, `.editorconfig`

**Interfaces:**
- Produces: módulos Django `tenants`, `identity`, `audit`; frontend React montado em `#root`; decisão registrada para monólito modular, PostgreSQL compartilhado/schema compartilhado, `tenant_id` e sessão HttpOnly.

- [x] Escrever o ADR com decisão, contexto, consequências e limites, incluindo RLS como defesa adicional a avaliar antes de ativar.
- [x] Criar o teste de fumaça do backend que importa a configuração Django e responde `200` no endpoint `/api/health/`.
- [x] Criar o teste de fumaça frontend que monta `App` e encontra o título acessível `Secretária Web`.
- [x] Inicializar Django e Vite com a estrutura descrita e disponibilizar os dois endpoints/telas mínimas.
- [x] Executar `cd backend; python manage.py check` e `cd frontend; npm run build`; ambos devem terminar sem erros.

### Task 2: Ambiente local, banco, pipeline e observabilidade básica

**Files:**
- Create: `compose.yaml`, `.env.example`
- Create: `.github/workflows/ci.yml`
- Modify: backend/pyproject.toml and frontend/package.json for dependency audit/static analysis tooling
- Create: `backend/config/settings/development.py`, `backend/config/settings/test.py`
- Create: `backend/config/logging.py`, `docs/operations/local-development.md`, `docs/operations/database-backup.md`

**Interfaces:**
- Consumes: projetos backend e frontend da Task 1.
- Produces: PostgreSQL e Redis locais; configuração carregada por ambiente; comandos locais documentados; CI executando verificações; logs JSON sem segredos.

- [ ] Escrever testes/config checks que falhem se `SECRET_KEY` de produção usar valor padrão, `DEBUG=True` fora do desenvolvimento ou senha de banco ausente.
- [ ] Executar `docker compose config`; esperado: configuração válida com PostgreSQL e Redis, sem valores secretos versionados.
- [ ] Configurar healthchecks e volumes persistentes para PostgreSQL/Redis e ligar o Django ao PostgreSQL por variáveis de ambiente.
- [ ] Adicionar configuração de logging estruturado com filtros para senhas, tokens, cookies e cabeçalhos de autorização.
- [ ] Documentar backup e restauração PostgreSQL com `pg_dump`/`pg_restore`, incluindo teste de restauração em banco local descartável.
- [ ] Configurar CI GitHub Actions para instalar dependências, aplicar migrations de teste, rodar testes backend/frontend e buildar frontend; incluir auditoria de dependências e análise estática conforme RNF-SEC-010. Resolver os avisos críticos/altos existentes que fizerem a pipeline falhar.

### Task 3: Modelo de tenant, usuário e associação

**Files:**
- Create: `backend/apps/tenants/{apps.py,models.py,migrations/}`
- Create: `backend/apps/identity/{apps.py,models.py,migrations/}`
- Create: `backend/apps/tenants/tests/test_models.py`
- Create: `backend/apps/identity/tests/test_models.py`

**Interfaces:**
- Produces: `Restaurant(id, name, slug, status, created_at)`; `User(email, password, is_active, ...)`; associação obrigatória `User.restaurant_id`; e-mail normalizado e único globalmente.

- [x] Escrever testes para criação de restaurante, unicidade global de e-mail (incluindo variação de maiúsculas/minúsculas) e impossibilidade de usuário sem restaurante.
- [x] Executar `cd backend; python -m pytest apps/tenants/tests/test_models.py apps/identity/tests/test_models.py -q`; esperado: testes falham antes dos modelos.
- [x] Implementar modelos Django, manager de usuário customizado, constraints de banco e migrações iniciais.
- [x] Rodar os testes novamente e `python manage.py makemigrations --check --dry-run`; esperado: testes passam e nenhuma migração pendente.

### Task 4: Provisionamento interno, convites e recuperação de senha

**Files:**
- Create: `backend/apps/identity/services/invitations.py`, `backend/apps/identity/services/password_reset.py`
- Create: `backend/apps/identity/management/commands/provision_tenant.py`
- Create: `backend/apps/identity/api/serializers.py`, `backend/apps/identity/api/views.py`, `backend/apps/identity/api/urls.py`
- Create: `backend/apps/identity/tests/test_invitations.py`, `backend/apps/identity/tests/test_password_reset.py`

**Interfaces:**
- `provision_tenant(name: str, slug: str, admin_email: str) -> User`: comando interno que cria tenant e primeira conta administrativa sem expor cadastro público.
- `POST /api/auth/invitations/`: administrador envia convite para funcionário com perfil permitido.
- `POST /api/auth/invitations/accept/`: aceita token de uso único, define senha e ativa usuário.
- `POST /api/auth/password-reset/` e `POST /api/auth/password-reset/confirm/`: fluxo seguro de redefinição.

- [x] Escrever testes para convite válido, expirado, reutilizado, revogado, associação ao tenant correto e perfil inválido.
- [x] Executar testes de convite e observar falha antes da implementação.
- [ ] Implementar token assinado, de uso único e com validade configurável (padrão técnico inicial: 24 horas); e-mail enviado pelo backend configurável, com backend local de desenvolvimento.
- [x] Escrever testes para recuperação válida e resposta indistinguível para e-mail existente/inexistente.
- [x] Implementar endpoints com rate limit configurável e sem revelar existência da conta.
- [x] Rodar testes de convite/recuperação; esperado: todos passam e token consumido não pode ser reutilizado.

### Task 5: Login, sessão única e logout

**Files:**
- Create: `backend/apps/identity/services/sessions.py`
- Modify: `backend/config/settings/base.py`, `backend/config/urls.py`
- Modify: `backend/apps/identity/api/views.py`, `backend/apps/identity/api/urls.py`
- Create: `backend/apps/identity/tests/test_sessions.py`, `backend/apps/identity/tests/test_authentication.py`

**Interfaces:**
- `POST /api/auth/login/`: valida credenciais, invalida sessão anterior e cria cookie de sessão HttpOnly/Secure em produção.
- `POST /api/auth/logout/`: invalida sessão corrente.
- `GET /api/auth/me/`: retorna identidade, tenant e perfil autenticados.

- [x] Escrever testes para login válido/inválido, cookie seguro, CSRF, sessão única, logout e recusa de sessão anterior.
- [x] Executar testes e observar falha antes da implementação.
- [x] Configurar Django session middleware e autenticação DRF compatível com cookie same-site e proteção CSRF; manter frontend e API no mesmo site.
- [x] Implementar rotação/revogação de sessão no login e logout e registrar dados técnicos mínimos de auditoria sem gravar segredo de sessão.
- [x] Rodar testes; esperado: sessão antiga falha após novo login e logout, sessão corrente acessa `/me/`.

**Checkpoint de execução (02/12/2026):** Tasks 1, 3 e 4 concluídas e verificadas; Task 5 está em RED, com os testes de login/sessão já escritos e falhando porque as rotas `/csrf/`, `/login/`, `/me/` e `/logout/` ainda não existem. Retomar pela implementação de sessão em `backend/apps/identity/`. A suíte mais recente antes da Task 5 tinha 21 testes backend passando; `manage.py check` e `makemigrations --check --dry-run` passaram. `npm test -- --run` (1 teste) e `npm run build` passaram. O Compose ainda não foi validado: o processo do Codex não encontra o comando `docker`, embora o usuário confirme que Docker está instalado e funcionando em seu ambiente.

### Task 6: Permissões no backend e isolamento de tenant

**Files:**
- Create: `backend/apps/tenants/context.py`, `backend/apps/tenants/permissions.py`, `backend/apps/tenants/querysets.py`
- Modify: `backend/apps/identity/api/views.py`, `backend/config/settings/base.py`
- Create: `backend/apps/tenants/tests/test_tenant_isolation.py`, `backend/apps/identity/tests/test_permissions.py`

**Interfaces:**
- `get_current_tenant(request) -> Restaurant`: exige usuário autenticado e retorna somente o restaurante associado.
- `TenantScopedQuerySet.for_user(user)`: filtra por `user.restaurant_id` e falha fechado se tenant não existir.
- Classes de permissão DRF para `admin`, `manager`, `attendant`, com permissões conforme §7 do PRD.

- [x] Escrever testes negativos com dois tenants para listar, obter, alterar e excluir IDs pertencentes ao outro tenant; escrever matriz positiva/negativa dos três perfis.
- [x] Executar testes e observar falha antes da implementação.
- [x] Implementar contexto e queryset escopado; não aceitar tenant de corpo, query string, header não autenticado ou parâmetro de ferramenta.
- [x] Aplicar permissões no backend; responder `404` para objeto fora do escopo e `403` para ação proibida no tenant atual.
- [x] Avaliar no ADR e implementar RLS somente se o contexto transacional e pooling garantirem isolamento; caso contrário, documentar decisão de adiamento e manter escopo obrigatório na aplicação.
- [x] Rodar testes de isolamento e permissões; esperado: nenhuma leitura/alteração cruzada e nenhuma ação proibida executada.

### Task 7: Auditoria de ações sensíveis

**Files:**
- Create: `backend/apps/audit/{apps.py,models.py,services.py,migrations/}`
- Modify: `backend/apps/identity/services/sessions.py`, `backend/apps/identity/api/views.py`
- Create: `backend/apps/audit/tests/test_audit_events.py`

**Interfaces:**
- `record_event(actor, tenant, action, target_type, target_id, metadata) -> AuditEvent`: grava evento com data/hora, resultado e tenant; metadata usa allowlist de campos.

- [x] Escrever testes para registrar criação/alteração de funcionário, convite, revogação de sessão e falha de autorização, sem senha, token, cookie ou payload pessoal excessivo.
- [x] Implementar modelo append-only via API de aplicação e serviço de auditoria; acesso de leitura fica restrito a administradores autorizados e não há endpoint de mutação.
- [x] Rodar testes; esperado: eventos identificam ator, tenant, ação e resultado, sem segredos.

### Task 8: Interface mínima de autenticação e administração de funcionários

**Files:**
- Create: `frontend/src/api/client.ts`, `frontend/src/auth/AuthProvider.tsx`, `frontend/src/auth/ProtectedRoute.tsx`
- Create: `frontend/src/pages/LoginPage.tsx`, `frontend/src/pages/AcceptInvitePage.tsx`, `frontend/src/pages/PasswordResetPage.tsx`, `frontend/src/pages/EmployeesPage.tsx`
- Create: `frontend/src/pages/__tests__/LoginPage.test.tsx`, `frontend/src/pages/__tests__/EmployeesPage.test.tsx`

**Interfaces:**
- `AuthProvider` consome `/api/auth/me/`, login e logout com credenciais same-origin e CSRF.
- `EmployeesPage` lista e convida usuários apenas se `/api/auth/me/` retornar perfil administrador.

- [x] Escrever testes acessíveis para login, erros, rota protegida, logout e ocultar/recusar administração para gerente/atendente.
- [x] Executar testes e observar falha antes de construir as telas.
- [x] Implementar páginas responsivas em português brasileiro com estados de carregamento, erro e vazio; incluir token de convite na página de criação de senha.
- [x] Rodar testes e `npm run build`; esperado: fluxos básicos cobertos e build sem erros.

### Task 9: Revisão integrada e documentação operacional

**Files:**
- Modify: `docs/operations/local-development.md`, `docs/operations/database-backup.md`
- Modify: `docs/architecture/adr-0001-stack-and-tenant-isolation.md`
- Modify: `.github/workflows/ci.yml`

- [x] Executar suíte backend com PostgreSQL real em container e suíte frontend.
- [x] Executar `docker compose up --build` e percorrer provisionamento interno, convite, primeiro acesso, login/logout, sessão única e isolamento com dois tenants.
- [x] Confirmar que pipeline CI executa os mesmos comandos e falha em teste quebrado ou migração inválida.
- [x] Atualizar documentação de execução, backup e restauração com comandos que foram verificados.
- [x] Registrar limitações restantes: hospedagem/provedor de e-mail, RLS se adiado, expiração definitiva de sessão e decisões pendentes do PRD.

## Self-review

- **Cobertura do design:** E0 (ADR, ambiente, CI, logs e backup) está nas tarefas 1–2; E1 (tenant, identidade, sessão, convites, recuperação, permissões, isolamento e auditoria) está nas tarefas 3–8; integração e operação estão na tarefa 9.
- **Decisões abertas:** provedor de nuvem e serviço real de e-mail permanecem fora do escopo; GitHub Actions é uma escolha inicial facilmente substituível se o repositório remoto exigir outro sistema.
- **Risco de escopo:** o PRD adia cadastro público e painel de superadministrador; o plano usa somente comando interno de provisionamento.
- **Limitação do workspace atual:** não há checkout Git nem código existente; antes da execução, a equipe deve inicializar/selecionar o repositório remoto e estabelecer isolamento de branch/worktree.

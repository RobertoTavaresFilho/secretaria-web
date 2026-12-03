# Handoff: fundação, identidade e isolamento por tenant

Branch atual: `codex/fundacao-identidade-tenant-resume`.

## Estado salvo

- Tasks 1, 3 e 4 foram concluídas anteriormente, conforme checkpoints do plano/ledger.
- Task 5 foi implementada nesta retomada: endpoints CSRF, login, `/me/` e logout; login exige CSRF; novo login revoga sessões anteriores do usuário. Serviço em `backend/apps/identity/services/sessions.py`.
- Verificação Task 5: testes específicos de sessão/autenticação, 5 passaram; suíte backend completa, 26 passaram; `manage.py check` sem problemas; `makemigrations --check --dry-run` sem alterações.
- Task 6 começou. Foram adicionados `tenants/context.py`, `tenants/querysets.py`, `tenants/permissions.py` e testes de isolamento/matriz de permissões. Os testes foram escritos e inicialmente falharam por módulos ausentes (RED); após implementar os módulos, os testes de permissão falharam porque os objetos simples dos próprios testes não tinham `restaurant_id`. A fixture foi ajustada, mas os testes ainda precisam ser executados novamente.
- O teste de isolamento de queryset cobre listagem, busca por ID, update e delete sem alcançar usuários de outro tenant. O contexto ignora `tenant_id` de query/header e deriva o tenant do usuário autenticado.

## Próximo passo

No diretório `backend`, executar:

```powershell
& 'C:\Users\ipoki\.codex\worktrees\3f35\Secretaria-Web\backend\.venv\Scripts\python.exe' -m pytest apps/tenants/tests/test_tenant_isolation.py apps/identity/tests/test_permissions.py -q
```

Corrigir qualquer falha real, depois executar a suíte backend completa, `manage.py check` e `makemigrations --check --dry-run`. Em seguida terminar a Task 6, revisar a decisão de RLS no ADR e continuar Tasks 7–9.

## Pendências conhecidas do plano

- Task 2 ainda precisa de verificação de Compose/PostgreSQL e da situação atual dos avisos de auditoria frontend. O checkpoint anterior registrou Docker indisponível neste ambiente.
- Não marcar a Task 6 como concluída até os testes ajustados e a verificação completa passarem.
- O ledger em `.superpowers/sdd/2026-12-02-fundacao-identidade-tenant/progress.md` contém notas antigas de retomada que dizem `main`; a branch atual correta é a indicada acima. Use este handoff mais recente como estado atual.

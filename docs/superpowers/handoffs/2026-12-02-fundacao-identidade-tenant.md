# Handoff: fundação, identidade e isolamento por tenant

Branch: `codex/fundacao-identidade-tenant-resume` (base: `main`).

## Estado atual

- Tasks 1 a 9 do plano `docs/superpowers/plans/2026-12-02-fundacao-identidade-tenant.md` estão concluídas e commitadas. A lacuna da Task 4 (`provision_tenant`) também foi fechada.
- Verificações:
  - backend: 64 testes passando, inclusive contra PostgreSQL novo no Compose;
  - frontend: 15 testes passando e build OK;
  - ruff e pip-audit limpos;
  - roteiro ponta a ponta `bash scripts/e2e-walkthrough.sh` com 38/38 checagens;
  - teste de backup e restauração com contagens iguais.
- Ledger com todas as decisões (`Ruling:`): `.superpowers/sdd/2026-12-02-fundacao-identidade-tenant/progress.md`. Ele não é versionado; existe apenas nesta máquina.

## Próximo passo: revisão final da branch

Executar a revisão final do skill `superpowers:executing-plans`:

1. Gerar o pacote de revisão com `review-package` do skill `subagent-driven-development` para o intervalo `git merge-base main HEAD`..`HEAD`.
2. Despachar um revisor com contexto novo (modelo mais capaz). Entregar a ele:
   - o pacote;
   - o plano;
   - a spec (`docs/superpowers/specs/2026-12-02-fundacao-identidade-tenant-design.md`);
   - a seção "Review Focus" do plano, literalmente;
   - as linhas `Ruling:` do ledger.
3. Reclassificar os achados pelo efeito para quem usa o sistema.
   - Critical e Important: uma única rodada de correções, cada uma com teste que falha antes (RED) e passa depois (GREEN), e a suíte inteira verde no fim.
   - Minor: registrar no ledger como `Final: minor (deferred)`.
4. Concluir com `superpowers:finishing-a-development-branch`.

## Como rodar as verificações

- Backend, fora do Docker, com o venv do worktree Codex:
  `& 'C:\Users\ipoki\.codex\worktrees\3f35\Secretaria-Web\backend\.venv\Scripts\python.exe' -m pytest -q`, executado em `backend/`.
- Backend no PostgreSQL do Compose e roteiro ponta a ponta: ver `docs/operations/local-development.md`.
- Frontend: `npm test` e `npm run build`, executados em `frontend/`.

## Pendências conhecidas, fora da revisão

- O CI ainda não rodou no GitHub (não houve push).
- Avisos de auditoria do Vitest/tinypool nas dependências de desenvolvimento do frontend.
- Limitações registradas no ADR-0001: RLS adiado, auditoria sem proteção no banco, expiração de sessão no padrão do Django.
- O banco local do Compose contém dados de teste: usuário `admin@demo.local` e os restaurantes Alfa e Beta do roteiro.

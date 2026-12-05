# Handoff: configuração operacional do restaurante (E2)

## Estado

- E0/E1 concluídos e mergeados em `main` no GitHub (PR #1, merge `148c5e5`). Repositório privado: `RobertoTavaresFilho/secretaria-web`.
- Spec do E2 aprovada pelo responsável do produto: `docs/superpowers/specs/2026-12-03-configuracao-operacional-restaurante-design.md`.
- Plano do E2 escrito e **ainda não revisado pelo responsável do produto**: `docs/superpowers/plans/2026-12-03-configuracao-operacional-restaurante.md` (8 tarefas: 5 de backend, 2 de frontend, 1 de verificação e documentação).
- Spec e plano estão commitados no `main` local e ainda não foram enviados ao GitHub.

## Próximo passo

1. O responsável do produto revisa o plano e escolhe a forma de execução: subagent-driven ou nativa (executing-plans).
2. Criar a branch do E2 a partir de `main` antes de executar.

## Como rodar as verificações

- Backend: `backend\.venv\Scripts\python.exe -m pytest -q`, executado em `backend/`. O venv é próprio do repositório, com Python 3.11; o worktree do Codex foi removido.
- Backend em PostgreSQL e roteiro ponta a ponta: ver `docs/operations/local-development.md`.
- Frontend: `npm test` e `npm run build`, executados em `frontend/`.

## Pendências fora do E2

- Achados menores adiados na revisão final do E0/E1: sessão por varredura de tabela, login sem IP/user-agent na auditoria, criação de convite que revela conta, e-mail de convite sem auditoria em caso de falha, DRF com `AllowAny` por padrão, PATCH vazio que audita, `db.sqlite3` versionado, pytest com settings base, frontend sem tratar sessão revogada, checkboxes do plano antigo.
- Decisões de produto que bloqueiam o piloto: DP-028, DP-019, DP-026, DP-018, DP-015/016, DP-013 e DP-017.

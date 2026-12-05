# Handoff: E2 concluído na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff de 2026-12-03 (pré-E2) permanece como histórico.

## Estado

- Branch `feat/e2-configuracao-operacional`, com as Tasks 1 a 8 do plano em `docs/superpowers/plans/2026-12-03-configuracao-operacional-restaurante.md`. Ainda não enviada ao GitHub nem mergeada em `main`.
- Backend: app `apps.configuration` com quatro áreas versionadas (horários, regras de reserva, cardápio, base de conhecimento), rascunho/publicação/histórico, status do checklist, perfil e fuso do restaurante.
- Frontend: telas de perfil, regras, horários, cardápio, base de conhecimento e checklist, com o gerente em modo leitura.
- Roteiro ponta a ponta (`scripts/e2e-walkthrough.sh`) estendido com a seção 7 (E2).
- Guia de operação e ADR atualizados.

## Pendência decidida pelo responsável do produto (2026-12-05)

- A funcionalidade "acabou hoje" (disponibilidade diária de itens do cardápio) será **removida**: itens nunca acabam e o cardápio é só referência do que o restaurante oferece. A remoção (endpoint de disponibilidade, modelo `MenuItemUnavailability`, campo `available` e botão no frontend) ainda **não foi feita** e vai para uma rodada de correções. Não está documentada como funcionalidade.

## Como verificar

- Roteiro: `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`).
- Backend em PostgreSQL, `ruff`, `pip-audit`, `makemigrations --check`: ver `docs/operations/local-development.md` e `.github/workflows/ci.yml`.
- Frontend: `npm test` e `npm run build` em `frontend/`.

## Fora do escopo do E2

Restauração de versões, importação de cardápio, feriados estaduais e municipais, tela "Atendente virtual". Pendências do E0/E1 e decisões de produto (DP-028, DP-019, DP-026, DP-018, DP-015/016, DP-013, DP-017) continuam como no handoff anterior.

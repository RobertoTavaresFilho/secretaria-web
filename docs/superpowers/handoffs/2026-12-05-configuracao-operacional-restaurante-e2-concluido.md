# Handoff: E2 concluído na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff de 2026-12-03 (pré-E2) permanece como histórico.

## Estado

- Branch `feat/e2-configuracao-operacional`, com as Tasks 1 a 8 do plano em `docs/superpowers/plans/2026-12-03-configuracao-operacional-restaurante.md`. Ainda não enviada ao GitHub nem mergeada em `main`.
- Backend: app `apps.configuration` com quatro áreas versionadas (horários, regras de reserva, cardápio, base de conhecimento), rascunho/publicação/histórico, status do checklist, perfil e fuso do restaurante.
- Frontend: telas de perfil, regras, horários, cardápio, base de conhecimento e checklist, com o gerente em modo leitura.
- Roteiro ponta a ponta (`scripts/e2e-walkthrough.sh`) estendido com a seção 7 (E2).
- Guia de operação e ADR atualizados.
- Rodada final de correções da revisão (2026-12-05): "acabou hoje" removido; mensagens de erro aninhadas chegam à tela; Carnaval, Quarta-feira de Cinzas e Corpus Christi aparecem como ponto facultativo (ano corrente e seguinte); versões antigas abrem em modo leitura no histórico; o atendente não acessa `/restaurante` (API 403); `EffectiveDay` traz o fuso; fuso do perfil escolhido numa lista de fusos brasileiros.

## Decisão do responsável do produto (2026-12-05): "acabou hoje" removido

- A funcionalidade "acabou hoje" (disponibilidade diária de itens do cardápio) foi **removida**: itens nunca acabam e o cardápio é só referência do que o restaurante oferece. Saíram o endpoint de disponibilidade, o modelo `MenuItemUnavailability` (migration `0005` apaga a tabela), o campo `available` e o interruptor no frontend.

## Como verificar

- Roteiro: `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`).
- Backend em PostgreSQL, `ruff`, `pip-audit`, `makemigrations --check`: ver `docs/operations/local-development.md` e `.github/workflows/ci.yml`.
- Frontend: `npm test` e `npm run build` em `frontend/`.

## Fora do escopo do E2

Restauração de versões, importação de cardápio, feriados estaduais e municipais, tela "Atendente virtual". Pendências do E0/E1 e decisões de produto (DP-028, DP-019, DP-026, DP-018, DP-015/016, DP-013, DP-017) continuam como no handoff anterior.

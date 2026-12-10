# Handoff: E6 parte 1 (reservas no painel) concluída na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff do E5 (`2026-12-05-ia-atendimento-automatico-e5.md`) permanece como histórico.

## Estado

- Branch `feat/e6-reservas`, com as Tasks 1 a 7 do plano `docs/superpowers/plans/2026-12-05-reservas-painel.md` (design em `docs/superpowers/specs/2026-12-05-reservas-painel-design.md`). Ainda não enviada ao GitHub. Está empilhada sobre `feat/e5-ia`, que está sobre `feat/e4-conversas`, `feat/e3-whatsapp` e `feat/e2-configuracao-operacional`: os PRs #2 (E2), #3 (E3), #4 (E4) e #5 (E5) aguardam merge, e este trabalho depende dos quatro.
- Backend (`apps/reservations`): modelos `Reservation`, `ReservationDay` (trava por restaurante e data) e `ReservationEvent`; regras de vaga em `availability.py` (turno, janela, grade, antecedência, limite por horário, capacidade, grupo grande); serviços de gravação protegida (criar, alterar, aprovar, recusar, cancelar, concluir, "Visto", expirar) em `services.py`; alertas dos 30 minutos contados só com o restaurante aberto (`alerts.py`); tarefa `reservations.sweep` (beat, 60 s) para expirar e alertar; API em `/api/reservations/` (lista por dia ou estado, mês, horários permitidos, detalhe com histórico e ações).
- Frontend (`frontend/src/reservations`): menu "Reservas" com contador, visões Dia, Pendentes e Calendário, formulário de criação e alteração com horários permitidos e "Confirmar mesmo assim", reserva aberta com ações e histórico.
- Roteiro ponta a ponta com a seção 11; guia de operação (seção "Reservas no painel (E6, parte 1)") e ADR (seção "Decisões do E6, parte 1") atualizados.

## Como rodar

- `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`). A seção 11 não faz logins novos; aguarde cerca de um minuto entre execuções seguidas por causa do limite de login (429).
- Checagens do CI: `makemigrations --check`, pytest, `ruff`, `pip-audit` em container com PostgreSQL novo; `npm test` e `npm run build` no frontend.

## Decisões de comportamento a lembrar

- Ocupam vaga: confirmada, presença confirmada, presença não confirmada e concluída. Pendente, cancelada, recusada e encerrada sem comparecimento não ocupam.
- Só administrador e gerente forçam e aprovam; o atendente recebe 403. `no_rules`, `closed` e `in_past` nunca são forçáveis.
- Grupo de 9 ou 10 confirma com alerta "Grupo grande"; acima de 10 vira pendente (ou 409 sem `to_pending`).
- Reservas existentes não mudam sozinhas quando a configuração muda; a tela do dia marca "Fora das regras atuais".
- A IA do E5 não mudou: continua só informativa e encaminha pedidos de reserva para a fila.

- Corrigir "Encerrada sem comparecimento" para "Concluída" não confere a capacidade; se estourar, a visão do dia mostra o selo de turno acima da capacidade.
- Pendente com data já passada permanece até alguém recusar ou cancelar; nada o encerra sozinho.
- Reserva cujo horário já passou não permite editar o número de pessoas (a alteração é revalidada e `in_past` não é forçável).
- Pendente aceita `slot_full`, `over_capacity` e `large_group` como "Registrar como pendente"; `too_soon` não. Ao alterar um pendente que continua pendente, só esses três códigos são ignorados; janela, grade e antecedência exigem `force`. "Visto" exige administrador ou gerente. `GET /api/reservations/` sem `date` responde pelo dia de hoje no fuso do restaurante, e `times/` só devolve horários com pelo menos 1 hora de antecedência.

## Pendências

- **E6 parte 2 (IA e reservas):** IA criando, consultando, alterando e cancelando reservas pelo WhatsApp, identidade por número (RF-RES-019), avisos ao cliente (RF-RES-020 e 029) e cenários C.5 nº 3 a 12. O campo `Reservation.source` (`whatsapp`) e a FK opcional `customer` já existem; o motor de vagas é o mesmo que a IA deve chamar.
- **E6 parte 3 (lembretes):** lembrete de 24 h, confirmação de presença, presença não confirmada e aviso ao restaurante 3 h antes (RF-RES-021 a 024). Depende dos modelos aprovados pela Meta (DP-019). Os estados de presença já existem no modelo, sem uso.
- **Avisos por WhatsApp ao responsável (RF-RES-010):** pendente e grupo grande hoje só aparecem no painel; depende de DP-019.
- **PRs #2 a #5 aguardam integração.** Depois deles, abrir o PR do E6 contra `main` (ou reapontar a base). CI ainda não rodou no GitHub para esta branch.
- **Pequenas pendências conhecidas:** o resumo do mês faz cerca de 31 consultas de horário por carga; o menu (contador) e a aba do dia consultam o endpoint do dia cada um com seu polling (duplicado). Nenhum dos dois é problema nesta escala.
- **Herdadas:** DP-017 (limites de custo da IA), DP-015 (retenção), DP-019 (templates), DP-028 (conexão do WhatsApp, com teste na Meta real) e o teste do E5 com Anthropic e Whisper reais.

# Handoff: E4 (conversas e atendimento humano) concluído na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff do E3 (`2026-12-05-integracao-whatsapp-e3.md`) permanece como histórico.

## Estado

- Branch `feat/e4-conversas`, com as Tasks 1 a 7 do plano do E4. Ainda não enviada ao GitHub. A branch está empilhada sobre `feat/e3-whatsapp`, que por sua vez está sobre `feat/e2-configuracao-operacional`: o PR #2 (E2) e o PR #3 (E3) aguardam merge, e este trabalho depende dos dois.
- Backend: estado, responsável e tempos na conversa; transições condicionais (assumir, transferir para si, concluir, devolver) com 409 para quem perde a corrida; histórico com responsável e horários; `route_inbound` coloca toda mensagem recebida em `waiting_human`, com motivo por tipo, e reabre conversa concluída; resposta pelo painel (janela de 24 h); exclusão entre automação e humano no envio (lock mensagem, depois conversa); tarefa `sweep_conversations` (beat, 60 s) com alertas aos 30 e 60 minutos e devolução às 2 h (a conversa volta para Automação ativa, aba Automáticas, sem responsável); API em `/api/whatsapp/conversations/` (lista com `counts`, detalhe, `assume`, `transfer`, `close`, `return`, `reply`).
- Frontend: caixa de entrada com abas, contadores, alertas e polling; conversa aberta com ações por perfil. Correção de `path="*" element=` em `App.tsx`.
- Roteiro ponta a ponta com a seção 9 (E4); guia de operação (seção sobre `sweep_conversations` e o que a equipe vê) e ADR (seção "Decisões do E4") atualizados.

## Como rodar

- `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`). Aguarde cerca de um minuto entre execuções seguidas por causa do limite de login (429); o roteiro faz 7 logins por execução.
- Checagens do CI: `makemigrations --check`, pytest, `ruff`, `pip-audit` em container com PostgreSQL novo; `npm test` e `npm run build` no frontend.

## Decisões de comportamento a lembrar

- Mensagem humana sai em qualquer estado da conversa; fora da janela de 24 h, 400.
- Concluir e devolver: só o responsável, o admin ou o gerente. `transfer` só "para mim".
- 50 mensagens no detalhe, 30 conversas por página, prévia de 80 caracteres.
- A conversa aberta não recarrega enquanto há texto digitado.

## Pendências

- **Lock durante o envio:** `deliver()` segura os locks da mensagem e da conversa durante a chamada HTTP à Graph API (timeout 15 s). Evolução: liberar o lock em volta da chamada HTTP.
- **Devolução sem IA:** sem resposta automática (antes do E5), uma conversa devolvida só volta para a fila quando o cliente escrever de novo (aviso na tela da conversa).
- **E5 (IA):** troca `route_inbound` (ponto marcado no código). Hoje não há resposta automática.
- **DP-019 (templates e mensagens fora da janela de 24 h):** em aberto.
- **Mídia:** só registrada como tipo; sem download nem envio pelo painel.
- **Notificações externas** (e-mail, push) de conversa aguardando ou alerta: fora do escopo do E4.
- **Websocket:** o polling basta no piloto; reavaliar com volume.
- **PR #2 (E2) e PR #3 (E3):** aguardam merge. Depois deles, abrir o PR do E4 contra `main` (ou reapontar a base).
- **Teste com a Meta real:** continua pendente (ver handoff do E3). DP-015 (retenção) e DP-028 seguem como antes.
- CI ainda não rodou no GitHub para esta branch.
- Fora do escopo do E4: IA e transcrição, templates, mídia, notificações externas, dashboard e respostas rápidas.

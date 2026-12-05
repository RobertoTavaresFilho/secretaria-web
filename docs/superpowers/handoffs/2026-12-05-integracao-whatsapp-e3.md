# Handoff: E3 (integração com o WhatsApp) concluído na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff do E2 (`2026-12-05-configuracao-operacional-restaurante-e2-concluido.md`) permanece como histórico.

## Estado

- Branch `feat/e3-whatsapp`, com as Tasks 1 a 8 do plano do E3. Ainda não enviada ao GitHub. A branch está empilhada sobre `feat/e2-configuracao-operacional`: o PR #2 (E2) aguarda merge, e este trabalho depende dele.
- Backend: app `apps.whatsapp` com conexão por restaurante (token cifrado com MultiFernet), clientes, conversas e mensagens com escopo de tenant, webhook `GET/POST /api/whatsapp/webhook/` (assinatura, 1 MB, 600/min, deduplicação), processamento e envio no Celery com outbox, janela de 24 h, boas-vindas única e reenfileiramento (`requeue_stale`), API do painel em `/api/whatsapp/` (`settings/`, `disconnect/`, `messages/`) e comandos `connect_whatsapp` e `disconnect_whatsapp`.
- Frontend: tela `/whatsapp` (admin e gerente veem; só o admin edita e desconecta) e item no checklist.
- Compose: serviços `worker` e `beat`; backend, worker e beat com `WHATSAPP_FAKE_GRAPH=true` em desenvolvimento.
- Roteiro ponta a ponta (`scripts/e2e-walkthrough.sh`) com a seção 8 (E3).
- Guia de operação (`docs/operations/local-development.md`) e ADR (seção "Decisões do E3") atualizados.

## Como rodar

- `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`). Aguarde cerca de um minuto entre execuções seguidas por causa do limite de login (429).
- Conexão de um número, variáveis, rotação de chaves Fernet e configuração do webhook: ver o guia de operação.
- Checagens do CI: `makemigrations --check`, pytest, `ruff`, `pip-audit` em container com PostgreSQL novo; `npm test` e `npm run build` no frontend.

## Decisões de comportamento a lembrar

- Conexão com falha só volta por reconexão (`connect_whatsapp`); mensagens recebidas continuam gravadas.
- `requeue_stale` só reenfileira itens que nunca tiveram tentativa.
- A tabela de classificação de erros da Graph API é provisória.

## Pendências

- **Teste com a Meta real:** aguarda o app da Meta e o número de teste do responsável do produto. O roteiro está no guia de operação. Até lá, a Graph API só foi exercitada com o cliente simulado e com testes automatizados.
- **DP-019 (templates e mensagens fora da janela de 24 h):** em aberto; o E3 só responde dentro da janela.
- **DP-015 (retenção):** em aberto; mensagens ficam guardadas sem prazo.
- **PR #2 (E2):** aguarda merge. Depois dele, abrir o PR do E3 contra `main` (ou reapontar a base).
- **`pip-audit` aponta vulnerabilidades em `cryptography` 46.0.7** (dependência nova do E3): correções em 48.0.1, 49.0.0 e 50.0.0, mas `pyproject.toml` limita `cryptography>=44,<47`. Não foi alterado; decidir a atualização do limite (e rodar a suíte) antes de o CI ir ao GitHub, pois o passo `pip-audit` falhará.
- CI ainda não rodou no GitHub para esta branch.
- Fora do escopo do E3: responder pelo painel, IA e transcrição, download de mídia, Embedded Signup, alerta de webhook sem eventos. Demais decisões de produto (DP-028 etc.) continuam como no handoff anterior.

# Handoff: E5 (IA no atendimento automático) concluído na branch (2026-12-05)

Este arquivo é novo e descreve o estado atual; o handoff do E4 (`2026-12-05-conversas-atendimento-humano-e4.md`) permanece como histórico.

## Estado

- Branch `feat/e5-ia`, com as Tasks 1 a 7 do plano do E5. Ainda não enviada ao GitHub. A branch está empilhada sobre `feat/e4-conversas`, que está sobre `feat/e3-whatsapp`, que está sobre `feat/e2-configuracao-operacional`: os PRs #2 (E2), #3 (E3) e #4 (E4) aguardam merge, e este trabalho depende dos três.
- Backend (`apps/assistant`): laço próprio na Messages API (`client.py`, `services.run_assistant`) com cache de prompt na base publicada (`prompt.py`); ferramentas `consultar_horarios` e `encaminhar_atendimento` (`tools.py`); textos fixos de encaminhamento e de mídia (`texts.py`); execuções registradas em `AssistantRun` (idempotentes, com limite de 20 respostas por conversa por hora); transcrição local com Whisper numa fila própria (`transcription.py`, `tasks.py`); roteamento no `route_inbound` do E4; interruptor `assistant_enabled` na conexão do WhatsApp (só o administrador altera, com auditoria).
- Frontend: interruptor "Respostas automáticas (IA)" na tela WhatsApp e transcrição dos áudios na conversa.
- Avaliação: comando `run_assistant_scenarios` (`backend/apps/assistant/scenarios.py`), com 12 cenários do Anexo C.5 e testes com cliente falso.
- Compose: serviço `transcriber` (fila `transcription`) e `ASSISTANT_FAKE=true` em `backend`, `worker` e `transcriber` no desenvolvimento local.
- Roteiro ponta a ponta com a seção 10 (E5, modo falso); guia de operação (seção "Respostas automáticas da IA (E5)") e ADR (seção "Decisões do E5") atualizados.

## Como rodar

- `docker compose up -d --build` e `bash scripts/e2e-walkthrough.sh` (esperado `RESULT: 0 failure(s)`). O roteiro usa o modo falso (sem chave e sem o modelo de voz) e não faz logins novos na seção do E5; aguarde cerca de um minuto entre execuções seguidas por causa do limite de login (429).
- Checagens do CI: `makemigrations --check`, pytest, `ruff`, `pip-audit` em container com PostgreSQL novo; `npm test` e `npm run build` no frontend.
- Com chave real (`ANTHROPIC_API_KEY`) e `ASSISTANT_FAKE=false`: `python manage.py run_assistant_scenarios` (gera custo).

## Decisões de comportamento a lembrar

- A IA só atua em conversa em `automation`, com o interruptor ligado e o servidor com chave (ou modo falso). Funcionário assumindo a conversa interrompe a IA.
- Reserva (criar, consultar, alterar, cancelar) é sempre encaminhada com "Pedido de reserva"; a IA não faz reservas.
- O aviso ao cliente em qualquer encaminhamento é texto fixo, nunca do modelo.
- Falha, prazo estourado, resposta vazia ou acima de 1000 caracteres: encaminha com "Falha na resposta automática".
- O comando de avaliação não grava nada (transação revertida) e não imprime o texto das respostas.

## Pendências

- **Reservas pela IA e cenários C.5 nº 3 a 12 (E6):** o E5 cobre só a parte informativa.
- **DP-017 (limites de custo):** o limite de 20 respostas por conversa por hora é provisório; falta definir limites por restaurante e alertas de custo.
- **Teste com a Meta e a Anthropic reais no piloto:** nada foi chamado de verdade (testes e roteiro usam clientes falsos); validar também o Whisper com áudios reais de WhatsApp (formato Ogg/Opus) e o tempo de transcrição no servidor do piloto.
- **Avaliação com a base real:** antes de ligar a IA num restaurante, rodar `run_assistant_scenarios` com chave real e confirmar que todos os cenários passam (o comando usa um restaurante de exemplo; revisar também as respostas do restaurante real na primeira semana).
- **Aviso de privacidade:** o repositório não tem documento de privacidade nem lista de subprocessadores. Registrar a Anthropic (texto das últimas mensagens e nome do perfil do WhatsApp, sem telefone) como subprocessador quando o aviso existir.
- **PRs #2 (E2), #3 (E3) e #4 (E4):** aguardam merge. Depois deles, abrir o PR do E5 contra `main` (ou reapontar a base).
- **Outras pendências herdadas:** DP-019 (templates e mensagens fora da janela de 24 h), DP-015 (retenção) e DP-028 (conexão do WhatsApp) seguem como antes; lock durante o envio (`deliver()`); mídia sem download nem envio pelo painel; notificações externas.
- CI ainda não rodou no GitHub para esta branch.

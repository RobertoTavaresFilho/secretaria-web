# Design: conversas e atendimento humano (E4)

## Intenção

Entregar o épico E4 do PRD v1.4 (RF-CHAT-001 a 011, §11.2, Anexo A): dar à equipe do restaurante uma caixa de entrada no painel para ver as conversas do WhatsApp, assumir um cliente, responder pelo painel e devolver a conversa à automação, sem que automação e humano respondam ao mesmo tempo.

O E3 já grava clientes, conversas e mensagens, e envia com novas tentativas respeitando a janela de 24h. O E4 constrói o atendimento em cima disso. A IA só chega no E5. Até lá, a "automação" só manda a boas-vindas, então o E4 precisa funcionar sozinho no piloto: toda mensagem de cliente que a automação não sabe tratar vai para a fila humana.

## Usuários e sucesso

- **Administrador, gerente e atendente:** veem a caixa de entrada, assumem, respondem, concluem e devolvem conversas (RF-CHAT-003/004).
- **Administrador e gerente:** além disso, podem transferir para si uma conversa que outra pessoa está atendendo.

Sucesso:
1. Uma mensagem nova de cliente aparece na fila "Aguardando atendimento" com o motivo, em até ~10 s no painel.
2. Quem assume pausa a automação naquela conversa. Duas pessoas clicando "Assumir" ao mesmo tempo: só uma consegue, a outra recebe um aviso claro.
3. A resposta pelo painel sai pelo WhatsApp com status de entrega. Fora da janela de 24h, o painel explica que não é possível responder.
4. Sem atividade humana por 30 min, o responsável vê um alerta; aos 60 min, todos que podem assumir veem. Às 2 h, a conversa volta sozinha à automação.
5. Nenhum teste concorrente produz resposta automática numa conversa em atendimento humano.

## Decisões

O responsável pelo produto pediu para seguir com a recomendação da engenharia (2026-12-05). As decisões abaixo são da engenharia e estão marcadas assim.

- **Antes da IA, toda mensagem recebida vai para humano** *(engenharia)*. Uma mensagem de cliente numa conversa "Automação ativa" move a conversa para "Aguardando atendimento" com o motivo "Sem resposta automática disponível". Conteúdo não textual (imagem, documento, localização, figurinha, áudio) usa o motivo próprio, como pede o RF-WA-016 ("Imagem recebida" etc.; o áudio ainda sem transcrição). O roteamento fica numa única função, para o E5 trocar a primeira regra pela IA sem mexer no resto.
- **A equipe vê todas as conversas** *(engenharia)*, com os filtros do Anexo A: aguardando atendimento, em atendimento, automáticas e concluídas. Pode assumir qualquer conversa que não esteja em atendimento, inclusive uma automática ou concluída.
- **Alerta em dois degraus** *(engenharia, detalhando o RF-CHAT-010)*: 30 min sem atividade alerta o responsável; 60 min alerta também os demais perfis que podem assumir. "Atividade humana" = assumir, responder ou transferir.
- **Concluir e devolver** *(engenharia)*: "Concluir" encerra o atendimento (estado Concluída) e "Devolver à automação" volta para Automação ativa sem concluir. Nos dois casos a automação volta a valer para a próxima mensagem do cliente; uma mensagem nova numa conversa concluída reabre a mesma conversa (uma conversa por cliente, como no E3).
- **Atualização do painel por consulta periódica** *(engenharia)*: a lista e a conversa aberta são recarregadas a cada ~10 s. Sem websockets no piloto.

## Abordagens consideradas

1. **Estado na própria `Conversation` com transições atômicas (escolhida).** Os estados do §11.2 ficam no campo `status`, mais `assigned_to`, `last_human_activity_at` e o motivo. Cada transição é um `UPDATE ... WHERE status IN (...)` condicional (o mesmo padrão do `mark_active` do E3), e todo envio automático confere o estado da conversa no momento do envio. Simples, fácil de testar e sem tabelas novas além do histórico de eventos.
2. **Tabela de "atendimentos" separada da conversa**, um registro por ciclo humano. Mais rica para relatórios, mas duplica o estado e complica a garantia de exclusão entre automação e humano. Fica para o E9 (relatórios), se for preciso.
3. **Fila externa / websocket para distribuir conversas.** Exagero para um restaurante no piloto.

## Escopo

### Estados e transições (`Conversation`)

Estados: `automation` "Automação ativa", `waiting_human` "Aguardando atendimento", `human` "Em atendimento", `closed` "Concluída".

| De → para | Gatilho | Quem |
|---|---|---|
| automation/closed → waiting_human | mensagem recebida que a automação não trata | sistema |
| automation/waiting_human/closed → human | Assumir | admin, gerente, atendente |
| human → human (outra pessoa) | Transferir para mim | admin, gerente |
| human → closed | Concluir | responsável, admin, gerente |
| human/waiting_human → automation | Devolver à automação | responsável, admin, gerente |
| human → automation | 2 h sem atividade humana | sistema |

- Campos novos: `assigned_to` (funcionário, nulo), `handoff_reason` (texto curto), `waiting_since`, `assigned_at`, `last_human_activity_at`, `alert_level` (0, 1 = responsável alertado, 2 = todos alertados).
- Toda transição é atômica e condicional ao estado de origem; quem perde a corrida recebe 409 "Outra pessoa já assumiu esta conversa." (ou mensagem equivalente para a transição).
- `ConversationEvent` registra cada transição: tipo (`handoff`, `assigned`, `transferred`, `closed`, `returned`, `auto_returned`, `alert`), ator (nulo para o sistema), de/para, motivo e horário (RF-CHAT-008). Também entra na auditoria do E1 só o tipo e o id, sem conteúdo.

### Exclusão entre automação e humano

- Uma mensagem automática (boas-vindas hoje, IA no E5) nunca sai com a conversa em `human`. A checagem acontece dentro do `send_message`, sob o lock da mensagem e da conversa, lendo o estado atual. Uma mensagem automática que encontra a conversa em atendimento humano vira `cancelled` ("Cancelada: atendimento humano") e não é enviada. Em `automation`, `waiting_human` e `closed` ela sai normalmente (ninguém está conversando com o cliente).
- Assim, a boas-vindas da primeira mensagem continua saindo mesmo com a conversa já na fila; se alguém assumir antes de ela sair, ela é cancelada.
- Mensagens humanas só podem ser enviadas pelo responsável atual e só com a conversa em `human`.

### Resposta pelo painel

- Texto até 4096 caracteres (limite da Meta). Usa o outbox do E3 (`queue_text`), marcando a mensagem como humana e com o autor (`Message.sent_by`, nulo nas automáticas). `Message.status` ganha `cancelled`.
- Fora da janela de 24h, o painel desabilita a caixa de resposta e mostra "Fora da janela de 24h do WhatsApp: só é possível responder depois que o cliente mandar uma nova mensagem." (templates são DP-019).
- Responder conta como atividade humana e zera o alerta.

### Alertas e devolução automática

- Uma tarefa periódica (beat, a cada 60 s) avalia conversas em `human`: 30 min → `alert_level=1`; 60 min → `alert_level=2`; 2 h → devolve à automação (`auto_returned`), com transição atômica condicional a `last_human_activity_at` não ter mudado.
- O painel mostra os alertas na caixa de entrada (selo "Sem atividade há 30 min" na conversa e um contador no menu "Conversas"). Para o responsável a partir do nível 1; para todos a partir do nível 2.
- Sem e-mail ou WhatsApp para os alertas no E4.

### Caixa de entrada (painel)

Tela "Conversas" para admin, gerente e atendente:
- Lista com abas: Aguardando atendimento (padrão, mais antigas primeiro), Em atendimento, Automáticas, Concluídas. Cada linha: contato (nome do perfil ou número mascarado), motivo, há quanto tempo espera, responsável, prévia da última mensagem e selo de alerta.
- Conversa aberta: histórico completo (recebidas, automáticas, humanas com autor, status de entrega), motivo do encaminhamento, ações Assumir / Transferir para mim / Concluir / Devolver à automação conforme o estado e o perfil, e a caixa de resposta.
- Mídia aparece como rótulo ("Imagem recebida", etc.), como no E3. Download de mídia continua fora do escopo.
- Contador de conversas aguardando no menu.

### API

Todas com tenant de `request.user`, 404 para conversa de outro restaurante, 403 para perfil sem permissão, no padrão do E1. Lista paginada com filtro por estado; detalhe com mensagens paginadas; ações `assume`, `transfer`, `close`, `return`, `reply`. A tela "WhatsApp" do E3 continua igual.

## Fora do escopo

- IA, transcrição de áudio e o motivo "IA não soube responder" (E5).
- Templates e respostas fora da janela de 24h (DP-019).
- Download e exibição de mídia; envio de mídia pelo painel.
- Notificações por e-mail, push ou WhatsApp para alertas.
- Dashboard "Início" (Anexo A) e métricas de atendimento (E7/E9).
- Respostas rápidas, etiquetas, notas internas, busca por texto.

## Restrições

- Tenant sempre de `request.user`; testes positivos e negativos de permissão e isolamento para cada endpoint novo.
- Conteúdo de mensagens nunca em logs ou auditoria.
- Transições testadas em concorrência real no PostgreSQL (duas pessoas assumindo; devolução automática contra resposta humana; mensagem automática contra assunção).
- Textos em português do Brasil; horários no fuso do restaurante.

## O que fica para o builder

- Nomes exatos de campos, rotas e componentes.
- O formato exato da paginação e do intervalo de atualização (~10 s).
- Como representar o contador no menu.

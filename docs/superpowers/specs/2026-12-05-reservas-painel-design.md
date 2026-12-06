# Design: reservas no painel (E6, parte 1)

## Intenção

Entregar a primeira parte do épico E6 do PRD v1.4: o motor de reservas e o painel da equipe. Ele cobre RF-RES-001 a 018, 025 a 028 e 031, e os RF-RES-012, 013, 014 e 030 sem a parte de WhatsApp.

O E6 foi dividido em três partes, nesta ordem (decisão do responsável, 2026-12-05):
1. **Reservas no painel** (este documento).
2. **IA fazendo reservas pelo WhatsApp:** cenários C.5 nº 3 a 12, identidade por número (RF-RES-019) e avisos ao cliente (RF-RES-020 e 029).
3. **Lembrete de 24 h e confirmação de presença** (RF-RES-021 a 024). Depende dos modelos aprovados pela Meta (RF-WA-015, DP-019).

Por que começar pelo painel: o restaurante precisa de um único lugar onde todas as reservas contam nas vagas, tanto as do telefone e do balcão quanto, depois, as do WhatsApp. Sem isso, a IA da parte 2 poderia vender lugar que não existe. O motor feito aqui (vagas, gravação protegida, estados, histórico) é o mesmo que a IA vai chamar.

## Usuários e sucesso

- **Administrador, gerente e atendente:** lançam reservas de quem liga ou chega, consultam lista e calendário, alteram, cancelam e marcam como concluída.
- **Administrador e gerente:** além disso, aprovam ou recusam pedidos pendentes e podem forçar uma reserva fora das regras.

Sucesso:
1. Uma reserva que cabe nas regras é confirmada na hora. Uma que não cabe é recusada com o motivo em português claro ("O horário 12:45 está fora da janela de reservas (12:00 às 12:30).").
2. Duas gravações disputando a última vaga: só uma passa, a outra recebe "Não há mais vagas neste turno." (cenário C.5 nº 8). Testado em concorrência real no PostgreSQL.
3. Grupo acima de 10 fica pendente, não ocupa vaga e aparece com alerta para o responsável. Aos 30 min sem decisão, dentro do horário de funcionamento, aparece um novo alerta. Nunca expira sozinho.
4. Uma alteração que não cabe deixa a reserva original intacta.
5. Quem não chegou até o fim da tolerância libera a vaga sem ser marcado como falta.
6. Tudo o que acontece com uma reserva fica no histórico, com quem fez e quando.

## Decisões do responsável (2026-12-05)

- **Divisão do E6 em três partes**, na ordem acima.
- **Capacidade por turno.** Turno = cada período de funcionamento do dia, conforme os horários publicados (exceção de data vence o padrão semanal, como em `effective_hours`). A soma de pessoas das reservas que ocupam vaga num turno não passa da "capacidade total". O "limite de reservas por horário" conta reservas, não pessoas, em cada horário (12:00, 12:15…).
- **A equipe lança reservas no painel**, com as mesmas regras de vaga.
- **Administrador e gerente podem forçar** uma reserva fora das regras. O sistema mostra o que está sendo violado ("passa da capacidade do turno em 4 pessoas"), pede confirmação explícita e registra quem forçou. Atendentes seguem as regras como a IA.
- **Abordagem:** vagas calculadas na hora a partir das próprias reservas, com uma trava por restaurante e data.

## Abordagens consideradas

1. **Calcular na hora, com trava por restaurante e dia (escolhida).** As vagas são calculadas a partir das reservas com as regras publicadas. Toda gravação que ocupa vaga (criar, alterar, aprovar) primeiro trava a linha `ReservationDay(restaurant, date)`, criada se não existir. Depois recalcula e grava, tudo na mesma transação. Há uma única fonte de verdade, mudar regras e horários vale na hora, e o padrão já é usado nas conversas. As gravações do mesmo restaurante e dia ficam em fila, o que não pesa num restaurante.
2. **Tabela de vagas pré-calculadas** (uma linha por horário com contadores). Leitura rápida, mas a tabela precisa ser refeita quando regras, horários ou exceções mudam, e os contadores podem divergir. Mais código e mais risco de overbooking.
3. **Isolamento "serializable" com nova tentativa.** Correto sem trava explícita, mas espalha erros de serialização e repetições pelo código, e o comportamento fica mais difícil de prever e testar.

## Escopo

### Reserva (`Reservation`)

- **Campos:**
  - `restaurant`;
  - `customer_name` (até 120);
  - `contact_phone` (texto; só dígitos, de 10 a 13);
  - `date`, `time` (horário local do restaurante), `party_size` (de 1 a 100);
  - `notes` (até 500);
  - `source` (`panel`, ou `whatsapp` para a parte 2);
  - `customer` (FK opcional para o cliente do WhatsApp, usado na parte 2);
  - `status`;
  - `forced` (booleano) e `forced_reasons` (lista dos códigos violados);
  - `created_by` (nulo quando vier do sistema), com `created_at` e `updated_at`.
- **Estados:** os do RF-RES-027, mais um final para a tolerância.

| Código | Rótulo | Ocupa vaga? |
|---|---|---|
| `pending` | Pendente de aprovação | não |
| `confirmed` | Confirmada | sim |
| `presence_confirmed` | Presença confirmada | sim |
| `presence_unconfirmed` | Presença não confirmada | sim |
| `cancelled` | Cancelada | não |
| `declined` | Recusada | não |
| `completed` | Concluída | sim (o cliente veio) |
| `expired` | Encerrada sem comparecimento | não |

- **"Recusada"** é o desfecho de um pendente recusado (RF-RES-011). É separada de "Cancelada" para o histórico e os relatórios.
- **"Encerrada sem comparecimento"** é o nome escolhido pela engenharia para o estado deixado em aberto no PRD (§ tolerância). Não é "falta": só registra que a vaga foi liberada.
- Os estados de presença existem no modelo, mas só são usados na parte 3. Nesta parte, qualquer estado que ocupa vaga se comporta igual a "confirmada" para as transições.

### Regras de vaga

Elas valem para reservas novas, alterações e aprovações. A verificação devolve a lista de violações. Cada violação tem um código e uma mensagem em português, e as mensagens dizem o valor configurado.

| Código | Regra | Fonte |
|---|---|---|
| `no_rules` | Horários e regras de reserva precisam estar publicados (`reservations_enabled`) | Configuração |
| `closed` | A data tem algum turno | `effective_hours` |
| `outside_window` | O horário está entre a abertura do turno e a abertura mais a janela, ambos inclusive | `booking_window_minutes` |
| `off_grid` | O horário cai na grade: (horário − abertura) é múltiplo do intervalo | `slot_interval_minutes` |
| `too_soon` | Pelo menos 60 min entre agora e o início da reserva | RF-RES-004 |
| `in_past` | A data e o horário não estão no passado | — |
| `slot_full` | As reservas que ocupam vaga naquele horário são menos que o limite | `max_reservations_per_slot` |
| `over_capacity` | As pessoas no turno, somadas às deste pedido, não passam da capacidade | `total_capacity` |
| `large_group` | Grupo acima de 10 pessoas não é confirmado direto | RF-RES-003 |

"Ocupa vaga" = estados `confirmed`, `presence_confirmed`, `presence_unconfirmed` e `completed`.

- **Campo de regra vazio** em `ReservationRulesVersion` (os campos aceitam nulo) significa que aquela regra não limita.
  - `booking_window_minutes` vazio: a janela vai até o fechamento do turno.
  - `slot_interval_minutes` vazio: a grade é de 15 em 15 min.
  - *(chamada da engenharia; a Configuração do E2 já trata esses campos como opcionais)*
- **Turno:** cada período de `effective_hours(restaurant, date)`, da abertura ao fechamento. Os períodos não cruzam a meia-noite, porque a Configuração exige fechamento depois da abertura.
  - Um horário pertence ao turno em que está.
  - Fora de qualquer turno, a violação é `closed`. Dentro de um turno, mas depois da janela, é `outside_window`.
  - A trava e a contagem são sempre pela data da reserva.
- **Tamanho do grupo (RF-RES-001 a 003):**
  - 1 a 8 pessoas: confirma direto;
  - 9 ou 10: confirma e gera o alerta "Grupo grande" no painel;
  - acima de 10: fica `pending` (RF-RES-003), mesmo havendo vaga.
- **Limite do horário atingido (RF-RES-009):** com `slot_full` como única violação, quem lança no painel pode escolher "Registrar como pendente" em vez de desistir. Um pendente não passa pelas checagens de vaga ao ser criado, mas passa pelas de horário (`closed`, `outside_window`, `off_grid`, `in_past`).
- **Forçar:**
  - administrador e gerente podem gravar mesmo com violações, exceto `no_rules`, `closed` e `in_past`;
  - também podem confirmar direto um grupo acima de 10;
  - a API exige `force: true` e devolve antes as violações para o painel mostrar;
  - a reserva fica com `forced=True` e os códigos em `forced_reasons`, e o evento registra quem forçou.
  - Atendente recebe 403 se mandar `force`.

### Gravação protegida

- Criar, alterar e aprovar abrem uma transação. Dentro dela:
  1. obter ou criar `ReservationDay(restaurant, date)` e travá-la com `select_for_update`;
  2. recalcular as violações lendo as reservas que ocupam vaga naquele dia;
  3. gravar a reserva e o evento.
- **Alteração para outra data:** trava os dois dias, sempre na ordem de data crescente, para evitar deadlock.
- **Cancelar, recusar, concluir e expirar** são `UPDATE` condicionais ao estado de origem. Não precisam da trava do dia, porque só liberam vaga.
- **Cancelamento idempotente:** cancelar uma reserva já cancelada devolve sucesso sem novo evento e sem liberar vaga em dobro (RF-RES-017).
- **Alteração (RF-RES-018):** data, horário, pessoas, nome, telefone e observação.
  - Se a nova condição violar regras e não houver force, nada muda, e a resposta é 409 com as violações.
  - A reserva é a mesma linha. A conta de vagas exclui a própria reserva ao recalcular.
  - Grupo que passa de 10 pessoas: ver "Detalhes da alteração".
- **Aprovar um pendente (RF-RES-014):** revalida todas as regras na transação. Se algo não couber, a resposta é 409 com as violações e o pendente continua pendente. Administrador e gerente podem forçar.

### Pendentes e alertas

- Pendentes não ocupam vaga (RF-RES-013) e nunca expiram, nem depois da data (RF-RES-012).
- **Alertas no painel**, para administrador e gerente:
  - "Pedido pendente": desde a criação;
  - "Pendente há mais de 30 min": quando passam 30 min sem decisão dentro do horário de funcionamento (RF-RES-030). O minuto conta só enquanto o restaurante está aberto, conforme `effective_hours`;
  - "Grupo grande" (9 ou 10 confirmados): até alguém marcar "Visto". O "Visto" vale para todos: grava `large_group_seen_at` e `seen_by` na reserva e um evento `alert_seen`.
- **Contagem dos 30 min:** somam-se os minutos em que o restaurante esteve aberto desde a criação do pedido, atravessando turnos e dias. Um pedido criado com o restaurante fechado começa a contar na próxima abertura.
- Uma tarefa periódica (beat, a cada 60 s) marca `pending_alerted_at` nos pendentes que passam de 30 min. O painel mostra a contagem no menu "Reservas", que também é atualizado a cada ~10 s, como as conversas.
- Sem WhatsApp ou e-mail para os alertas. Avisos ao responsável por WhatsApp dependem dos modelos aprovados pela Meta (DP-019).

### Tolerância (RF-RES-031)

- A mesma tarefa periódica passa para `expired` as reservas em `confirmed`, `presence_confirmed` e `presence_unconfirmed` cujo início, somado a `late_tolerance_minutes`, já passou. O `UPDATE` é condicional ao estado.
- Uma reserva marcada como `completed` antes disso não expira.
- Com `late_tolerance_minutes` vazio, a tolerância é de 0 min.
- Uma reserva `expired` pode ser corrigida para `completed` pelo painel até o fim do mesmo dia, para o caso de o cliente ter chegado e ninguém ter marcado. A correção não passa pelas regras de vaga *(chamada da engenharia)*. Como o horário já passou, `completed` ocupar vaga não afeta ninguém.

### Transições e permissões *(chamada da engenharia)*

| De | Para | Ação | Quem |
|---|---|---|---|
| `pending` | `confirmed` | Aprovar (revalida as regras) | admin, gerente |
| `pending` | `declined` | Recusar | admin, gerente |
| `pending` | `cancelled` | Cancelar (o cliente desistiu) | todos |
| `confirmed`, `presence_*` | `cancelled` | Cancelar | todos |
| `confirmed`, `presence_*` | `completed` | Concluir (a partir do dia da reserva) | todos |
| `confirmed`, `presence_*` | `expired` | Fim da tolerância | sistema |
| `expired` | `completed` | Corrigir: o cliente veio (mesmo dia) | todos |

- `cancelled`, `declined` e `completed` são finais: não reabrem. Para voltar atrás, cria-se uma reserva nova.
- Só se altera uma reserva `pending`, `confirmed` ou `presence_*`.
- **Pendente com data ou horário já passado** não pode ser aprovado, nem com força (`in_past`). Só pode ser recusado ou cancelado. A lista de pendentes destaca esses pedidos.

### Detalhes da alteração *(chamadas da engenharia)*

- **Quando as regras de vaga são rechecadas:** só se a alteração mexe em data, horário ou pessoas. Mudar só nome, telefone ou observação nunca dá 409.
- **Reserva forçada:** `forced` e `forced_reasons` são recalculados a cada alteração que recheca as regras. Ficam vazios se nada for violado. Se ainda houver violação, é preciso forçar de novo.
- **Alteração que leva o grupo para mais de 10 pessoas:**
  - Sem force, a resposta é 409 com a violação `large_group`.
  - O painel então oferece "Transformar em pedido pendente", que reenvia com `to_pending: true`. A reserva passa a pendente e libera a vaga, com aviso explícito antes.
  - Administrador e gerente também podem forçar e manter confirmada.
  - O mesmo `to_pending: true` serve para o caso `slot_full` na criação.
- **Duplicidade:** é permitida. O formulário só avisa quando o mesmo telefone já tem reserva ativa na mesma data ("Este telefone já tem uma reserva neste dia às 12:00.").

### Regras ou horários mudados depois *(chamada da engenharia)*

- Reservas existentes não mudam de estado quando a Configuração muda.
- A tela do dia calcula na leitura e marca com o selo "Fora das regras atuais" a reserva que hoje violaria `closed`, `outside_window` ou `off_grid`, e o turno que passa da capacidade. Isso não vale para reservas forçadas por esse mesmo motivo.
- A equipe decide o que fazer: avisar o cliente, alterar ou cancelar.

### Histórico (RF-RES-026)

- `ReservationEvent`:
  - tipo: `created`, `updated`, `approved`, `declined`, `cancelled`, `completed`, `expired`, `forced` e `alert_seen`;
  - ator (nulo para o sistema);
  - de/para estado;
  - `changes`: só os nomes dos campos e os valores antigo e novo de data, horário e pessoas. Nunca o nome, o telefone ou a observação;
  - horário.
- Também entra na auditoria do E1, só com tipo e id.

### Telas (painel)

- **Menu "Reservas"**, para administrador, gerente e atendente, com o contador de alertas.
- **Dia:** a lista de um dia escolhido (hoje por padrão), agrupada por turno. Cada turno mostra "pessoas / capacidade". Cada linha tem horário, nome, pessoas, estado, origem e selos ("Forçada", "Grupo grande"). Um filtro mostra "Pendentes" de todas as datas.
- **Calendário do mês:** cada dia mostra o total de pessoas confirmadas e quantos pendentes. Clicar abre o dia.
- **Formulário de nova reserva e de alteração.** Ao escolher a data, os horários permitidos aparecem como opções. Ao salvar, quem pode forçar e recebe violações vê a lista e o botão "Confirmar mesmo assim".
- **Reserva aberta:** os dados, as ações conforme o estado e o perfil, e o histórico.
- Telefone de contato aparece por inteiro só na reserva aberta. Nas listas aparece mascarado, como o número dos clientes no E4.

### API

- Tudo com o tenant de `request.user`. Reserva de outro restaurante dá 404, e perfil sem permissão dá 403, no padrão do E1.
- **Rotas:**
  - lista por data ou por estado, paginada;
  - resumo do mês para o calendário;
  - horários permitidos de uma data;
  - detalhe com histórico;
  - criar, alterar e as ações `approve`, `decline`, `cancel`, `complete` e `alert_seen`.
- Violações voltam como `409 {"detail": "...", "violations": [{"code": "...", "message": "..."}]}`.

## Fora do escopo (partes 2 e 3, ou depois)

- **Parte 2:**
  - IA criando, consultando, alterando e cancelando reservas;
  - avisos ao cliente por WhatsApp (confirmação RF-RES-020, pendente e decisão RF-RES-029);
  - validação de identidade por número (RF-RES-019);
  - cenários C.5 nº 3 a 12.
- **Parte 3:** lembrete de 24 h, confirmação de presença, presença não confirmada e o aviso ao restaurante 3 h antes (RF-RES-021 a 024).
- **Por depender de DP-019:** avisos ao responsável por WhatsApp (RF-RES-010).
- **Não previstos:** mesas, mapa do salão, lista de espera, depósito ou pagamento, importação de reservas.
- Relatórios (E9).

## Restrições

- Tenant sempre de `request.user`, com testes positivos e negativos de permissão e isolamento em cada rota nova.
- Nome, telefone e observação nunca em logs, auditoria ou `changes`.
- Concorrência testada no PostgreSQL:
  - duas reservas pela última vaga;
  - aprovação contra criação;
  - alteração contra criação no dia de destino;
  - alteração entre dois dias contra criação em cada um, sem deadlock.
- Datas e horários no fuso do restaurante (`restaurant.timezone`). "Agora" sempre no fuso do restaurante.
- Textos em português do Brasil.
- A IA do E5 continua só informativa. Esta parte não muda o assistente.

## O que fica para o builder

- Nomes exatos de rotas, componentes e campos auxiliares.
- O formato do resumo mensal e da paginação.
- Como representar os selos e o contador no menu.
- Se "horários permitidos" já traz a ocupação de cada horário.

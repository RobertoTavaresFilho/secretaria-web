# ADR-0001: Stack e isolamento por tenant

- **Status:** Aceita para a fundação E0/E1
- **Data:** 2026-12-02

## Contexto

A Secretaria Web atenderá vários restaurantes, com dados e funcionários associados a cada restaurante. O primeiro incremento precisa estabelecer uma base executável e contratos de arquitetura antes de implementar autenticação, autorização e dados operacionais. O PRD recomenda Django REST Framework, React e PostgreSQL. A aplicação será mantida como um produto único, sem necessidade atual de separar serviços.

## Decisão

Adotar um monólito modular em um monorepo:

- API em Python com Django e Django REST Framework.
- Interface em React, TypeScript e Vite.
- PostgreSQL como banco de produção previsto.
- Módulos de domínio separados para tenants, identity e audit.
- Banco e schema compartilhados entre restaurantes. Entidades pertencentes a um restaurante carregarão tenant_id.
- O tenant efetivo será derivado no servidor da identidade autenticada e de sua associação ao restaurante. Um tenant_id fornecido pelo cliente não selecionará o escopo.
- A sessão da aplicação web usará cookie HttpOnly; as operações autenticadas também precisarão respeitar CSRF e as políticas de cookie apropriadas ao ambiente.
- A autorização será aplicada no servidor, com consultas e comandos limitados ao tenant autenticado.
- PostgreSQL Row-Level Security (RLS) será avaliado como defesa adicional. Não será habilitado na fundação: sua adoção depende de demonstrar propagação segura do contexto por transações, conexões pooled, comandos e tarefas assíncronas.

## Consequências

- Uma única aplicação pode evoluir com módulos e responsabilidades explícitos, mantendo simples a execução e a implantação inicial.
- O esquema compartilhado reduz o custo operacional e permite migrações comuns. Toda consulta e escrita de dados de restaurante deverá aplicar escopo de tenant de forma obrigatória.
- O contexto de tenant é responsabilidade do backend. O frontend pode transportar identificadores para navegação, mas eles não são autoridade de isolamento.
- Sessões em cookie HttpOnly reduzem a exposição do token a JavaScript; CSRF precisa ser tratado antes dos endpoints autenticados.
- RLS pode reduzir o impacto de uma falha de consulta na aplicação, mas cria requisitos operacionais para contexto transacional e pooling que ainda não foram validados.

## Limites e pontos de revisão

Esta decisão não implementa ainda modelos, autenticação, permissões, sessões, auditoria, PostgreSQL ou RLS. O primeiro endpoint de saúde e a tela inicial são apenas uma fundação executável. A configuração atual de desenvolvimento usa SQLite; PostgreSQL será preparado na tarefa de ambiente local. A matriz de permissões e parâmetros de sessão continuam vinculados ao PRD e às tarefas posteriores.

Revisar a decisão de RLS durante a implementação de isolamento (Task 6), com testes que cubram conexões pooled e operações assíncronas. Só habilitá-la quando o contexto do tenant puder ser fixado e limpo sem risco de vazamento entre requisições.
## Revisão de RLS (Task 6, 2026-12-02)

**Decisão: RLS adiado.** O isolamento continua obrigatório na camada de aplicação:

- `apps.tenants.context.get_current_tenant` deriva o restaurante somente do usuário autenticado; `tenant_id` em query string, corpo ou cabeçalho é ignorado.
- `apps.tenants.querysets.TenantScopedQuerySet.for_user` filtra por `restaurant_id` do usuário e falha fechado (queryset vazio) sem usuário autenticado ou sem restaurante.
- Endpoints de objetos do restaurante (ex.: `/api/employees/<id>/`) buscam o objeto dentro do queryset escopado e respondem `404` quando ele pertence a outro tenant; perfis sem a capacidade recebem `403` antes de qualquer leitura ou alteração.

Motivos do adiamento: o ambiente de verificação ainda não executa PostgreSQL real (Docker indisponível no ambiente de execução do plano), não há pooling (PgBouncer) definido para validar `SET LOCAL` por transação, e ainda não existem tarefas Celery que precisariam propagar o contexto. Habilitar RLS sem esses testes criaria falsa sensação de segurança ou falhas intermitentes.

Critérios para reabrir: PostgreSQL real no CI; política de pooling definida; middleware que execute `SET LOCAL app.tenant_id` dentro de `ATOMIC_REQUESTS`; testes provando que uma conexão reaproveitada não herda o tenant anterior e que tarefas assíncronas definem o contexto explicitamente.

## Estado ao fim da fundação E0/E1 (2026-12-02)

Implementado e verificado com PostgreSQL 17 no Docker Compose:

- isolamento por tenant na aplicação;
- sessão única;
- convites e redefinição de senha;
- auditoria que só aceita inclusão;
- administração de funcionários;
- roteiro ponta a ponta com dois restaurantes.

Limitações conhecidas:

- **RLS adiado** (ver seção anterior). Uma consulta que esqueça o escopo do tenant não tem barreira no banco.
- **A auditoria só impede alterações na aplicação.** Não há trigger no banco; SQL direto ainda altera ou exclui eventos.
- **Expiração de sessão:** usa o padrão do Django (2 semanas, `SESSION_COOKIE_AGE`). O prazo definitivo e o timeout por inatividade continuam pendentes no PRD.
- **Desempenho da revogação de sessões:** `revoke_user_sessions` percorre as sessões ativas do banco. É suficiente para o volume inicial; volumes maiores pedem um índice por usuário (por exemplo, uma tabela de vínculo usuário–sessão).
- **E-mail e hospedagem:** o provedor de e-mail e a hospedagem não foram escolhidos. Em desenvolvimento os e-mails saem no console. `FRONTEND_URL` precisa ser configurada em cada ambiente.
- **Tempo de resposta da redefinição de senha:** o e-mail é enviado de forma síncrona apenas quando a conta existe. Com SMTP real, a diferença de tempo pode revelar se a conta existe. Isso se resolve quando o envio de e-mails passar para a fila assíncrona (Celery).
- **Pendências do PRD:** MFA administrativo, política de retenção (DP-015), cadastro público e painel de superadministrador continuam fora do escopo.
- **CI:** o pipeline foi validado localmente em container com os mesmos comandos, mas ainda não rodou no GitHub. Há avisos de auditoria em dependências de desenvolvimento do frontend (Vitest/tinypool); o CI audita apenas as dependências de produção.

## Decisões do E2: configuração operacional (2026-12-05)

- **Versionamento por área.** Hours, reservation-rules, menu e knowledge têm versões próprias (uma tabela de versões por área). Há no máximo um rascunho por área e restaurante; publicar valida, numera a versão e arquiva a anterior; o histórico é preservado. São auditados: rascunho criado, rascunho descartado, versão publicada (área, números anterior e novo, contagens de mudanças) e perfil do restaurante alterado (só os nomes dos campos), além das negações de permissão; salvar o conteúdo de um rascunho não gera evento. Itens e categorias do cardápio têm chaves UUID estáveis entre versões, atribuídas pelo servidor, e só chaves já pertencentes ao restaurante são aceitas. Restaurar versões antigas fica fora do escopo.
- **Feriados só nacionais, com Carnaval e Corpus Christi como ponto facultativo.** Usa-se o pacote `holidays`: a categoria padrão vira `feriado`; da categoria opcional entram só Carnaval (segunda e terça), Quarta-feira de Cinzas e Corpus Christi, marcados como `ponto facultativo` e escolhidos pela distância à Páscoa (`dateutil.easter`), não pelo nome traduzido do pacote. Os demais opcionais (Dia do Servidor Público, 24/12, 31/12) ficam de fora. Feriados e pontos facultativos só marcam a data e nunca mudam o horário; feriados estaduais e municipais não são tratados; uma exceção de data cadastrada prevalece. *(Decisão de 2026-12-05.)*
- **Fuso do restaurante.** Cada restaurante tem fuso IANA (padrão `America/Sao_Paulo`); a "data de hoje" é sempre calculada nele. Períodos que atravessam a meia-noite são recusados.

## Decisões do E3: integração com o WhatsApp (2026-12-05)

- **Celery com o banco como garantia.** O Celery (corretor Redis, `acks_late`) executa o processamento e o envio, mas a fonte da verdade é o banco: o webhook grava o evento (chave única) antes de responder 200, e o envio grava a mensagem de saída (outbox) antes de enfileirar. Se o corretor estiver fora do ar, o webhook ainda responde 200 e o item fica no banco. A tarefa `requeue_stale` (beat, a cada 60 s) reenfileira itens com mais de 2 minutos **cuja cadeia de tentativas nunca começou** (`attempts == 0`). Uma cadeia que já começou tem o próprio limite de tentativas e não é reenfileirada, para não empilhar cadeias e estourar o máximo. Tentativas: 6 no envio, a partir de 10 s; 5 no processamento, a partir de 5 s.
- **Outbox e janela de 24 h.** Toda mensagem enviada nasce como registro pendente. Só sai com a conexão `active` e dentro de 24 h da última mensagem recebida do cliente na conversa; fora disso fica "não enviada (fora da janela)". Pendentes são enviados quando a conexão é reativada. O E3 não envia mensagem iniciada pelo restaurante nem usa templates (DP-019).
- **Token cifrado com MultiFernet.** O token de acesso fica cifrado no banco com chaves de `WHATSAPP_TOKEN_KEYS` (a primeira cifra, todas decifram, o que permite rotação). A chave nunca é derivada de `SECRET_KEY`. A produção recusa a chave de desenvolvimento e `WHATSAPP_FAKE_GRAPH=true` (configuração que falha fechada).
- **Tabela provisória de erros.** Os erros da Graph API são classificados por uma tabela provisória (credencial, temporário, permanente) até a documentação real ser confrontada com o teste na Meta. Erro de credencial leva a conexão a `failed`, com alerta no painel e e-mail ao administrador.
- **Verificação da conexão pela primeira mensagem recebida.** O número é verificado na Graph API ao conectar, mas a conexão só passa de `connecting` para `active` quando chega a primeira mensagem naquele número, o que prova que o webhook e a assinatura funcionam de ponta a ponta. Mensagens recebidas são gravadas em qualquer estado.
- **Falha só se recupera por reconexão (R1).** `mark_active` só faz a transição `connecting` para `active`. Uma conexão `failed` continua `failed` quando chegam mensagens (elas são gravadas) e só volta com uma nova execução de `connect_whatsapp`, que a põe em `connecting`. Custo se estiver errado: o administrador precisa pedir a reconexão após uma falha transitória de credencial.
- **Reenfileirar só o que nunca começou (R6).** Ver `requeue_stale` acima.
- **Webhook.** O tenant vem só do `phone_number_id` vinculado no banco; número desconhecido é ignorado, não é erro. Assinatura HMAC-SHA256 validada sobre o corpo bruto antes de qualquer gravação; corpo limitado a 1 MB; limite de 600/min por endereço; eventos de mensagem com chave `msg:<wamid>` e de status com `status:<wamid>:<status>`, o que deduplica reentregas.
- **Privacidade.** Números aparecem mascarados no painel e nos logs; tokens, segredos e conteúdo de mensagens não vão para logs, auditoria nem respostas de erro. Mídia (áudio, imagem, documento, figurinha) é registrada como tipo, sem download. Há uma conversa por cliente no E3.
- **FakeGraphClient.** Em desenvolvimento e no roteiro ponta a ponta, `WHATSAPP_FAKE_GRAPH=true` troca a Graph API por um cliente simulado.
- **Pendências.** Teste com a Meta real (depende do app e do número de teste), templates e mensagens fora da janela (DP-019), política de retenção das mensagens (DP-015), alerta de webhook sem eventos e Embedded Signup.

## Decisões do E4: conversas e atendimento humano (2026-12-05)

- **Estado na conversa, com transições condicionais.** O estado (`automation`, `waiting_human`, `human`, `closed`), o responsável e os tempos ficam na própria conversa. Toda transição é um UPDATE condicional ao estado de origem (e ao responsável, quando importa); quem perde a corrida recebe 409 com mensagem em pt-BR, sem estado intermediário. Ressalva: `deliver()` mantém os locks da mensagem e da conversa durante a chamada HTTP à Graph API (timeout de 15 s); enquanto um envio está em andamento, ações e o processamento de mensagens recebidas daquela conversa podem esperar até esse timeout. Aceitável no piloto; a evolução é liberar o lock durante a chamada HTTP. O histórico (RF-CHAT-008) é gravado na mesma transação. Custo: uma consulta a mais por transição para reler a conversa.
- **Exclusão entre automação e humano no envio.** A mensagem automática (`sent_by` nulo) nunca sai com a conversa em `human`: na hora do envio, sob lock da mensagem e depois da conversa, o envio confere o estado e cancela a mensagem se for o caso. A ordem de locks é sempre mensagem, depois conversa, para evitar deadlock com as transições. A resposta humana sai em qualquer estado, pois já foi escrita por uma pessoa, e respeita a janela de 24 h.
- **Roteamento isolado para o E5.** `route_inbound` é o único ponto que decide o que fazer com uma mensagem recebida. Hoje ele manda tudo para `waiting_human`, com motivo por tipo de mensagem. O E5 (IA) o substitui sem tocar no restante do fluxo.
- **Consulta periódica em vez de websocket.** A caixa de entrada e a conversa aberta fazem polling; a conversa aberta não recarrega enquanto há texto digitado. Evita canal persistente, Redis pub/sub e autenticação de socket no piloto. Custo: atraso de alguns segundos; reavaliar com mais volume.
- **Alertas e devolução por varredura.** A tarefa `sweep_conversations` (beat, a cada 60 s) sobe o alerta aos 30 e 60 minutos sem atividade humana e devolve a conversa para Automação ativa (aba Automáticas) às 2 h, também por UPDATE condicional.
- **Permissões.** Tenant sempre de `request.user`; conversa de outro restaurante dá 404; ações negadas dão 403 com `authorization.denied` auditado. Só o responsável responde; admin e gerente transferem para si e concluem ou devolvem conversas de outras pessoas.
- **Fora do escopo.** IA e transcrição, templates (DP-019), mídia, notificações externas, dashboard e respostas rápidas.


## Decisões do E5: respostas automáticas com IA (2026-12-05)

- **Laço próprio na Messages API, não agente hospedado.** O worker monta o contexto, chama a Messages API da Anthropic, executa as ferramentas no backend (o restaurante vem sempre da conversa, nunca do modelo) e grava a resposta no outbox do E3. Um agente hospedado guardaria sessões com dados pessoais de clientes no provedor, exigiria que as ferramentas lessem o nosso banco com as regras de tenant e teria cobrança extra por tempo de sessão. Custo: manter o laço, os limites e o tratamento de falhas (máximo de rodadas de ferramenta, prazo total de 60 s, saída de até 1000 caracteres; qualquer falha encaminha para um humano).
- **Dados publicados no contexto, com cache, em vez de busca vetorial.** A base publicada de um restaurante (cardápio, horários semanais, regras públicas de reserva, conhecimento) cabe inteira no contexto e fica no cache de prompt; só o momento atual e o histórico variam. Horários de datas específicas e feriados passam por uma ferramenta, que aplica exceções e feriados. Busca vetorial fica para bases grandes.
- **Minimização.** Para a Anthropic vão só o texto das últimas mensagens (24 h, no máximo 20, com transcrições), o nome do perfil e os dados publicados; nunca telefone, `wa_id` nem dados de outros clientes. Capacidades internas (como a lotação) não entram no contexto. Logs e `AssistantRun` guardam só ids, resultado, ferramentas e tokens, sem conteúdo. A Anthropic passa a ser subprocessador (ver pendência do aviso de privacidade no handoff do E5).
- **Transcrição local.** Whisper aberto (faster-whisper, modelo pequeno, CPU) num serviço Celery próprio, numa fila separada (`transcription`), com o modelo embutido na imagem. O áudio não sai da plataforma, é apagado após a transcrição e não há custo por uso.
- **Textos fixos de encaminhamento.** O modelo só escolhe o motivo entre uma lista fechada (ferramenta `encaminhar_atendimento`); o aviso ao cliente é sempre um texto fixo do sistema, assim como os avisos de mídia, de áudio sem transcrição, de limite e de falha. Isso impede que o modelo prometa algo (como desconto ou reserva) ao encaminhar e torna a avaliação determinística.
- **Execução idempotente e segura.** Cada execução é registrada por mensagem de origem (`AssistantRun`); reentrega não duplica resposta, e mensagens novas do cliente durante a espera substituem a execução anterior (debounce de 4 s). Se o cliente pede um funcionário ou um humano assume no meio, a resposta automática não sai. A produção recusa `ASSISTANT_FAKE=true`.
- **Avaliação sob demanda.** O comando `run_assistant_scenarios` roda cenários do Anexo C.5 contra a API real num restaurante de exemplo revertido ao final; a suíte automatizada usa um cliente falso.
- **Fora do escopo.** Reservas pela IA e os cenários C.5 nº 3 a 12 (E6); limites de custo definitivos (DP-017).

## Decisões do E6, parte 1: reservas no painel (2026-12-05)

- **Trava por restaurante e dia, vagas calculadas na hora.** Não há tabela de vagas pré-calculadas. Toda gravação que ocupa vaga (criar, alterar, aprovar) abre uma transação, trava com `select_for_update` a linha `ReservationDay(restaurant, date)` (criada se não existir), recalcula as violações lendo as reservas do dia e só então grava a reserva e o evento. Alteração entre datas trava os dois dias em ordem crescente, para evitar deadlock. Uma única fonte de verdade: mudar regras ou horários vale na hora, sem reconstruir contadores. Custo: gravações do mesmo restaurante e dia ficam em fila (irrelevante nesta escala). Alternativas descartadas: contadores pré-calculados (podem divergir) e isolamento serializable com repetição (erros espalhados, comportamento difícil de testar). A concorrência é testada no PostgreSQL.
- **Turno e capacidade.** Turno é cada período de `effective_hours`; a capacidade soma pessoas das reservas que ocupam vaga no turno, e o limite por horário conta reservas. Campo de regra vazio significa que a regra não limita (janela até o fechamento, grade de 15 min, tolerância 0). Cancelar, recusar, concluir e expirar são UPDATE condicionais, sem trava do dia, porque só liberam vaga; cancelar duas vezes é idempotente.
- **Forçar.** Administrador e gerente podem confirmar fora das regras, menos `no_rules`, `closed` e `in_past`. A API exige `force: true` e devolve antes as violações (409); o atendente que manda `force` recebe 403 (auditado). A reserva guarda `forced` e os códigos, e o evento registra quem forçou.
- **Estado `expired` ("Encerrada sem comparecimento").** A tarefa `reservations.sweep` (beat, 60 s) expira reservas que ocupam vaga depois do horário mais a tolerância. Não é "falta": só registra que a vaga foi liberada. Pode ser corrigido para `completed` até o fim do mesmo dia, sem passar pelas regras de vaga.
- **Estado `declined` ("Recusada").** Desfecho do pendente recusado, separado de `cancelled` para o histórico e para relatórios futuros. Pendentes não ocupam vaga e nunca expiram.
- **Alertas calculados, não enviados.** O alerta de 30 minutos conta só o tempo em que o restaurante está aberto e é marcado pela varredura; o painel mostra o contador por consulta periódica. Sem WhatsApp ou e-mail (DP-019).
- **Privacidade e fora das regras.** Nome, telefone e observação nunca vão para logs, auditoria nem `ReservationEvent.changes` (só data, horário e pessoas, antigo e novo, e nomes dos demais campos). Reservas existentes não mudam de estado quando a configuração muda: a leitura do dia as marca "Fora das regras atuais".
- **Pendências desta parte.** O resumo do mês faz cerca de 31 consultas de horário por carga; o menu e a aba do dia consultam o mesmo endpoint do dia cada um por conta própria (duplicidade de polling).

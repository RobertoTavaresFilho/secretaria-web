# Design: integração WhatsApp (E3)

## Intenção

Entregar o épico E3 do PRD v1.4: ligar o número de WhatsApp de cada restaurante ao sistema, de forma segura e sem perder mensagens.

- Receber as mensagens dos clientes pelo webhook oficial da Meta (WhatsApp Cloud API).
- Descobrir de qual restaurante é cada mensagem.
- Evitar duplicados e guardar tudo antes de processar.
- Enviar mensagens com novas tentativas e acompanhar o status de entrega.
- Mostrar ao restaurante o estado da conexão.

O E3 é a base de comunicação dos épicos seguintes. O E4 (atendimento humano) e o E5 (IA) vão ler as mensagens que o E3 grava e enviar respostas pelo canal que o E3 cria. Os lembretes do E6 também vão usar esse canal. Ao fim do E3, a única mensagem automática enviada é a boas-vindas da primeira conversa (RF-WA-010). Ninguém mais responde os clientes ainda.

## Usuários e sucesso

- **Equipe da plataforma:** conecta, reconecta e troca o token do número de cada restaurante por comando interno (DP-028).
- **Administrador do restaurante:** vê o estado da conexão e as últimas mensagens, edita o nome da atendente virtual e o texto da boas-vindas, e pode desconectar o número.
- **Gerente:** vê o estado da conexão e as últimas mensagens, sem editar.
- **Atendente:** não acessa a tela do WhatsApp no E3. Ele conversa com clientes na caixa de entrada do E4.

O épico está pronto quando:

1. Uma mensagem enviada por um cliente ao número conectado aparece no painel do restaurante certo, e só nele.
2. O mesmo evento entregue duas ou mais vezes pela Meta gera uma única mensagem.
3. A boas-vindas sai uma única vez, na primeira conversa de cada cliente, e o status dela (enviada, entregue, lida ou falhou) aparece no painel.
4. Uma falha temporária no envio gera novas tentativas com intervalo crescente. Uma falha definitiva fica registrada e visível.
5. Com o Redis ou o worker fora do ar, nenhuma mensagem recebida se perde; ela é processada quando o serviço volta.
6. Um token inválido ou revogado deixa a conexão "Com falha", com alerta no painel e por e-mail ao admin, e nada automático é enviado até a reconexão.
7. Testes ponta a ponta com uma Meta simulada cobrem recebimento, envio, webhook repetido, falha temporária e reconexão (saída do E3 no PRD). O teste com a Meta real fica para quando o responsável do produto providenciar o app e o número de teste.

## Decisões tomadas com o responsável pelo produto

- **Conexão manual assistida no piloto (DP-028, 2026-12-05).** A equipe da plataforma cadastra o número e o token com apoio do restaurante. O fluxo guiado da Meta (Embedded Signup) fica para a Fase 4.
- **O app e o número de teste da Meta ainda serão providenciados** pelo responsável do produto. O E3 é construído e testado contra uma Meta simulada, e a verificação real vem depois.
- **Escopo do painel: base mais histórico só leitura.** A tela "WhatsApp" mostra estado da conexão e "Últimas mensagens". Responder pelo painel fica no E4.
- **Personalização no E3: nome da atendente virtual e texto da boas-vindas** (parte de RF-WA-011). A foto e a mensagem de encerramento ficam para o E4/E5, onde são usadas.
- **Templates e mensagens fora da janela de 24h ficam fora** (DP-019 em aberto, RF-WA-015 PROPOSTO).

## Abordagens consideradas

1. **Celery + Redis, com o banco como garantia (escolhida, decisão da engenharia).**
   - O webhook grava o evento no Postgres com o identificador da Meta como chave única, responde 200 e enfileira o processamento no Celery depois do commit.
   - Uma tarefa periódica reenfileira eventos e envios parados. Se o Redis cair, nada se perde.
   - Motivo da escolha: é a stack sugerida no PRD (§9.1). O Celery traz prontos as novas tentativas com backoff, o agendamento e as tarefas periódicas que E4, E5 e E6 também vão usar. O banco continua sendo a fonte da verdade.
2. **Fila só no banco, com worker próprio.**
   - Tem um componente a menos.
   - Foi descartada porque exigiria construir à mão retry, agendamento e fila de falhas que o Celery já resolve.
3. **Processar dentro do webhook.**
   - Foi descartada: o PRD exige processamento assíncrono com retry (RF-WA-007, RNF-PERF-002), e a Meta reenvia eventos quando a resposta demora.

## Escopo

### Conexão do número (comando interno)

- Um comando de gestão, no padrão do `provision_tenant`, conecta o número de um restaurante. Ele recebe o slug do restaurante, o identificador do número na Meta (`phone_number_id`), o identificador da conta empresarial (WABA), o número em formato de exibição e o token de acesso.
- O token é guardado **criptografado** no banco (RF-WA-009, RNF-SEC-005/006), com uma chave própria vinda do ambiente, separada da `SECRET_KEY`, que permite rotação. O token nunca aparece em log, resposta de API ou tela.
- **Verificação da conexão** *(decisão da engenharia)*. A Meta só aceita mensagem livre para quem escreveu nas últimas 24h, e templates estão fora do escopo. Por isso a verificação não envia mensagem para fora:
  1. O comando primeiro consulta o número na Graph API com o token informado. Se o token ou o identificador forem inválidos, o comando falha com mensagem clara e nada é salvo.
  2. Com a consulta aprovada, a conexão é salva como **Conectando**, e o comando orienta a equipe a mandar uma mensagem de qualquer celular para o número do restaurante.
  3. O primeiro evento válido do webhook para esse número muda o estado para **Ativo**. Essa mensagem é tratada como a de qualquer cliente, então ela também testa a boas-vindas e o envio.
  4. Não há prazo: a conexão fica em Conectando até chegar um evento, e o painel mostra esse estado.
- O mesmo comando, executado de novo, reconecta ou troca o token: verifica o token na Graph API, volta a Conectando e repete a verificação. Outro comando (ou opção) desconecta.
- Um número (`phone_number_id`) pertence a no máximo um restaurante, garantido no banco. Cada restaurante tem no máximo uma conexão.
- **Desconectado** *(decisão da engenharia)*: o vínculo do número com o restaurante continua. As mensagens recebidas continuam sendo gravadas (nada se perde), mas nada é enviado. Uma reconexão mantém todo o histórico. Liberar o número para outro restaurante fica fora do E3.
- Estados (Anexo B.3): **Não conectado, Conectando, Ativo, Com falha, Desconectado**.

### Recebimento (webhook)

- Um endpoint público recebe os eventos da Meta. A rota GET responde ao desafio de verificação do webhook com o token de verificação configurado.
- Toda chamada POST passa pela **validação da assinatura** (`X-Hub-Signature-256`, HMAC-SHA256 com o segredo do app) antes de qualquer outra coisa. Assinatura inválida retorna 403 e não grava nada. O payload é validado e limitado em tamanho, e o endpoint tem rate limiting generoso (RNF-SEC-008).
- O restaurante é descoberto pelo `phone_number_id` do evento. Evento de um número desconhecido é registrado e descartado, sem erro para a Meta.
- Cada evento é gravado como `WebhookEvent` (PRD §10) com o identificador da Meta como chave única **antes** de responder 200 (RF-WA-005/006). Um evento repetido é reconhecido pela chave e não é processado de novo.
- O processamento roda na fila e faz quatro coisas:
  - cria ou encontra o cliente pelo número de WhatsApp (RF-CUST-001);
  - cria ou encontra a conversa;
  - grava a mensagem (`Message`, com o identificador da Meta como chave única);
  - atualiza o status das mensagens enviadas (enviada → entregue → lida, ou falhou).
- Tipos de mensagem: o texto é guardado. Áudio, imagem, documento, localização e figurinha são guardados com o tipo e o identificador da mídia, sem baixar o arquivo, e aparecem no painel como "Áudio recebido", "Imagem recebida" etc. A transcrição e o encaminhamento (RF-WA-016) ficam para o E4/E5.
- **Novas tentativas:** um processamento que falha volta para a fila com intervalo crescente. Depois de um número máximo de tentativas, o evento fica marcado como falho, com o erro registrado, para a equipe investigar (fila de falhas, RNF-REL-003). Uma tarefa periódica reenfileira eventos que ficaram parados, por exemplo porque o Redis estava fora quando chegaram.

### Envio

- Toda mensagem a enviar é gravada primeiro como `Message` de saída, com estado pendente, e o envio à Meta acontece na fila. O padrão é *outbox*: gravar no banco e só depois enviar.
- Uma falha temporária (rede, 5xx, limite de taxa da Meta) gera novas tentativas com backoff. Uma falha definitiva marca a mensagem como falhou, com o motivo, e ela aparece assim no painel (Anexo B.4).
- **Erro de token** (token expirado, revogado ou sem permissão): a conexão vira **Com falha**, aparece um alerta no painel e sai um e-mail para os administradores do restaurante. Nenhuma mensagem automática é enviada enquanto a conexão não estiver Ativa. As mensagens recebidas continuam sendo gravadas (Anexo B.4, RNF-REL-001).
- **Boas-vindas (RF-WA-010):** na primeira mensagem de um cliente ao restaurante, sai uma única vez, esteja o restaurante aberto ou fechado. Ela usa o texto configurado pelo admin. Se o admin ainda não configurou o texto, nada é enviado e o painel avisa que falta configurar. *(Decisão da engenharia:)* um texto configurado depois vale só para clientes novos; não há envio retroativo.
- O envio respeita a janela de 24h: a boas-vindas é sempre resposta a uma mensagem do cliente. O E3 não envia nada iniciado pelo restaurante.
- **Conexão fora de Ativo** *(decisão da engenharia)*: mensagens a enviar ficam pendentes enquanto a conexão não estiver Ativa. Quando ela volta a Ativo, cada pendente é enviada se a janela de 24h daquela conversa ainda estiver aberta. Se a janela fechou, a mensagem é marcada como "não enviada (fora da janela)" e aparece assim no painel. Nada é enviado fora da janela.
- **Classificação dos erros da Meta** *(decisão da engenharia, provisória)*: o builder define uma tabela de códigos que separa três casos: falha temporária (novas tentativas), falha definitiva da mensagem (só aquela mensagem falha) e erro de credencial (a conexão vira Com falha). Na dúvida, o erro conta como falha da mensagem, e não da conexão, para não derrubar a conexão nem disparar e-mail por engano. A tabela fica documentada no código e deve ser revista no teste com a Meta real.

### Clientes, conversas e mensagens (base para o E4)

- `Customer`: restaurante e número de WhatsApp, únicos juntos. Nome e telefone de contato (RF-CUST-002/003) ficam para quando a IA ou o humano os pedirem (E4/E5). No E3, o nome de perfil enviado pela Meta pode ser guardado como apelido.
- `Conversation`: restaurante e cliente, com estado. O E3 cria só o estado inicial ("Automação ativa", §11.2). As transições para atendimento humano são do E4.
- `Message`: conversa, direção (recebida ou enviada), tipo, conteúdo, identificador da Meta, status e instantes em UTC.
- Tudo com escopo de tenant, no padrão `TenantScopedQuerySet`.

### Tela "WhatsApp" no painel

```
WhatsApp
Status: ● Ativo          Número: +55 85 99999-0000
[Desconectar]  (admin)

Atendente virtual (admin edita; gerente só vê)
  Nome da atendente: [Ana            ]
  Boas-vindas:       [Olá! Sou a Ana, do Restaurante Alfa...]
  [Salvar]

Últimas mensagens
  05/12 19:42  Maria (+55 85 9....-1234)  ← "Vocês abrem amanhã?"
  05/12 19:42  Atendente virtual          → "Olá! Sou a Ana..."   ✓✓ entregue
  05/12 18:10  +55 85 9....-5678          ← Áudio recebido
```

- Admin e gerente veem a tela. O atendente não.
- Só o admin edita o nome e a boas-vindas, e só ele desconecta (com confirmação). Conectar e reconectar são feitos pela equipe da plataforma no piloto, e a tela orienta o admin a pedir apoio.
- "Últimas mensagens" é só leitura: lista paginada das mensagens mais recentes do restaurante, de todas as conversas, com contato, direção, texto ou tipo, horário local e status de entrega. Não há busca nem filtro no E3.
- Estado "Com falha" mostra um aviso destacado com o motivo, sem dados técnicos sensíveis, e orienta a pedir a reconexão.
- O checklist de primeiros passos ganha o item "WhatsApp", com os estados conectado, não conectado e com falha.

### Auditoria

Registrar no padrão do E1, sem tokens nem conteúdo de mensagens:

- conexão criada ou reconectada, e token trocado (ator: equipe da plataforma ou comando);
- desconexão pelo admin;
- conexão em falha, com o motivo resumido;
- nome da atendente ou boas-vindas alterados (campos alterados).

### Infraestrutura

- Celery com Redis como broker. O worker e o agendador periódico entram no Docker Compose e na documentação.
- Configurações novas pelo ambiente: segredo do app da Meta, token de verificação do webhook, chave de criptografia dos tokens e versão da Graph API. Em produção, a ausência delas faz a configuração falhar fechada, como no E1.
- Um cliente da Graph API isolado num módulo próprio, para que os testes usem uma Meta simulada sem rede.

## Fora do escopo

- Templates, lembretes e qualquer mensagem iniciada pelo restaurante fora da janela de 24h (DP-019, RF-WA-015).
- Responder pelo painel, fila de atendimento humano e assumir conversa (E4).
- IA, transcrição de áudio e encaminhamento de mídia (E5, RF-WA-016).
- Mensagem de encerramento e foto da atendente (E4/E5).
- Embedded Signup e conexão feita pelo próprio restaurante (Fase 4).
- Alerta automático à plataforma quando o webhook fica sem eventos por tempo anormal (Anexo B.4). Fica para a etapa de observabilidade; no E3 só há registro em log.
- Download e armazenamento de arquivos de mídia.
- Política de retenção de mensagens (DP-015 em aberto). No piloto, as mensagens são mantidas até essa decisão; o modelo não deve impedir uma exclusão ou anonimização futura por cliente (RF-CUST-007).

## Restrições

- Nada de requisito PROPOSTO ativado (GAP-04).
- O cliente da API nunca escolhe o tenant. No webhook, o tenant vem só do `phone_number_id` vinculado no banco.
- Tokens, segredos e conteúdo de mensagens nunca vão para logs (RNF-SEC-007). Números de telefone em logs aparecem mascarados.
- Instantes em UTC; exibição no fuso do restaurante.
- Testes positivos e negativos de permissão e isolamento para cada endpoint novo, como no E1 e no E2.
- Textos de interface em português do Brasil.

## O que fica para o builder

- Nomes de apps, modelos e rotas, e o formato exato das APIs do painel.
- Como modelar o evento bruto e a deduplicação de eventos de status (que não têm identificador próprio além do da mensagem e do estado).
- Biblioteca de criptografia (por exemplo, `cryptography` com Fernet/MultiFernet) e formato da chave.
- Número máximo de tentativas, curva de backoff e intervalo da tarefa de reenfileiramento.
- Tamanho da página de "Últimas mensagens".
- Como o comando recebe o token sem deixá-lo no histórico do shell (por exemplo, leitura da entrada padrão ou variável de ambiente).
- A tabela provisória de códigos de erro da Meta (ver Envio).
- Ordem de implementação e divisão em tarefas.

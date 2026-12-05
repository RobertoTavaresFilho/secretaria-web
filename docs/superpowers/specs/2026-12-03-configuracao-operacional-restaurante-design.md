# Design: configuração operacional do restaurante (E2)

## Intenção

Entregar o épico E2 do PRD v1.4. O administrador do restaurante deve conseguir cadastrar e publicar, pelo painel, tudo o que a IA (E5) e as reservas (E6) vão consultar:

- dados do restaurante;
- horários e exceções;
- regras de reserva;
- cardápio;
- base de conhecimento.

A regra central vem do PRD (RF-KB-005, RF-KB-007, RF-KB-008, RF-MENU-011). **Somente conteúdo publicado é consumido.** Uma edição em andamento nunca chega à IA nem às reservas.

Os módulos E3 a E6 ainda não existem. O E2 entrega os dados, as telas e um contrato de leitura do conteúdo publicado, que esses épicos vão usar.

## Usuários e sucesso

- **Administrador:** cadastra, revisa e publica. Só ele edita (matriz do §7, RF-KB-003).
- **Gerente:** vê o cardápio e a base de conhecimento publicados, sem editar (RF-KB-004).
- **Atendente:** não acessa essas telas.

O épico está pronto quando:

1. O admin de um restaurante provisionado consegue preencher e publicar as quatro áreas pelo painel, sem ajuda técnica.
2. Uma alteração não publicada nunca aparece no contrato de leitura.
3. Cada publicação registra autor, data e hora, versão anterior e nova versão (RF-KB-009).
4. Nenhum dado de um restaurante é visível ou alterável por outro, com testes negativos no padrão do E1.

## Decisões tomadas com o responsável pelo produto

- **Aprovar significa rascunho e depois publicar.** O admin edita um rascunho sem efeito algum e decide quando clicar em "Publicar". Até lá vale a versão publicada anterior. Não há segundo aprovador (continua valendo um admin por restaurante).
- **Cada área publica separadamente.** Horários, regras de reserva, cardápio e base de conhecimento têm cada uma seu rascunho, sua publicação e seu histórico. Corrigir o cardápio não arrasta uma mudança inacabada de horário.
- **Um mesmo dia pode ter vários períodos de funcionamento** (por exemplo, almoço e jantar). **A janela de reservas vale para a abertura de cada período**: com períodos às 12:00 e às 19:00 e janela de 30 minutos, aceitam-se reservas das 12:00 às 12:30 e das 19:00 às 19:30.
- **Feriados no piloto:** feriados nacionais automáticos mais exceções cadastradas pelo restaurante. Estaduais e municipais (RF-HOL-001) ficam para depois, porque não há fonte confiável e gratuita para os municipais.
- **Num feriado sem exceção cadastrada, o restaurante funciona normalmente.** O feriado só aparece marcado na tela. Para fechar ou mudar o horário, o admin cadastra uma exceção.
- **Carnaval e Corpus Christi aparecem como ponto facultativo** *(decisão de 2026-12-05)*: além dos feriados nacionais, a lista mostra Carnaval (segunda e terça), Quarta-feira de Cinzas e Corpus Christi, marcados como "ponto facultativo"; os nacionais aparecem como "feriado". Outros pontos facultativos (Dia do Servidor Público, 24/12, 31/12) não aparecem. Como os feriados, eles só marcam a data e não mudam o horário.
- **Itens do cardápio não acabam** *(revisão de 2026-12-05)*: decisão do responsável do produto em 2026-12-05: itens do cardápio não acabam; o cardápio é só referência. A disponibilidade diária ("acabou hoje"), prevista na primeira versão desta spec, foi removida por completo (endpoint, modelo, campo `available` e interruptor na tela).
- **Preço do cardápio:** cada item tem no máximo um preço. O restaurante-piloto trabalha com rodízio a preço fixo, e as bebidas têm preços próprios e distintos. Por isso o preço do item é opcional: um item sem preço aparece como incluído no rodízio. Variações de tamanho ou porção não entram; se aparecerem, viram itens separados.

## Abordagens consideradas

1. **Versões em tabelas relacionais por área (escolhida).**
   - Cada área tem uma tabela de versões com estado `rascunho`, `publicada` ou `arquivada`, e o conteúdo fica em tabelas normais ligadas à versão.
   - Publicar promove o rascunho e arquiva a versão anterior numa única transação. Para editar de novo, o sistema copia a versão publicada para um novo rascunho.
   - Motivo da escolha: o banco protege os dados que vão confirmar reservas reais (preço exato, horários coerentes, um rascunho por área), o modelo segue o do PRD (`MenuVersion`/`MenuItem`) e o E6 consegue calcular disponibilidade com consultas diretas.
2. **Cada versão como um documento JSON por área.**
   - É mais rápido de implementar e a comparação entre versões é trivial.
   - Foi descartada porque o banco não valida nada dentro do JSON e o E6 teria de calcular disponibilidade a partir dele.
3. **Tabela única com campos de "valor pendente".**
   - Foi descartada porque não comporta itens novos ou removidos de forma limpa e deixa frágil a reconstrução do histórico.

## Escopo

### Dados do restaurante (perfil)

- Campos: nome, telefone, endereço, CNPJ (só validação de formato, DP-010) e fuso horário IANA (RF-HOL-004).
- Não têm versão. A edição vale na hora e grava evento de auditoria com os campos alterados.
- O fuso horário é obrigatório. `provision_tenant` passa a aceitar o fuso; o valor padrão fica a critério do builder.
- Telefone, endereço e CNPJ podem ficar vazios em restaurantes já provisionados, até o admin preenchê-los.

### Área 1: horários e exceções

- **Semana padrão:** para cada dia, zero ou mais períodos `abertura`–`fechamento` em hora local. Períodos de um mesmo dia não se sobrepõem, e o fechamento é depois da abertura. Um período que atravessa a meia-noite fica a cargo do builder: pode ser suportado ou recusado com mensagem clara, desde que a decisão fique registrada.
- **Exceções por data:**
  - fechado o dia inteiro; ou
  - períodos especiais que substituem a semana padrão naquela data.
- **Feriados nacionais:** gerados automaticamente para o ano corrente e o seguinte, cada um com o tipo `feriado` ou `ponto facultativo` (Carnaval, Quarta-feira de Cinzas e Corpus Christi). Um feriado é só uma marcação na data e não muda o funcionamento: sem exceção cadastrada, vale a semana padrão.
- **Validação ao publicar:** é permitido publicar com todos os dias fechados, por exemplo em férias. *(decisão do executor)*
- Uma exceção cadastrada pelo restaurante sempre prevalece sobre o calendário automático (RF-HOL-003).
- Exceções e semana padrão fazem parte da mesma versão desta área.

### Área 2: regras de reserva

- Cinco valores, todos obrigatórios para publicar e nenhum com padrão fixo no sistema (RF-RES-006, RF-RES-007, RF-RES-031):
  - capacidade total, em pessoas;
  - limite de reservas por horário;
  - intervalo entre horários, em minutos;
  - janela após cada abertura, em minutos;
  - tolerância de atraso, em minutos.
- **Validação ao publicar:** os cinco valores são inteiros maiores que zero. *(decisão do executor)*
  - Não há relação obrigatória entre o limite por horário (conta reservas) e a capacidade (conta pessoas).
  - Uma janela maior que algum período de funcionamento publicado não bloqueia a publicação, mas a tela mostra um aviso.
- O contrato de leitura informa que as reservas estão indisponíveis para o restaurante enquanto esta área **ou** a área de horários não tiver versão publicada.
- As regras fixas do PRD (antecedência de 1 hora, faixas de 1–8, 9–10 e mais de 10 pessoas) não são configuráveis e ficam fora desta área. O cálculo de disponibilidade é do E6.

### Área 3: cardápio (cadastro manual)

- Categorias ordenáveis e itens com nome, descrição opcional, categoria e preço opcional.
- O preço é guardado em centavos inteiros (maior que zero quando informado), nunca em ponto flutuante. Um item sem preço é tratado como incluído no rodízio, tanto na tela quanto no contrato de leitura. As bebidas são o caso típico de item com preço próprio.
- O preço fixo do rodízio continua na base de conhecimento (área 4).
- **Identidade estável do item:** cada item tem uma chave que se mantém entre versões. Ela é necessária para comparar versões.
- O cardápio é só referência do que o restaurante oferece: não há disponibilidade diária de item (ver a revisão de 2026-12-05 nas decisões).
- Importação por PDF ou imagem, extração automática, comparação detalhada e restauração de versões ficam na Fase 3 (E8).

### Área 4: base de conhecimento

- Categorias fixas do RF-KB-002, sem os itens que já têm área própria:
  - como chegar ou localização (texto livre que complementa o endereço do perfil);
  - contato adicional;
  - estacionamento;
  - formas de pagamento;
  - rodízio, com preços e condições;
  - informações complementares;
  - perguntas frequentes, como uma lista de pares pergunta e resposta.
- Horários e regras de reserva **não** se repetem aqui. A fonte única deles são as áreas 1 e 2, para a IA nunca receber dois valores diferentes para a mesma coisa.
- Todas as categorias passam por rascunho e publicação. O PRD *permite* que dados gerais e FAQ entrem em vigor na hora (RF-KB-006), mas não obriga; um fluxo único evita que o admin precise saber o que é crítico.
- Preços do rodízio são texto livre dentro da base, sem cálculo. Se o rodízio precisar de valores estruturados, isso é uma decisão posterior.

### Regras comuns às quatro áreas

- Cada área tem no máximo **um rascunho aberto** por restaurante, garantido por uma constraint no banco.
- **Criar rascunho:** copia a versão publicada, ou começa vazio se nunca houve publicação. Se já existe um rascunho, devolve o existente.
- **Descartar rascunho:** apaga o rascunho e não afeta a versão publicada.
- **Publicar:**
  - valida a área inteira (regras de cada área);
  - transforma o rascunho em versão `publicada` com número sequencial por área;
  - arquiva a anterior e grava auditoria (autor, número anterior e novo, resumo das mudanças por contagem de adicionados, alterados e removidos);
  - roda numa transação com bloqueio, de modo que duas publicações simultâneas não podem produzir duas versões vigentes.
- **Histórico:** lista de versões com número, autor e data. Abrir uma versão antiga é só leitura. Restaurar uma versão antiga está fora do escopo, mas o modelo não deve impedir fazer isso depois copiando a versão antiga para um rascunho novo.
- **Indicação de pendência:** a tela de cada área mostra se há rascunho com alterações não publicadas.
- **Permissões:** criar, editar, descartar e publicar são só do admin.
  - O gerente lê apenas a versão publicada do cardápio e da base de conhecimento.
  - Horários e regras de reserva publicados podem ser lidos por admin e gerente.
  - O atendente não lê nenhuma das áreas por estas telas.
  - Tudo é validado no backend. Recursos de outro tenant retornam 404, e perfil sem permissão retorna 403, como no E1.

### Contrato de leitura para os próximos épicos

Funções de serviço no backend, sem endpoint público novo para a IA. Cada uma recebe o restaurante e devolve só conteúdo publicado:

- horários efetivos de uma data local (semana padrão + exceções + feriados, já resolvidos) e o fuso do restaurante;
- regras de reserva publicadas, ou a indicação de que não existem;
- cardápio publicado, com a indicação de item incluído no rodízio;
- base de conhecimento publicada, por categoria.

Os testes provam que um rascunho nunca aparece nessas funções.

### Telas do painel (frontend)

Seguem o padrão do E1: React, rotas protegidas, estados de carregamento, vazio e erro (Anexo A.4).

- **Dados do restaurante:** formulário simples.
- **Horários e feriados:** semana padrão com períodos por dia, lista de exceções e feriados (com o tipo: feriado ou ponto facultativo) do ano corrente e do seguinte.
- **Configurações de reserva:** os cinco campos.
- **Cardápio:** categorias e itens.
- **Base de conhecimento:** uma seção por categoria e a lista de perguntas frequentes.

Nas quatro áreas versionadas:
- um aviso de "alterações não publicadas";
- os botões "Publicar" (com confirmação mostrando o resumo das mudanças) e "Descartar rascunho" (com confirmação);
- o histórico de versões.

Na tela inicial do admin, um **checklist de primeiros passos** mostra quais das quatro áreas já têm versão publicada e se o perfil está completo.

O gerente vê o cardápio e a base de conhecimento em modo de leitura.

Tudo responsivo. Acessibilidade conforme WCAG 2.2 AA no que for aplicável a formulários.

### Auditoria

Usa o `record_event` do E1, ampliando a lista de chaves permitidas nos metadados.

Eventos novos:
- perfil alterado (só os nomes dos campos);
- rascunho criado e descartado;
- versão publicada (área, número anterior e novo, contagens).

Negações de permissão continuam sendo registradas pelo mecanismo existente.

## Fora do escopo

- Importação de cardápio por PDF ou imagem, extração, comparação detalhada e restauração de versões (Fase 3, E8).
- Feriados estaduais e municipais.
- Cálculo de disponibilidade, criação de reservas e qualquer uso das regras (E6).
- Consumo pela IA, prompts e busca na base (E5).
- WhatsApp e tela "Atendente virtual" (nome, foto, mensagens): ficam com E3/E5.
- Segundo aprovador ou vários administradores.
- Cadastro público e painel da plataforma (Fase 4).

## Restrições

- Tudo o que pertence a um restaurante exige escopo de tenant em consultas e APIs, no padrão `TenantScopedQuerySet` do E1. O cliente nunca escolhe o tenant.
- Dinheiro em centavos inteiros. Horários de funcionamento em hora local, interpretados no fuso IANA do restaurante. Instantes de auditoria em UTC.
- Nenhum valor padrão para as regras de reserva (RF-RES-006).
- Nada de requisito marcado PROPOSTO no PRD é ativado.
- Testes positivos e negativos de permissão e isolamento para cada endpoint novo, como no E1.

## O que fica para o builder

- Nomes de tabelas, apps Django (um app `restaurant_config` ou um app por área), formato exato das APIs e da comparação de versões.
- Biblioteca ou tabela para os feriados nacionais (por exemplo, o pacote `holidays`), incluindo feriados móveis como Carnaval e Corpus Christi. Se forem tratados como feriado ou como ponto facultativo, a decisão fica registrada.
- Fuso padrão de `provision_tenant` e migração dos restaurantes existentes.
- Suporte ou recusa de período que atravessa a meia-noite, com a decisão registrada.
- Ordem de implementação entre as áreas e divisão em tarefas.

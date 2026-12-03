# Design: fundação, identidade e isolamento por restaurante

## Intenção

Preparar a primeira base implementável da Secretaria Web e concluir os épicos E0 e E1 do PRD v1.4. O objetivo é permitir que usuários autenticados operem dentro do restaurante correto, com autorização no servidor e sem acesso cruzado entre restaurantes. Essa base antecede conversas, reservas, IA e WhatsApp.

## Usuários e sucesso

O primeiro público são administradores, gerentes e atendentes dos restaurantes. O trabalho será bem-sucedido quando a aplicação puder ser executada e evoluída em ambientes separados, e quando os fluxos de identidade, permissões, sessão única e contexto do tenant tiverem contratos claros e verificações automatizadas positivas e negativas.

## Escopo

- E0: estrutura do repositório, convenções, configuração local, migrações reproduzíveis, pipeline de integração contínua, gestão de configuração por ambiente, logs estruturados e documentação de execução/backup.
- Decisão arquitetural documentada (ADR) para a stack e para o modelo de isolamento.
- E1: entidades de restaurante (tenant), usuário, perfil/permissão e sessão; autenticação por e-mail e senha; encerramento e revogação de sessão; recuperação de senha; contexto de tenant derivado da identidade autenticada; auditoria de ações sensíveis.
- Aplicar autorização no backend e garantir que consultas e operações de entidades pertencentes a restaurantes exijam escopo de tenant.
- Criar uma interface mínima de acesso e administração de funcionários necessária para demonstrar os fluxos E1; sem construir o painel operacional completo.

## Fora do escopo

- Cadastro público/autônomo e verificação de e-mail, provisionamento comercial e painel de superadministrador, tratados como épico posterior no PRD.
- WhatsApp, conversas, IA, reservas, cardápio, base de conhecimento e relatórios.
- MFA, suporte do superadministrador a dados operacionais e outras decisões marcadas como pendentes no PRD.
- Implantação em produção, escolha de provedor de nuvem, textos legais finais, política final de retenção, metas de SLO/RPO/RTO e credenciais de serviços externos.

## Abordagens consideradas

1. **E0 seguido de E1 (recomendada):** registrar a arquitetura e criar a base de execução antes de identidade e isolamento. Reduz retrabalho e trata o limite entre tenants antes de adicionar dados operacionais.
2. **Protótipo visual primeiro:** valida telas rapidamente, mas não resolve os riscos técnicos centrais nem entrega a fundação operacional prevista no PRD.

Foi escolhida a primeira abordagem por seguir a sequência E0/E1 do PRD v1.4 e porque não existe código de aplicação neste diretório.

## Decisões técnicas propostas para revisão

- Monólito modular, com módulos separados para identidade, tenants e auditoria.
- Frontend React + TypeScript; API Python + Django REST Framework; PostgreSQL; Redis e Celery quando tarefas assíncronas forem necessárias; Docker para desenvolvimento local.
- Banco e schema compartilhados, com `tenant_id` nas entidades do restaurante. O contexto autenticado será a fonte do tenant; o cliente não poderá escolher livremente um `tenant_id`.
- Autorização explícita no servidor. PostgreSQL Row-Level Security será avaliado como defesa adicional no ADR, considerando compatibilidade com conexões e tarefas assíncronas.
- Credenciais e segredos ficam fora do repositório; logs omitem senhas, tokens e dados pessoais desnecessários.
- A recomendação de stack vem do §9.1 do PRD, mas continua sendo uma proposta de engenharia até esta revisão.

## Fluxos incluídos

1. Um operador provisiona tenants e a primeira conta administrativa por procedimento interno de desenvolvimento, sem tela pública de cadastro.
2. Usuário entra com e-mail e senha e recebe uma sessão; um novo login invalida a sessão anterior do mesmo funcionário.
3. Usuário autenticado só consulta e altera recursos do tenant associado à sua identidade.
4. Administrador do restaurante pode administrar usuários do próprio tenant segundo a matriz de permissões; gerente e atendente recebem apenas capacidades aprovadas para seus perfis.
5. Usuário encerra sessão ou inicia recuperação de senha por fluxo seguro de e-mail, com adaptador/configuração de desenvolvimento e sem depender de credencial real no repositório.
6. Ações sensíveis de identidade e administração geram eventos de auditoria sem registrar segredos.

## Restrições e pontos pendentes

- Preservar a regra aprovada de uma sessão ativa por funcionário (RF-AUTH-007 / DP-024).
- A matriz de permissões do §7 é inicial; lacunas marcadas como pendentes não devem virar permissões novas por suposição.
- A validade/expiração de sessões, limites de tentativas, MFA administrativo e processo de recuperação não estão totalmente especificados. A engenharia pode propor parâmetros técnicos seguros no plano; qualquer mudança de produto volta para aprovação.
- E-mail será único globalmente para cada conta; a primeira entrada de funcionário será liberada por convite com link de uso único para definir senha. Essas decisões foram aceitas como parte da proposta de design.
- O workspace contém apenas `PRD_Secretaria_Web_v1_4_MVP.md` e não está em um checkout Git. A criação de branch/worktree não é possível no estado atual.

## O que fica para o plano de implementação

Detalhar a estrutura de diretórios, modelos e migrações, endpoints e telas mínimas, estratégia de sessão e recuperação, matriz de autorização executável, pipeline e configuração local, auditoria e critérios de aceite para isolamento. O plano deve manter as decisões pendentes do PRD como bloqueios dos módulos que dependem delas.

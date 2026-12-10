# Secretária Web

Secretária virtual para restaurantes, no WhatsApp. Ela responde dúvidas dos clientes usando só as informações aprovadas pelo restaurante, recebe pedidos de reserva respeitando a capacidade e as regras de cada casa e chama um funcionário quando é preciso decidir algo.

É um SaaS multi-tenant: cada restaurante tem o próprio número de WhatsApp, a própria equipe e os próprios dados, isolados dos outros restaurantes.

> **Status:** em desenvolvimento, na fase de MVP para um piloto controlado. O requisito completo está em [`PRD_Secretaria_Web_v1_4_MVP.md`](PRD_Secretaria_Web_v1_4_MVP.md).

## O que já funciona

| Etapa | Conteúdo |
|---|---|
| E0/E1 | Base do projeto, restaurantes (tenants), login, convites, perfis (administrador, gerente e atendente), sessão única e auditoria |
| E2 | Configuração do restaurante com rascunho e publicação: horários, feriados, regras de reserva, cardápio e base de conhecimento |
| E3 | Integração com o WhatsApp Cloud API (Meta): conexão, webhook assinado e mensagem de boas-vindas |
| E4 | Painel de conversas: assumir, responder, transferir e concluir atendimentos |
| E5 | Respostas automáticas com IA (Claude), transcrição de áudio (Whisper) e passagem para um atendente |
| E6, parte 1 | Reservas no painel: capacidade por turno, reservas pendentes, aprovação e cancelamento |

## Tecnologias

- **Backend:** Python 3.11+, Django 5, Django REST Framework, Celery
- **Frontend:** React 19, TypeScript, Vite
- **Infraestrutura:** PostgreSQL 17, Redis 7, Docker Compose
- **IA:** API da Anthropic (Claude) e faster-whisper para transcrever áudios

## Como rodar localmente

Pré-requisito: [Docker Desktop](https://www.docker.com/products/docker-desktop/) com Docker Compose v2.

1. Clone o repositório:

   ```bash
   git clone https://github.com/RobertoTavaresFilho/secretaria-web.git
   cd secretaria-web
   ```

2. Crie o arquivo `.env` a partir do exemplo e troque `SECRET_KEY` e `DB_PASSWORD` por valores seus:

   ```bash
   cp .env.example .env
   ```

3. Suba a aplicação:

   ```bash
   docker compose up --build
   ```

4. Acesse:
   - Painel: http://localhost:5173
   - API: http://localhost:8000/api/health/

5. Crie um restaurante e o primeiro administrador (não existe cadastro público):

   ```bash
   docker compose exec backend python manage.py provision_tenant --name "Meu Restaurante" --slug meu-restaurante --admin-email dono@exemplo.com
   ```

   O link para definir a senha aparece no terminal.

Em desenvolvimento, o WhatsApp e a IA rodam **simulados** e não precisam de credenciais reais. Para usar o Claude de verdade, defina `ANTHROPIC_API_KEY` e `ASSISTANT_FAKE=false` no `.env`.

## Testes

```bash
# Backend
cd backend
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .

# Frontend
cd frontend
npm ci
npm test
npm run build
```

Com a aplicação no ar, `bash scripts/e2e-walkthrough.sh` percorre todos os fluxos de ponta a ponta. O CI do GitHub Actions roda as duas suítes a cada pull request.

## Estrutura

```
backend/            API Django
  apps/
    tenants/        restaurantes e isolamento entre eles
    identity/       login, convites, perfis e sessões
    configuration/  horários, regras, cardápio e base de conhecimento
    whatsapp/       conexão e webhook da Meta
    assistant/      respostas automáticas e transcrição
    reservations/   reservas
    audit/          trilha de auditoria
frontend/           painel React
docs/               arquitetura, operação e planos de cada etapa
scripts/            roteiro de teste ponta a ponta
```

## Documentação

- [Desenvolvimento local](docs/operations/local-development.md): guia completo, variáveis de ambiente e detalhes da API
- [Backup do banco](docs/operations/database-backup.md)
- [ADR 0001: stack e isolamento entre restaurantes](docs/architecture/adr-0001-stack-and-tenant-isolation.md)
- [PRD v1.4](PRD_Secretaria_Web_v1_4_MVP.md)

## Segurança

Nunca versione o `.env`, tokens, senhas ou chaves de API. O `.gitignore` já exclui o `.env`. Se encontrar uma vulnerabilidade, avise o mantenedor em particular em vez de abrir uma issue pública.

# Desenvolvimento local

## Pré-requisitos

- Docker Desktop com Docker Compose v2.
- Node.js 22 ou superior para executar o frontend fora do Docker.
- Python 3.11 ou superior para executar o backend fora do Docker.

## Subir a aplicação

1. Copie `.env.example` para `.env` e substitua `SECRET_KEY` e `DB_PASSWORD` por valores locais.
2. Na raiz do repositório, execute `docker compose up --build`.
3. Acesse o frontend em `http://localhost:5173` e a API em `http://localhost:8000/api/health/`.
4. Para encerrar, use `docker compose down`. Os dados do PostgreSQL e Redis permanecem nos volumes locais.

O Compose aguarda o healthcheck do PostgreSQL e do Redis antes de iniciar o backend. O backend aplica migrações no início. O Vite encaminha `/api` para o serviço Django. O Compose usa um banco persistente; os testes unitários usam SQLite em memória quando `DB_HOST` não está definido.

## Criar um restaurante e o primeiro administrador

Não há cadastro público. Use o comando interno:

```powershell
docker compose exec backend python manage.py provision_tenant --name "Meu Restaurante" --slug meu-restaurante --admin-email dono@exemplo.com
```

O administrador é criado sem senha utilizável e recebe por e-mail um link para definir a senha (`/redefinir-senha/confirmar/...`). Em desenvolvimento, o e-mail é impresso no terminal do comando. Os convites enviados pela aplicação aparecem em `docker compose logs backend`. Os links usam `FRONTEND_URL` (padrão `http://localhost:5173`).

## Roteiro ponta a ponta

Com a stack no ar, `bash scripts/e2e-walkthrough.sh` percorre pelo proxy do Vite:

- provisionamento de dois restaurantes;
- primeiro acesso dos administradores;
- convite e aceite de um gerente, com recusa da reutilização do token;
- sessão única entre dois dispositivos, logout e erro genérico de login;
- isolamento entre restaurantes (404 ao ler, alterar ou encerrar sessões de funcionário de outro restaurante, e `tenant_id` ignorado);
- eventos de auditoria, sem senha registrada;
- configuração operacional (E2): regras de reserva (publicação recusada com campos faltando e aceita depois), horários com dois períodos retornados como `HH:MM`, cardápio com item com preço e item sem preço, gerente lendo o cardápio publicado e recebendo 403 ao criar rascunho, restaurante Beta com `published: null` e `reservations_enabled: true` apenas no Alfa.

Verificado em 05/12/2026: 0 falhas (E0/E1 e E2). Requer bash (Git Bash no Windows) e `curl`.

## Testes do backend contra o PostgreSQL do Compose

Com os serviços `db` e `redis` no ar, rode a suíte em um container descartável da imagem do backend (verificado em 05/12/2026: suíte completa passando, incluindo o teste concorrente de publicação, inclusive em banco PostgreSQL novo):

```powershell
docker compose run --rm --no-deps -v "${PWD}/backend:/src" -w /src -e DJANGO_SETTINGS_MODULE=config.settings.test backend sh -c "pip install -q '.[dev]' && python -m pytest -q -p no:cacheprovider"
```

O Django cria e remove o banco `test_<DB_NAME>` automaticamente.

## Verificação rápida da stack

```powershell
curl http://localhost:8000/api/health/      # API direta
curl http://localhost:5173/api/health/      # API via proxy do Vite
```

O proxy do Vite preserva o cabeçalho `Host` do navegador (`changeOrigin: false`) para que `ALLOWED_HOSTS` e a verificação de origem do CSRF do Django enxerguem `localhost:5173`.

## Executar verificações sem Docker

Backend:

```powershell
cd backend
python -m pip install -e ".[dev]"
python manage.py check
python -m pytest -q
ruff check .
```

Frontend:

```powershell
cd frontend
npm ci
npm test
npm run build
```

Para usar PostgreSQL local fora do Compose, configure `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` e `DB_PORT`. `config.settings.production` valida segredos e ativa cookies seguros; use esse módulo apenas atrás de HTTPS e depois de configurar o proxy confiável.

## Configuração por ambiente

- `config.settings.development`: padrão do `manage.py`, destinado somente ao desenvolvimento.
- `config.settings.test`: testes rápidos em SQLite; muda para PostgreSQL quando `DB_HOST` estiver configurado.
- `config.settings.production`: padrão de `wsgi.py` e `asgi.py`. Falha ao iniciar se:
  - `SECRET_KEY` ou `DB_PASSWORD` estiver ausente, ou `DEBUG=true`;
  - `ALLOWED_HOSTS` (lista separada por vírgulas) estiver vazia;
  - `FRONTEND_URL` não for uma URL `https` pública (localhost é recusado). A origem dela vira `CSRF_TRUSTED_ORIGINS`;
  - `REDIS_URL` estiver ausente. Os contadores de limite de tentativas ficam no Redis, compartilhados entre processos.
- `NUM_PROXIES`: número de proxies reversos confiáveis à frente da aplicação. O padrão é `0`: `X-Forwarded-For` é ignorado, e um cliente não consegue trocar de identidade para escapar dos limites. Com valor maior que zero, a produção também confia em `X-Forwarded-Proto` (`SECURE_PROXY_SSL_HEADER`).
- Limites de tentativas: login 10/minuto por endereço (`LOGIN_RATE`) e 20/hora por conta (`LOGIN_ACCOUNT_RATE`); redefinição de senha, aceite e criação de convite também têm limite. Respostas acima do limite retornam HTTP 429.
- Política de senha: mínimo de 12 caracteres e pelo menos 6 caracteres diferentes. Senhas comuns, só numéricas ou parecidas com o e-mail são recusadas. Vale para o aceite de convite e para a redefinição de senha.
- SMTP: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` e `DEFAULT_FROM_EMAIL`.

Nunca versione `.env`, tokens, senhas ou chaves reais. Logs são JSON e o filtro remove valores associados a password, token, secret key, cookie, authorization e bearer token.

## Configuração operacional (E2): rascunho e publicação

Cada restaurante configura quatro áreas versionadas, todas sob `/api/config/`: `hours` (horários e exceções), `reservation-rules` (cinco valores inteiros), `menu` (cardápio manual) e `knowledge` (base de conhecimento). O perfil do restaurante fica em `/api/restaurant/` (administrador e gerente leem, só o administrador altera; o atendente recebe 403) e o checklist de primeiros passos em `/api/config/status/`.

Fluxo de uma área, igual para as quatro:

1. `POST /api/config/<área>/draft/` cria o rascunho (201; 200 se já existir). Há um rascunho por área e restaurante.
2. `PUT /api/config/<área>/draft/` grava o conteúdo inteiro da área. A resposta traz `content`, `changes` (diferença para o publicado) e `warnings`.
3. `POST /api/config/<área>/publish/` valida e publica. Campos obrigatórios faltando ou publicar sem alterações retornam 400 com `errors`.
4. `DELETE /api/config/<área>/draft/` descarta o rascunho. `GET /api/config/<área>/versions/` lista o histórico.

`GET /api/config/<área>/` devolve o conteúdo publicado (`published: null` se nunca publicado), a versão e `has_draft`. Administrador e gerente leem; só o administrador cria, edita, publica ou descarta (o gerente recebe 403). Os itens do cardápio ganham chave estável no servidor; leia-as de `GET /api/config/menu/`. Horários usam `HH:MM`. As reservas só ficam habilitadas (`reservations_enabled`) quando há horários e regras publicados.

### Fuso horário e feriados

- `provision_tenant` aceita `--timezone` (nome IANA, padrão `America/Sao_Paulo`), por exemplo `--timezone America/Manaus`.
- Os feriados nacionais vêm do pacote Python `holidays`, sem feriados estaduais ou municipais, e são expostos em `GET /api/config/hours/holidays/?year=AAAA` como `[{date, name, kind}]`. `kind` é `feriado` (categoria padrão do pacote) ou `ponto facultativo` (só Carnaval, Quarta-feira de Cinzas e Corpus Christi). Sem `year`, vale o ano local do restaurante. Um feriado não altera os horários sozinho; uma exceção cadastrada para a data prevalece.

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

## Testes do backend contra o PostgreSQL do Compose

Com os serviços `db` e `redis` no ar, rode a suíte em um container descartável da imagem do backend (verificado em 02/12/2026: 57 testes passando):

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
- `config.settings.production`: falha se `SECRET_KEY` ou `DB_PASSWORD` estiver ausente ou se `DEBUG=true`.

Nunca versione `.env`, tokens, senhas ou chaves reais. Logs são JSON e o filtro remove valores associados a password, token, secret key, cookie, authorization e bearer token.

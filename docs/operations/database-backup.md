# Backup e restauração do PostgreSQL

O volume local do Compose serve para desenvolvimento e não é um backup. Antes de qualquer restauração, confirme o ambiente e o destino para não sobrescrever dados de outro ambiente. Guarde cópias fora do host da aplicação e limite o acesso ao arquivo: ele contém dados pessoais e hashes de senha.

Os comandos abaixo funcionam no PowerShell 5.1, no PowerShell 7 e no bash. O arquivo é gerado **dentro** do container e copiado com `docker compose cp`. Não redirecione a saída binária do `pg_dump` com `>` no Windows PowerShell 5.1, porque ele reescreve a saída como texto e corrompe o dump.

Verificado em 02/12/2026 com PostgreSQL 17. Contagens de restaurantes, usuários, eventos de auditoria e migrations idênticas entre a origem e a cópia restaurada.

## Criar backup

Com `docker compose up -d db` e o `.env` configurado:

```powershell
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/backup.dump'
docker compose cp db:/tmp/backup.dump .\secretaria-backup.dump
docker compose exec -T db rm /tmp/backup.dump
```

O formato customizado (`-Fc`) inclui estrutura e dados e pode ser inspecionado com `pg_restore --list`.

## Testar a restauração em banco descartável

```powershell
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" secretaria_restore_check'
docker compose cp .\secretaria-backup.dump db:/tmp/restore.dump
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d secretaria_restore_check --no-owner --no-privileges /tmp/restore.dump'
```

Confira as contagens na origem e na cópia:

```powershell
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d secretaria_restore_check -Atc "select count(*) from tenants_restaurant; select count(*) from identity_user; select count(*) from audit_auditevent; select count(*) from django_migrations;"'
```

Repita a consulta com `-d "$POSTGRES_DB"` e compare. Registre a data, o arquivo, o resultado e a última migration aplicada. Depois descarte o banco temporário:

```powershell
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" secretaria_restore_check; rm /tmp/restore.dump'
```

## Restauração operacional

Use um banco de destino explicitamente aprovado e uma janela de manutenção. Pare o backend antes de restaurar, para não gravar dados durante o processo. A política de retenção e descarte de dados pessoais continua pendente no PRD (DP-015); estes comandos não definem prazos de retenção.

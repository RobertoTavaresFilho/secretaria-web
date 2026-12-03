# Backup e restauração do PostgreSQL

O volume local do Compose serve para desenvolvimento e não é um backup. Antes de qualquer operação de restauração, confirme o ambiente e o destino para não sobrescrever dados de outro ambiente. Guarde cópias fora do host da aplicação e limite o acesso ao arquivo de backup.

## Criar backup local

Com `docker compose up -d db` e o `.env` configurado:

```powershell
docker compose exec -T db pg_dump -U secretaria -d secretaria -Fc > secretaria-$(Get-Date -Format yyyyMMdd-HHmmss).dump
```

Adapte o usuário e o banco se `DB_USER` ou `DB_NAME` diferirem dos valores de exemplo. O formato customizado inclui estrutura e dados e pode ser inspecionado com `pg_restore --list`.

## Restaurar em banco descartável

1. Crie um banco vazio descartável no PostgreSQL de desenvolvimento, por exemplo `secretaria_restore_check`.
2. Restaure sem remover objetos existentes:

```powershell
Get-Content -AsByteStream .\secretaria-backup.dump | docker compose exec -T db pg_restore -U secretaria -d secretaria_restore_check --no-owner --no-privileges
```

3. Confirme tabelas e registros esperados com `docker compose exec db psql -U secretaria -d secretaria_restore_check -c "\dt"` e consultas específicas do ambiente.
4. Registre a data, o arquivo, o resultado e a versão do schema. Descarte o banco temporário quando a verificação terminar.

Para uma restauração operacional, use um banco de destino explicitamente aprovado e uma janela de manutenção. A política de retenção e descarte de dados pessoais continua pendente no PRD (DP-015); estes comandos não definem prazos de retenção.

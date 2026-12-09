# infra/dev

Local development database: PostgreSQL 16 + pgvector (ADR 0003), run directly without Docker.

```bash
infra/dev/db.sh start     # creates infra/dev/data on first run, prints DATABASE_URL
export DATABASE_URL=$(infra/dev/db.sh url)
infra/dev/db.sh stop | status | reset
```

Requirements: PostgreSQL 16 server binaries and the `postgresql-16-pgvector` package
(`scripts/cloud-env-setup.sh` installs both). The server listens on 127.0.0.1:54329 with
trust authentication, so it is for local development only and never for production data.

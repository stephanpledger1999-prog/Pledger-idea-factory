# Development environment

## Inspection, 2026-12-09 (Claude Code cloud container, built-in project environment)

| Item | Found |
| --- | --- |
| OS | Ubuntu 24.04.5 LTS, x86_64, 4 CPUs, 15 GiB RAM, about 60 GB free disk |
| Python | 3.13.18 system; `uv` 0.11.32 available (can install the pinned 3.12) |
| Node.js | v22.23.5, npm 10.9.9, pnpm 10.28.0 |
| PostgreSQL | 16.15 server binaries present (`/usr/lib/postgresql/16/bin`); `pgvector` installed during inspection via `apt-get install postgresql-16-pgvector` |
| Redis | 7.0.15 (not needed by the design) |
| Docker | CLI present, daemon not running; the design does not depend on Docker for development |
| git / gh | git 2.43.0; gh 2.89.0, authenticated as `stephanpledger1999-prog` |
| Project files | `/mnt/project-files/` persistent shared folder |
| Stephan's devices | None connected to this project |

## Constraints found
1. **The container's disk is temporary.** Files outside `/mnt/project-files/` and anything not pushed to a repository can be lost. Code needs a GitHub repository (A-01).
2. **No persistent environment settings.** The project uses a built-in environment, so installed packages such as pgvector must be reinstalled each session unless a cloud environment with a setup script is created (A-02).
3. **API keys**: a model-provider key for development would be stored as an environment variable in that cloud environment, readable by commands in its sessions. It must be a development-only key with a provider-side spend limit.

## Planned local setup (M0)
A script in `infra/dev/` will: install or verify PostgreSQL 16 and pgvector, initialize a development cluster in a local data directory, create `idea_factory_dev` and `idea_factory_test` databases, install Python 3.12 with `uv`, and run migrations. Not yet written.

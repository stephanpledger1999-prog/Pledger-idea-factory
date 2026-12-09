#!/usr/bin/env bash
# Local development database: PostgreSQL 16 + pgvector, without Docker.
# Usage: infra/dev/db.sh start|stop|status|url|reset
# Data lives in infra/dev/data/ (git-ignored). Listens on 127.0.0.1 only.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${PGDATA_DIR:-$HERE/data}"
PORT="${PGPORT_DEV:-54329}"
DB="idea_factory_dev"
PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/16/bin 2>/dev/null || dirname "$(command -v pg_ctl)")}"

url() { echo "postgresql://factory@127.0.0.1:$PORT/$DB"; }

run() {  # run Postgres tools as a non-root user (initdb refuses root)
  if [ "$(id -u)" = 0 ]; then runuser -u postgres -- "$@"; else "$@"; fi
}

start() {
  "$PGBIN/postgres" --version | grep -q ' 16\.' || { echo "PostgreSQL 16 required at $PGBIN" >&2; exit 1; }
  if [ ! -f "$DATA/PG_VERSION" ]; then
    mkdir -p "$DATA"
    [ "$(id -u)" = 0 ] && chown postgres "$DATA"
    run "$PGBIN/initdb" -D "$DATA" -U factory --auth=trust -E UTF8 >/dev/null
  fi
  if ! run "$PGBIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1; then
    run "$PGBIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" -w \
      -o "-p $PORT -k /tmp -c listen_addresses=127.0.0.1" start >/dev/null
  fi
  run "$PGBIN/psql" -h 127.0.0.1 -p "$PORT" -U factory -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 \
    || run "$PGBIN/createdb" -h 127.0.0.1 -p "$PORT" -U factory "$DB"
  run "$PGBIN/psql" -h 127.0.0.1 -p "$PORT" -U factory -d "$DB" -qc \
    "CREATE EXTENSION IF NOT EXISTS vector" \
    || { echo "pgvector missing: install postgresql-16-pgvector" >&2; exit 1; }
  echo "Dev database running. DATABASE_URL=$(url)"
}

case "${1:-}" in
  start) start ;;
  stop) run "$PGBIN/pg_ctl" -D "$DATA" -m fast stop ;;
  status) run "$PGBIN/pg_ctl" -D "$DATA" status ;;
  url) url ;;
  reset) run "$PGBIN/pg_ctl" -D "$DATA" -m fast stop 2>/dev/null || true; rm -rf "$DATA"; start ;;
  *) echo "usage: $0 start|stop|status|url|reset" >&2; exit 2 ;;
esac

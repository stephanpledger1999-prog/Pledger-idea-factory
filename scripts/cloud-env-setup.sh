#!/usr/bin/env bash
# Setup script for the project's Claude Code cloud environment (authorization A-02).
# Installs only free, open-source tools. Safe to re-run.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
SUDO=""; [ "$(id -u)" = 0 ] || SUDO="sudo"
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq postgresql-16 postgresql-16-pgvector >/dev/null
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12
echo "Cloud environment ready: PostgreSQL 16 + pgvector, uv, Python 3.12"

# factory

Python 3.12 backend of the Idea Factory (ADR 0002). **Status: M0 tooling only.** The package
contains no factory functionality yet.

```bash
cd factory
uv sync                      # install pinned dev tools
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest -m "not integration"          # no database needed
DATABASE_URL=... uv run pytest              # full run; see infra/dev/README.md
```

Tests marked `live` call paid providers and are never run by default or in CI.

"""Creative pipeline settings (ADR 0032), per environment in the `setting` table.

- creative.engine: "v2" (study, knowledge, panel critique, purposeful art direction,
  observation-based image critique) or "v1" (ADR 0030, kept as the benchmark baseline
  and as a fallback a person can switch back to).
- creative.critic: which image-capable model looks at finished art: "codex_cli" (the
  model that draws it) or "claude_cli" (a separate reviewer; only after the vision check
  on that computer has passed).
- creative.critic_model: the Claude model name when the critic is Claude.
- creative.vision_check: the last vision check per backend ({backend: {ok, at, detail}}).
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.ops.environment import current_environment

ENGINE_KEY = "creative.engine"
CRITIC_KEY = "creative.critic"
CRITIC_MODEL_KEY = "creative.critic_model"
VISION_KEY = "creative.vision_check"
# ADR 0038: the rubric target after calibration against the person's own ratings
# ({"target": int, "at": iso, "pairs": n}); absent = the defaults per ambition.
RUBRIC_TARGET_KEY = "creative.rubric_target"
ENGINES = ("v1", "v2")
CLAUDE_CRITIC = "claude_cli"
CRITICS = ("codex_cli", CLAUDE_CRITIC)
DEFAULT_ENGINE = "v2"
DEFAULT_CRITIC = "codex_cli"


def _get(conn: psycopg.Connection, key: str, env: str | None = None) -> Any:
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s",
        (env or current_environment(), key),
    ).fetchone()
    return None if row is None else row[0]


def _put(conn: psycopg.Connection, key: str, value: Any, by: str, env: str | None = None) -> None:
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (env or current_environment(), key, Jsonb(value), by),
    )


def engine_version(conn: psycopg.Connection, env: str | None = None) -> str:
    v = _get(conn, ENGINE_KEY, env)
    return v if v in ENGINES else DEFAULT_ENGINE


def critic(conn: psycopg.Connection, env: str | None = None) -> tuple[str, str | None]:
    """(backend, model) of the art critic. Claude is used only while its vision check on
    this environment has passed; otherwise the critic is Codex."""
    want = _get(conn, CRITIC_KEY, env)
    model = _get(conn, CRITIC_MODEL_KEY, env)
    if want == "claude_cli" and vision_ok(conn, "claude_cli", env):
        return "claude_cli", model if isinstance(model, str) and model else None
    return DEFAULT_CRITIC, None


def vision_status(conn: psycopg.Connection, env: str | None = None) -> dict[str, Any]:
    v = _get(conn, VISION_KEY, env)
    return v if isinstance(v, dict) else {}


def vision_ok(conn: psycopg.Connection, backend: str, env: str | None = None) -> bool:
    return bool((vision_status(conn, env).get(backend) or {}).get("ok"))


def record_vision(
    conn: psycopg.Connection,
    backend: str,
    ok: bool,
    detail: str,
    at: str,
    by: str,
    env: str | None = None,
) -> None:
    status = vision_status(conn, env)
    status[backend] = {"ok": ok, "at": at, "detail": detail[:300]}
    _put(conn, VISION_KEY, status, by, env)


def set_engine(conn: psycopg.Connection, version: str, by: str, env: str | None = None) -> None:
    if version not in ENGINES:
        raise ValueError(f"engine is one of {ENGINES}")
    _put(conn, ENGINE_KEY, version, by, env)


def set_critic(
    conn: psycopg.Connection,
    backend: str,
    by: str,
    model: str | None = None,
    env: str | None = None,
) -> None:
    if backend not in CRITICS:
        raise ValueError(f"critic is one of {CRITICS}")
    if backend == CLAUDE_CRITIC and not vision_ok(conn, CLAUDE_CRITIC, env):
        raise ValueError(
            "Claude has not passed the vision check on this computer yet: run "
            "`vision-check --backend claude_cli` first"
        )
    _put(conn, CRITIC_KEY, backend, by, env)
    if model is not None:
        _put(conn, CRITIC_MODEL_KEY, model, by, env)


def rubric_target(conn: psycopg.Connection, env: str | None = None) -> int | None:
    v = _get(conn, RUBRIC_TARGET_KEY, env)
    t = v.get("target") if isinstance(v, dict) else None
    return t if isinstance(t, int) and 40 <= t <= 95 else None


def set_rubric_target(
    conn: psycopg.Connection, target: int, by: str, detail: dict[str, Any], env: str | None = None
) -> None:
    if not 40 <= target <= 95:
        raise ValueError("the rubric target is between 40 and 95")
    _put(conn, RUBRIC_TARGET_KEY, {"target": target, **detail}, by, env)

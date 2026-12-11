"""Sign-in for the command center: one passphrase per operator, kept on this computer.

Sign-in is off until an operator sets a passphrase in Settings. From then on every API
request needs a signed session cookie, and changes are recorded under the signed-in name
(the name a request sends must match it). Nothing leaves the computer: passphrases are
stored as scrypt hashes in the `setting` table and sessions are HMAC-signed cookies.

- A session lasts 30 days. Changing a passphrase, or "sign out everywhere", ends that
  operator's other sessions (each operator has a generation number baked into the cookie).
- Repeated wrong passphrases lock that operator's sign-in for a growing delay; the count
  is kept in the database, so restarting the app does not reset it.
- Remote access (any Host other than this computer's own names, such as the Tailscale
  name) is refused until sign-in is on; see `api/app.py`.
- Locked out? On this PC run `idea-factory signin-reset --operator NAME` (or `--all`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb

from idea_factory.api import models as m
from idea_factory.api.context import DEFAULT_OPERATORS, Ctx, database_url, open_ctx
from idea_factory.ops.environment import current_environment

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api/auth")

COOKIE = "factory_session"
PASSPHRASES_KEY = "app.passphrases"
SECRET_KEY = "app.session_secret"  # noqa: S105 - the setting row name, not a secret
OPERATORS_KEY = "app.operators"
SESSION_SECONDS = 30 * 24 * 3600
MIN_LENGTH = 10
OPEN_PATHS = frozenset({"/api/auth/status", "/api/auth/login", "/api/auth/logout"})
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_passphrase(passphrase: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(passphrase.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(digest)}"


def verify_passphrase(passphrase: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            passphrase.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


@dataclass(frozen=True)
class AuthConfig:
    """Who has a passphrase, their session generation, and the cookie signing secret."""

    passphrases: dict[str, dict[str, Any]] = field(default_factory=dict)
    secret: bytes = b""
    # Every stored entry, including removed passphrases that keep only their session
    # generation, so a re-created passphrase never revives an old cookie.
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The configured operators: a passphrase of someone no longer on the list opens nothing.
    operators: tuple[str, ...] = tuple(DEFAULT_OPERATORS)

    @property
    def enabled(self) -> bool:
        return bool(self.passphrases) and bool(self.secret)

    def token(self, operator: str, now: float | None = None) -> str:
        payload = json.dumps(
            {
                "op": operator,
                "exp": int((now or time.time()) + SESSION_SECONDS),
                "gen": int(self.passphrases[operator].get("gen", 0)),
            },
            separators=(",", ":"),
        ).encode()
        sig = hmac.new(self.secret, payload, hashlib.sha256).digest()
        return f"{_b64(payload)}.{_b64(sig)}"

    def operator(self, token: str | None, now: float | None = None) -> str | None:
        """The operator a valid, current session cookie belongs to, else None."""
        if not token or not self.secret or "." not in token:
            return None
        body, sig = token.split(".", 1)
        try:
            payload = _unb64(body)
            good = hmac.compare_digest(
                _unb64(sig), hmac.new(self.secret, payload, hashlib.sha256).digest()
            )
            data = json.loads(payload)
        except (ValueError, TypeError):
            return None
        if not good or not isinstance(data, dict):
            return None
        op = data.get("op")
        if not isinstance(op, str) or op not in self.operators:
            return None
        entry = self.passphrases.get(op)
        if entry is None or int(data.get("exp", 0)) < (now or time.time()):
            return None
        if int(data.get("gen", -1)) != int(entry.get("gen", 0)):
            return None
        return str(op)


def _parse(rows: list[tuple[str, Any]]) -> AuthConfig:
    values = dict(rows)
    raw = values.get(PASSPHRASES_KEY)
    entries = (
        {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
        if isinstance(raw, dict)
        else {}
    )
    passphrases = {k: v for k, v in entries.items() if v.get("hash")}
    secret = values.get(SECRET_KEY)
    ops = values.get(OPERATORS_KEY)
    operators = tuple(str(o) for o in ops) if isinstance(ops, list) else tuple(DEFAULT_OPERATORS)
    return AuthConfig(
        passphrases, _unb64(secret) if isinstance(secret, str) else b"", entries, operators
    )


def _lock(conn: psycopg.Connection) -> None:
    """Serialize changes to the passphrase map (held until the transaction ends)."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('factory.app.passphrases'))")


def _next_gen(cfg: AuthConfig, operator: str) -> int:
    """A generation never used before for this operator, so old cookies stay dead."""
    return int(cfg.entries.get(operator, {}).get("gen", -1)) + 1


_SETTINGS_SQL = "SELECT key, value FROM setting WHERE environment = %s AND key = ANY(%s)"


def read_config(conn: psycopg.Connection, env: str) -> AuthConfig:
    keys = [PASSPHRASES_KEY, SECRET_KEY, OPERATORS_KEY]
    rows = conn.execute(_SETTINGS_SQL, (env, keys)).fetchall()
    return _parse([(str(r[0]), r[1]) for r in rows])


class ConfigCache:
    """Sign-in settings for the request guard, re-read at most every few seconds."""

    def __init__(self, ttl: float = 3.0) -> None:
        self.ttl = ttl
        self._lock = threading.Lock()
        self._value: AuthConfig | None = None
        self._at = 0.0

    def get(self) -> AuthConfig:
        with self._lock:
            if self._value is not None and time.monotonic() - self._at < self.ttl:
                return self._value
        with psycopg.connect(database_url(), autocommit=True, connect_timeout=5) as conn:
            value = read_config(conn, current_environment())
        with self._lock:
            self._value, self._at = value, time.monotonic()
        return value

    def clear(self) -> None:
        with self._lock:
            self._value = None


CONFIG = ConfigCache()


class Throttle:
    """Lock an operator's sign-in for a growing delay after repeated wrong passphrases.

    Kept in the database (setting `app.signin_failures`), so restarting the app does not
    reset the count, and every app process sees the same lock. Names that are not
    configured operators share one counter, so guessing names cannot grow the record.
    """

    FREE_TRIES = 5
    KEY = "app.signin_failures"
    UNKNOWN = "*unknown*"

    def _conn(self) -> psycopg.Connection:
        return psycopg.connect(database_url(), autocommit=True, connect_timeout=5)

    def _name(self, operator: str, operators: tuple[str, ...] | None) -> str:
        return operator if operators is None or operator in operators else self.UNKNOWN

    def _read(self, conn: psycopg.Connection) -> dict[str, Any]:
        row = conn.execute(
            "SELECT value FROM setting WHERE environment = %s AND key = %s",
            (current_environment(), self.KEY),
        ).fetchone()
        return dict(row[0]) if row and isinstance(row[0], dict) else {}

    def _write(self, conn: psycopg.Connection, value: dict[str, Any]) -> None:
        conn.execute(
            """INSERT INTO setting (environment, key, value, updated_by)
               VALUES (%s, %s, %s, 'sign-in')
               ON CONFLICT (environment, key) DO UPDATE
               SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
            (current_environment(), self.KEY, Jsonb(value)),
        )

    def wait(self, operator: str, operators: tuple[str, ...] | None = None) -> int:
        with self._conn() as conn:
            entry = self._read(conn).get(self._name(operator, operators)) or {}
        return max(0, int(float(entry.get("until", 0)) - time.time() + 0.999))

    def failed(self, operator: str, operators: tuple[str, ...] | None = None) -> None:
        name = self._name(operator, operators)
        with self._conn() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('factory.signin_failures'))")
            value = self._read(conn)
            count = int((value.get(name) or {}).get("count", 0)) + 1
            delay = 0.0
            if count >= self.FREE_TRIES:
                delay = min(3600.0, 30.0 * 2 ** (count - self.FREE_TRIES))
            value[name] = {"count": count, "until": time.time() + delay, "last": time.time()}
            self._write(conn, value)

    def succeeded(self, operator: str) -> None:
        with self._conn() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('factory.signin_failures'))")
            value = self._read(conn)
            if value.pop(operator, None) is not None:
                self._write(conn, value)

    def reset(self) -> None:
        with self._conn() as conn:
            conn.execute(
                "DELETE FROM setting WHERE environment = %s AND key = %s",
                (current_environment(), self.KEY),
            )


THROTTLE = Throttle()


def _status(ctx: Ctx, cfg: AuthConfig, operator: str | None) -> m.AuthStatus:
    return m.AuthStatus(
        enabled=cfg.enabled,
        operator=operator,
        operators=ctx.operators(),
        with_passphrase=sorted(cfg.passphrases),
    )


def _secure(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _set_cookie(response: Response, request: Request, cfg: AuthConfig, operator: str) -> None:
    response.set_cookie(
        COOKIE,
        cfg.token(operator),
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        secure=_secure(request),
        path="/",
    )


def _save(ctx: Ctx, entries: dict[str, dict[str, Any]], actor: str) -> AuthConfig:
    ctx.conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (ctx.env, PASSPHRASES_KEY, Jsonb(entries), actor),
    )
    ctx.conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO NOTHING""",
        (ctx.env, SECRET_KEY, Jsonb(_b64(secrets.token_bytes(32))), actor),
    )
    CONFIG.clear()
    return read_config(ctx.conn, ctx.env)


def signed_in(request: Request) -> str | None:
    return getattr(request.state, "operator", None)


@router.get("/status")
def auth_status(request: Request, ctx: DB) -> m.AuthStatus:
    from idea_factory.api.app import _host_only, is_remote

    cfg = read_config(ctx.conn, ctx.env)
    out = _status(ctx, cfg, cfg.operator(request.cookies.get(COOKIE)))
    out.remote = is_remote(request, _host_only(request.headers.get("host", "")).lower())
    return out


@router.post("/login")
def login(body: m.LoginRequest, request: Request, response: Response, ctx: DB) -> m.AuthStatus:
    cfg = read_config(ctx.conn, ctx.env)
    name = body.operator.strip()
    wait = THROTTLE.wait(name, cfg.operators)
    if wait:
        raise HTTPException(429, f"too many wrong passphrases; try again in {wait} seconds")
    entry = cfg.passphrases.get(name) if name in cfg.operators else None
    if not cfg.enabled or entry is None or not verify_passphrase(body.passphrase, entry["hash"]):
        THROTTLE.failed(name, cfg.operators)
        raise HTTPException(401, "that name and passphrase don't match")
    THROTTLE.succeeded(name)
    _set_cookie(response, request, cfg, name)
    ctx.audit(name, "signin.login", name, {})
    return _status(ctx, cfg, name)


@router.post("/logout")
def logout(request: Request, response: Response, ctx: DB) -> m.AuthStatus:
    response.delete_cookie(COOKIE, path="/")
    return _status(ctx, read_config(ctx.conn, ctx.env), None)


@router.post("/passphrase")
def set_passphrase(
    body: m.PassphraseRequest, request: Request, response: Response, ctx: DB
) -> m.AuthStatus:
    """Set or change an operator's passphrase (and so turn sign-in on)."""
    actor = ctx.actor(body.actor)
    target = body.operator.strip()
    if target not in ctx.operators():
        raise HTTPException(403, f"{target or 'nobody'} is not a configured operator")
    if len(body.passphrase) < MIN_LENGTH:
        raise HTTPException(422, f"use at least {MIN_LENGTH} characters")
    _lock(ctx.conn)
    cfg = read_config(ctx.conn, ctx.env)
    current = cfg.passphrases.get(target)
    if not cfg.enabled and target != actor:
        raise HTTPException(403, "set your own passphrase first; that turns sign-in on")
    if current is not None:
        if target != actor:
            raise HTTPException(403, "only that person can change their passphrase")
        if not verify_passphrase(body.current or "", current["hash"]):
            raise HTTPException(403, "your current passphrase is not right")
    entries = dict(cfg.entries)
    entries[target] = {"hash": hash_passphrase(body.passphrase), "gen": _next_gen(cfg, target)}
    ctx.audit(actor, "signin.passphrase", target, {"changed": current is not None})
    cfg = _save(ctx, entries, actor)
    me = signed_in(request)
    if target == actor:
        # Their old sessions ended with the change; keep this browser signed in.
        _set_cookie(response, request, cfg, actor)
        me = actor
    return _status(ctx, cfg, me)


@router.post("/remove")
def remove_passphrase(
    body: m.RemovePassphraseRequest, request: Request, response: Response, ctx: DB
) -> m.AuthStatus:
    """Remove your own passphrase; with none left, sign-in turns off."""
    actor = ctx.actor(body.actor)
    _lock(ctx.conn)
    cfg = read_config(ctx.conn, ctx.env)
    current = cfg.passphrases.get(actor)
    if current is None:
        raise HTTPException(404, "you have no passphrase")
    if not verify_passphrase(body.current, current["hash"]):
        raise HTTPException(403, "your current passphrase is not right")
    entries = dict(cfg.entries)
    entries[actor] = {"gen": _next_gen(cfg, actor)}  # keep the generation, drop the hash
    still_on = any(v.get("hash") for v in entries.values())
    ctx.audit(actor, "signin.remove", actor, {"sign_in_still_on": still_on})
    cfg = _save(ctx, entries, actor)
    response.delete_cookie(COOKIE, path="/")
    return _status(ctx, cfg, None)


@router.post("/sign-out-everywhere")
def sign_out_everywhere(
    body: m.ActorOnly, request: Request, response: Response, ctx: DB
) -> m.AuthStatus:
    """End all of your sessions, on every device, including this one."""
    actor = ctx.actor(body.actor)
    _lock(ctx.conn)
    cfg = read_config(ctx.conn, ctx.env)
    current = cfg.passphrases.get(actor)
    if current is None:
        raise HTTPException(404, "you have no passphrase")
    entries = dict(cfg.entries)
    entries[actor] = {**current, "gen": _next_gen(cfg, actor)}
    ctx.audit(actor, "signin.sign_out_everywhere", actor, {})
    cfg = _save(ctx, entries, actor)
    response.delete_cookie(COOKIE, path="/")
    return _status(ctx, cfg, None)


def reset(conn: psycopg.Connection, env: str, operators: list[str] | None, by: str) -> list[str]:
    """Remove passphrases from the command line (lockout recovery). None = everyone."""
    with conn.transaction():
        _lock(conn)
        cfg = read_config(conn, env)
        names = set(cfg.passphrases) if operators is None else set(operators) & set(cfg.passphrases)
        removed = sorted(names)
        entries = dict(cfg.entries)
        for name in removed:
            entries[name] = {"gen": _next_gen(cfg, name)}
        conn.execute(
            """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
               ON CONFLICT (environment, key) DO UPDATE
               SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
            (env, PASSPHRASES_KEY, Jsonb(entries), by),
        )
        # A reset also lifts any sign-in lock (the wrong-passphrase count).
        conn.execute("DELETE FROM setting WHERE environment = %s AND key = %s", (env, Throttle.KEY))
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'signin.reset', %s, %s)""",
            (env, by, ",".join(removed) or "-", Jsonb({"removed": removed})),
        )
    return removed

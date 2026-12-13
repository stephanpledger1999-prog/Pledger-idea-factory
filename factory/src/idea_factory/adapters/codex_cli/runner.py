"""Headless OpenAI Codex CLI runner for image generation on a ChatGPT plan (ADR 0017).

Runs the official, unmodified `codex exec` with JSON events, sandboxed to a fresh
working folder, with an allowlisted environment that never contains an OpenAI API key
(a key would route image generation to paid API billing). Before each run it checks
`codex login status` reports a ChatGPT sign-in, and refuses otherwise.

The image itself is not reported in the event stream. Codex saves it under
`$CODEX_HOME/generated_images/<thread id>/`; the runner finds new image files there
(preferring the run's thread folder) and returns their paths.

Limits: Codex reports tokens per turn but no quota or rate-limit events. A run that fails
with limit-like wording (usage limit, rate limit, quota, credits, try again) closes the
usage gate with backoff; the queue then waits. Paid credits cannot be detected from the
event stream; see ADR 0017 for how that risk is handled.

This module never reads, stores or logs credentials (it never opens auth files).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from idea_factory.adapters.claude_cli.gate import Gate, UsageGate
from idea_factory.adapters.concurrency import CallLimit

FORBIDDEN_ENV = frozenset(
    {
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
        "AZURE_OPENAI_API_KEY",
    }
)

DEFAULT_ENV_ALLOWLIST = (
    "PATH",
    "HOME",
    "USER",
    "LANG",
    "LC_ALL",
    "TZ",
    "TMPDIR",
    "TEMP",
    "TMP",
    "SYSTEMROOT",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "COMSPEC",
    "PATHEXT",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
    "CODEX_HOME",
)

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})

_LIMIT_WORDS = re.compile(
    r"usage limit|rate limit|rate_limit|quota|too many requests|429|out of credits|"
    r"insufficient credits|purchase (more )?credits|try again (at|in|later)",
    re.IGNORECASE,
)
_AUTH_WORDS = re.compile(r"not logged in|login required|unauthori[sz]ed|401|sign in", re.I)


# asyncio's default 64 KiB line limit rejects a long final answer (one stream-json line).
STREAM_LIMIT = 16 * 1024 * 1024


MAX_AGENT_MESSAGE = 100_000


class CodexStatus(StrEnum):
    SUCCEEDED = "succeeded"
    NO_IMAGE = "no_image"
    USAGE_LIMITED = "usage_limited"
    GATE_CLOSED = "gate_closed"
    NOT_SUBSCRIPTION = "not_subscription"
    AUTH_FAILED = "auth_failed"
    TIMED_OUT = "timed_out"
    FAILED = "failed"


@dataclass(frozen=True)
class CodexConfig:
    binary: str = "codex"
    timeout_s: float = 600.0
    cancel_grace_s: float = 10.0
    max_concurrency: int = 1
    codex_home: Path | None = None  # default: $CODEX_HOME or ~/.codex
    log_dir: Path | None = None
    model: str | None = None
    env_allowlist: Sequence[str] = DEFAULT_ENV_ALLOWLIST
    # Skip the user's config.toml (MCP servers, extra skills): faster, lighter, predictable.
    ignore_user_config: bool = True


@dataclass(frozen=True)
class ImageRequest:
    prompt: str
    workflow: str = "visual_concept"
    input_images: Sequence[Path] = ()
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class ImageOutcome:
    request_id: str
    status: CodexStatus
    detail: str
    images: list[str] = field(default_factory=list)
    thread_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    agent_messages: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    exit_code: int | None = None
    duration_s: float = 0.0
    stderr_tail: str = ""


def codex_home(cfg: CodexConfig, env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    if cfg.codex_home is not None:
        return cfg.codex_home
    if source.get("CODEX_HOME"):
        return Path(source["CODEX_HOME"])
    return Path.home() / ".codex"


def build_env(cfg: CodexConfig, parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    env = {k: source[k] for k in cfg.env_allowlist if k in source and k not in FORBIDDEN_ENV}
    if cfg.codex_home is not None:
        env["CODEX_HOME"] = str(cfg.codex_home)
    return env


def build_command(cfg: CodexConfig, req: ImageRequest, workdir: str) -> list[str]:
    cmd = [
        cfg.binary,
        "exec",
        "--json",
        "--skip-git-repo-check",
        "-s",
        "workspace-write",
        "-C",
        workdir,
    ]
    if cfg.ignore_user_config:
        cmd.append("--ignore-user-config")
    if cfg.model:
        cmd += ["-m", cfg.model]
    for img in req.input_images:
        cmd += ["-i", str(img)]
    cmd.append("-")  # prompt from stdin
    return cmd


def image_prompt(instruction: str) -> str:
    """Wrap an instruction so Codex uses its built-in image tool and nothing else."""
    return (
        "$imagegen " + instruction.strip() + "\n\nUse the built-in image generation tool. "
        "Do not write code, do not call external APIs or scripts, and do not ask questions. "
        "Generating the image is enough; you do not need to copy or move the file."
    )


def _snapshot(root: Path) -> dict[str, float]:
    if not root.exists():
        return {}
    return {
        str(p): p.stat().st_mtime
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
    }


def find_new_images(root: Path, before: dict[str, float], thread_id: str | None) -> list[str]:
    after = _snapshot(root)
    new = [p for p, m in after.items() if p not in before or before[p] != m]
    if thread_id:
        mine = [p for p in new if thread_id in Path(p).parts or thread_id in Path(p).name]
        if mine:
            new = mine
    return sorted(new, key=lambda p: after[p])


class CodexRunner:
    def __init__(self, cfg: CodexConfig, gate: Gate | None = None) -> None:
        self.cfg = cfg
        self.gate: Gate = gate or UsageGate()
        self._sem = CallLimit(cfg.max_concurrency)

    async def login_mode(self) -> str:
        """`codex login status` text; checked before every run (cheap, local)."""
        proc = await asyncio.create_subprocess_exec(
            self.cfg.binary,
            "login",
            "status",
            env=build_env(self.cfg),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
        return out.decode(errors="replace").strip()

    async def run(self, req: ImageRequest) -> ImageOutcome:
        decision = self.gate.check()
        if not decision.allowed:
            return ImageOutcome(
                req.request_id, CodexStatus.GATE_CLOSED, f"gate {decision.state}: {decision.reason}"
            )
        status = await self.login_mode()
        if "chatgpt" not in status.lower():
            self.gate.suspend_manual(f"Codex is not signed in with ChatGPT: {status[:120]}")
            return ImageOutcome(
                req.request_id,
                CodexStatus.NOT_SUBSCRIPTION,
                f"refused: Codex login status is {status[:120]!r}",
            )
        async with self._sem.slot():
            return await self._run_process(req)

    async def _run_process(self, req: ImageRequest) -> ImageOutcome:
        started = time.monotonic()
        root = codex_home(self.cfg) / "generated_images"
        before = _snapshot(root)
        events: list[dict[str, Any]] = []
        timed_out = False
        with tempfile.TemporaryDirectory(
            prefix="factory-codex-", ignore_cleanup_errors=True
        ) as workdir:
            proc = await asyncio.create_subprocess_exec(
                *build_command(self.cfg, req, workdir),
                cwd=workdir,
                env=build_env(self.cfg),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=STREAM_LIMIT,  # one JSON event per line; a long answer is one line
                **_group_kwargs(),
            )
            if proc.stdin is None or proc.stdout is None or proc.stderr is None:
                raise RuntimeError("subprocess pipes were not created")
            stderr_task = asyncio.create_task(proc.stderr.read())
            proc.stdin.write(req.prompt.encode())
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                await proc.stdin.drain()
            proc.stdin.close()

            async def consume() -> None:
                assert proc.stdout  # noqa: S101
                async for raw in proc.stdout:
                    line = raw.decode(errors="replace").strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        obj = {"type": "unparsable", "text": line[:500]}
                    if isinstance(obj, dict):
                        events.append(obj)

            try:
                await asyncio.wait_for(consume(), timeout=self.cfg.timeout_s)
                await asyncio.wait_for(proc.wait(), timeout=self.cfg.cancel_grace_s)
            except TimeoutError:
                timed_out = True
                await self._stop(proc)
            stderr = (await stderr_task).decode(errors="replace")
        out = self._summarize(req, events, proc.returncode, stderr, timed_out, root, before)
        out.duration_s = time.monotonic() - started
        out.stderr_tail = stderr[-2000:]
        self._write_log(req, out, events)
        return out

    async def _stop(self, proc: asyncio.subprocess.Process) -> None:
        for step in range(3):
            if proc.returncode is not None:
                return
            with contextlib.suppress(ProcessLookupError, OSError):
                if sys.platform == "win32":
                    (proc.terminate if step < 2 else proc.kill)()
                else:
                    os.killpg(proc.pid, (2, 15, 9)[step])
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=self.cfg.cancel_grace_s)

    def _summarize(
        self,
        req: ImageRequest,
        events: list[dict[str, Any]],
        code: int | None,
        stderr: str,
        timed_out: bool,
        root: Path,
        before: dict[str, float],
    ) -> ImageOutcome:
        out = ImageOutcome(req.request_id, CodexStatus.FAILED, "", exit_code=code)
        for e in events:
            kind = e.get("type", "")
            if kind == "thread.started":
                out.thread_id = e.get("thread_id")
            elif kind == "turn.completed":
                out.usage = e.get("usage") or {}
            item = e.get("item") or {}
            if item.get("type") == "agent_message" and item.get("text"):
                # Long structured answers (an Artwork DNA analysis runs ~20,000 characters)
                # must arrive whole; cutting them makes the JSON unreadable.
                out.agent_messages.append(str(item["text"])[:MAX_AGENT_MESSAGE])
            if kind in ("error", "turn.failed") or item.get("type") == "error":
                msg = e.get("message") or item.get("message") or json.dumps(e)[:500]
                if isinstance(e.get("error"), dict):
                    msg = e["error"].get("message", msg)
                out.errors.append(str(msg)[:500])
        out.images = find_new_images(root, before, out.thread_id)
        failed_turn = any(e.get("type") in ("turn.failed", "error") for e in events)
        text = " ".join(out.errors) + " " + stderr[-4000:]
        if timed_out:
            out.status, out.detail = CodexStatus.TIMED_OUT, f"no result in {self.cfg.timeout_s}s"
        elif (failed_turn or code not in (0, None) or not out.images) and _LIMIT_WORDS.search(text):
            self.gate.observe_limit_error(None)
            out.status, out.detail = CodexStatus.USAGE_LIMITED, "ChatGPT plan limit reached"
        elif (failed_turn or code not in (0, None)) and _AUTH_WORDS.search(text):
            self.gate.suspend_manual("Codex sign-in problem")
            out.status, out.detail = CodexStatus.AUTH_FAILED, "Stephan must sign in to Codex again"
        elif out.images:
            out.status, out.detail = CodexStatus.SUCCEEDED, "ok"
        elif code == 0:
            out.status, out.detail = CodexStatus.NO_IMAGE, "run finished but produced no image"
        else:
            out.detail = f"codex exited with {code}: {(out.errors or [stderr[-300:]])[-1]}"
        return out

    def _write_log(
        self, req: ImageRequest, out: ImageOutcome, events: list[dict[str, Any]]
    ) -> None:
        if self.cfg.log_dir is None:
            return
        self.cfg.log_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "logged_at": datetime.now(tz=UTC).isoformat(),
            "backend": "codex_cli_chatgpt",
            "workflow": req.workflow,
            "prompt_sha256": hashlib.sha256(req.prompt.encode()).hexdigest(),
            "outcome": asdict(out),
            "events": events,
        }
        (self.cfg.log_dir / f"codex-{req.request_id}.json").write_text(
            json.dumps(record, default=str, indent=1), "utf-8"
        )


def _group_kwargs() -> dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}

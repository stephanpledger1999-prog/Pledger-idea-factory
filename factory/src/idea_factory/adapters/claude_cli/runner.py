"""Headless Claude Code CLI runner for the subscription backend (ADR 0016).

Runs the official, unmodified `claude` binary as a child process with no tools,
no settings, no file access and an allowlisted environment, and turns its
stream-json events into one ExecutionOutcome.

This module never reads, stores or logs Claude credentials.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import signal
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

from idea_factory.adapters.claude_cli.events import (
    ApiRetryEvent,
    Event,
    InitEvent,
    RateLimitEvent,
    ResultEvent,
    UnparsableLine,
    parse_line,
)
from idea_factory.adapters.claude_cli.gate import Gate, UsageGate
from idea_factory.adapters.concurrency import CallLimit

# Environment variables that would make the CLI bill an API account or route
# elsewhere instead of using the subscription. Never passed to the child.
FORBIDDEN_ENV = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_PROFILE",
        "ANTHROPIC_FEDERATION_RULE_ID",
        "ANTHROPIC_ORGANIZATION_ID",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    }
)

# Passed through from the parent environment when present.
DEFAULT_ENV_ALLOWLIST = (
    "PATH",
    "HOME",
    "USER",
    "LANG",
    "LC_ALL",
    "TZ",
    "TMPDIR",
    "SYSTEMROOT",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "NODE_EXTRA_CA_CERTS",
    "CLAUDE_CONFIG_DIR",
    # Set by Stephan himself after running the official `claude setup-token`.
    "CLAUDE_CODE_OAUTH_TOKEN",
)

ALLOWED_API_KEY_SOURCES = frozenset({"none"})


# asyncio's default 64 KiB line limit rejects a long final answer (one stream-json line).
STREAM_LIMIT = 16 * 1024 * 1024


class OutcomeStatus(StrEnum):
    SUCCEEDED = "succeeded"
    USAGE_LIMITED = "usage_limited"  # retry after the gate reopens
    GATE_CLOSED = "gate_closed"  # not dispatched
    OVERAGE_BLOCKED = "overage_blocked"  # stopped; possible paid usage (uncertain charge)
    PAID_CREDENTIAL_DETECTED = "paid_credential_detected"  # stopped; not subscription
    AUTH_FAILED = "auth_failed"  # Stephan must sign in again
    INVALID_OUTPUT = "invalid_output"  # finished without the required structured output
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    FAILED = "failed"


RETRYABLE = frozenset(
    {OutcomeStatus.USAGE_LIMITED, OutcomeStatus.GATE_CLOSED, OutcomeStatus.TIMED_OUT}
)


@dataclass(frozen=True)
class ClaudeCliConfig:
    binary: str = "claude"
    timeout_s: float = 300.0
    cancel_grace_s: float = 10.0
    max_concurrency: int = 2
    log_dir: Path | None = None
    env_allowlist: Sequence[str] = DEFAULT_ENV_ALLOWLIST


@dataclass(frozen=True)
class ExecutionRequest:
    prompt: str
    model: str
    effort: str | None = None  # low | medium | high | xhigh | max
    json_schema: Mapping[str, Any] | None = None
    system_prompt: str | None = None
    workflow: str = "unspecified"
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    # Image files the model should look at. They are sent as base64 image blocks of one
    # stream-json user message on stdin (no file access is given to the CLI).
    images: tuple[str, ...] = ()


@dataclass
class ExecutionOutcome:
    request_id: str
    status: OutcomeStatus
    detail: str
    text: str | None = None
    structured_output: Any = None
    session_id: str | None = None
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    estimated_api_equivalent_usd: float | None = None
    rate_limits: list[dict[str, Any]] = field(default_factory=list)
    window_utilization: dict[str, float] = field(default_factory=dict)  # latest per window
    retries: int = 0
    exit_code: int | None = None
    duration_s: float = 0.0
    unparsable_lines: int = 0
    stderr_tail: str = ""

    @property
    def retryable(self) -> bool:
        return self.status in RETRYABLE


def build_command(cfg: ClaudeCliConfig, req: ExecutionRequest) -> list[str]:
    cmd = [
        cfg.binary,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        req.model,
        "--tools",
        "",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
    ]
    if req.effort:
        cmd += ["--effort", req.effort]
    if req.json_schema is not None:
        cmd += ["--json-schema", json.dumps(req.json_schema, separators=(",", ":"))]
    if req.system_prompt:
        cmd += ["--system-prompt", req.system_prompt]
    if req.images:
        cmd += ["--input-format", "stream-json"]
    return cmd


# Images are scaled so the long edge is at most this many pixels (larger images are
# scaled down by the model anyway) and kept under the per-image size limit.
IMAGE_MAX_EDGE = 1568
IMAGE_MAX_BYTES = 3_500_000


def encode_image(path: str | Path) -> dict[str, Any]:
    """One base64 image content block for a user message."""
    import base64
    import io

    from PIL import Image

    with Image.open(path) as im:
        im.load()
        img = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
    if max(img.size) > IMAGE_MAX_EDGE:
        scale = IMAGE_MAX_EDGE / max(img.size)
        size = (max(1, round(img.size[0] * scale)), max(1, round(img.size[1] * scale)))
        img = img.resize(size, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    media = "image/png"
    if buf.tell() > IMAGE_MAX_BYTES:
        # Too large as PNG: JPEG on a mid-grey ground (transparency stays visible as grey).
        flat = Image.new("RGB", img.size, (128, 128, 128))
        flat.paste(img, mask=img.getchannel("A") if img.mode == "RGBA" else None)
        buf = io.BytesIO()
        flat.save(buf, format="JPEG", quality=88)
        media = "image/jpeg"
    data = base64.b64encode(buf.getvalue()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}


def build_stdin(req: ExecutionRequest) -> bytes:
    """The prompt as plain text, or with images one stream-json user message (images
    first, then the instruction)."""
    if not req.images:
        return req.prompt.encode()
    content = [encode_image(p) for p in req.images]
    content.append({"type": "text", "text": req.prompt})
    message = {
        "type": "user",
        "message": {"role": "user", "content": content},
        "parent_tool_use_id": None,
    }
    return (json.dumps(message, separators=(",", ":")) + "\n").encode()


def build_env(cfg: ClaudeCliConfig, parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    env = {k: source[k] for k in cfg.env_allowlist if k in source and k not in FORBIDDEN_ENV}
    # Each run uses a fresh temp directory; stop the CLI keeping per-directory memory for it.
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


def _process_group_kwargs() -> dict[str, Any]:
    """Start the CLI in its own process group so the whole tree can be stopped."""
    if sys.platform == "win32":  # Windows: not yet verified (known-limitations.md)
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _signal_group(proc: asyncio.subprocess.Process, step: int) -> None:
    if sys.platform == "win32":  # Windows: not yet verified (known-limitations.md)
        if step == 0:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        elif step == 1:
            proc.terminate()
        else:
            proc.kill()
        return
    sig = (signal.SIGINT, signal.SIGTERM, signal.SIGKILL)[step]
    os.killpg(proc.pid, sig)


class ClaudeCliRunner:
    def __init__(self, cfg: ClaudeCliConfig, gate: Gate | None = None) -> None:
        self.cfg = cfg
        self.gate: Gate = gate or UsageGate()
        self._sem = CallLimit(cfg.max_concurrency)

    async def run(self, req: ExecutionRequest) -> ExecutionOutcome:
        decision = self.gate.check()
        if not decision.allowed:
            return ExecutionOutcome(
                req.request_id,
                OutcomeStatus.GATE_CLOSED,
                f"gate {decision.state}: {decision.reason}",
            )
        async with self._sem.slot():
            decision = self.gate.check()  # may have closed while waiting
            if not decision.allowed:
                return ExecutionOutcome(
                    req.request_id,
                    OutcomeStatus.GATE_CLOSED,
                    f"gate {decision.state}: {decision.reason}",
                )
            return await self._run_process(req)

    async def _run_process(self, req: ExecutionRequest) -> ExecutionOutcome:
        started = time.monotonic()
        events: list[Event] = []
        outcome = ExecutionOutcome(req.request_id, OutcomeStatus.FAILED, "not started")
        abort: tuple[OutcomeStatus, str] | None = None
        # Attached images are encoded before the CLI starts, so an unreadable file fails
        # the call without leaving a process behind.
        try:
            stdin_bytes = build_stdin(req)
        except (OSError, ValueError) as e:
            outcome.detail = f"could not attach an image: {e}"[:300]
            return outcome

        with tempfile.TemporaryDirectory(
            prefix="factory-claude-", ignore_cleanup_errors=True
        ) as workdir:
            proc = await asyncio.create_subprocess_exec(
                *build_command(self.cfg, req),
                cwd=workdir,
                env=build_env(self.cfg),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=STREAM_LIMIT,  # one JSON event per line; a long answer is one line
                **_process_group_kwargs(),
            )
            if proc.stdin is None or proc.stdout is None or proc.stderr is None:
                raise RuntimeError("subprocess pipes were not created")
            stderr_task = asyncio.create_task(proc.stderr.read())
            proc.stdin.write(stdin_bytes)
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                await proc.stdin.drain()
            proc.stdin.close()

            async def consume() -> None:
                nonlocal abort
                if proc.stdout is None:
                    return
                async for raw in proc.stdout:
                    event = parse_line(raw.decode(errors="replace"))
                    if event is None:
                        continue
                    events.append(event)
                    abort = abort or self._inspect(event)
                    if abort:
                        await self._stop(proc)
                        return

            try:
                await asyncio.wait_for(consume(), timeout=self.cfg.timeout_s)
            except TimeoutError:
                abort = abort or (
                    OutcomeStatus.TIMED_OUT,
                    f"no result within {self.cfg.timeout_s}s",
                )
                await self._stop(proc)
            except asyncio.CancelledError:
                await self._stop(proc)
                stderr_task.cancel()
                outcome = self._summarize(req, events, (OutcomeStatus.CANCELLED, "cancelled"), proc)
                outcome.duration_s = time.monotonic() - started
                self._write_log(req, outcome, events)
                raise
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=self.cfg.cancel_grace_s)
            if proc.returncode is None:
                await self._stop(proc)
            stderr = await stderr_task

        outcome = self._summarize(req, events, abort, proc)
        outcome.stderr_tail = stderr.decode(errors="replace")[-2000:]
        outcome.duration_s = time.monotonic() - started
        self._write_log(req, outcome, events)
        return outcome

    def _inspect(self, event: Event) -> tuple[OutcomeStatus, str] | None:
        """Safety checks applied to each event as it arrives."""
        if isinstance(event, InitEvent) and event.api_key_source not in ALLOWED_API_KEY_SOURCES:
            self.gate.suspend_manual(f"CLI reported apiKeySource={event.api_key_source!r}")
            return (
                OutcomeStatus.PAID_CREDENTIAL_DETECTED,
                f"CLI is not using subscription sign-in (apiKeySource={event.api_key_source!r})",
            )
        if isinstance(event, RateLimitEvent):
            self.gate.observe(event)
            if event.is_using_overage:
                return (OutcomeStatus.OVERAGE_BLOCKED, "paid overage reported; run stopped")
        return None

    async def _stop(self, proc: asyncio.subprocess.Process) -> None:
        """Interrupt (ends the turn cleanly), then terminate, then kill the process group."""
        for step in range(3):
            if proc.returncode is not None:
                return
            with contextlib.suppress(ProcessLookupError, OSError):
                _signal_group(proc, step)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=self.cfg.cancel_grace_s)

    def _summarize(
        self,
        req: ExecutionRequest,
        events: list[Event],
        abort: tuple[OutcomeStatus, str] | None,
        proc: asyncio.subprocess.Process,
    ) -> ExecutionOutcome:
        out = ExecutionOutcome(req.request_id, OutcomeStatus.FAILED, "no result event")
        out.exit_code = proc.returncode
        out.unparsable_lines = sum(isinstance(e, UnparsableLine) for e in events)
        out.retries = sum(isinstance(e, ApiRetryEvent) for e in events)
        rate_limited_error = False
        for e in events:
            if isinstance(e, InitEvent):
                out.session_id, out.model = e.session_id, e.model
            elif isinstance(e, RateLimitEvent):
                out.rate_limits.append(e.raw.get("rate_limit_info", {}))
                for name, w in e.window_utilizations().items():
                    if w.utilization is not None:
                        out.window_utilization[name] = w.utilization
            elif isinstance(e, ApiRetryEvent) and e.error == "rate_limit":
                rate_limited_error = True
        result = next((e for e in reversed(events) if isinstance(e, ResultEvent)), None)
        if result:
            out.text = result.result_text
            out.structured_output = result.structured_output
            out.usage = result.usage
            out.estimated_api_equivalent_usd = result.estimated_cost_usd
            out.session_id = result.session_id or out.session_id

        if abort:
            out.status, out.detail = abort
            return out
        if result is None:
            out.detail = f"CLI exited with code {proc.returncode} and no result event"
            return out
        if result.is_error:
            err = (result.api_error or "").lower()
            if "credential" in err or "auth" in err or err == "oauth_org_not_allowed":
                out.status, out.detail = (
                    OutcomeStatus.AUTH_FAILED,
                    (f"sign-in problem ({result.api_error}); Stephan must sign in again"),
                )
            elif "rate_limit" in err or rate_limited_error or self._rejected(events):
                self.gate.observe_limit_error(self._latest_reset(events))
                out.status, out.detail = OutcomeStatus.USAGE_LIMITED, "subscription usage limit"
            else:
                out.status = OutcomeStatus.FAILED
                out.detail = f"CLI error: {result.api_error or result.terminal_reason or 'unknown'}"
            return out
        if req.json_schema is not None and result.structured_output is None:
            out.status, out.detail = OutcomeStatus.INVALID_OUTPUT, "no structured_output in result"
            return out
        out.status, out.detail = OutcomeStatus.SUCCEEDED, "ok"
        return out

    @staticmethod
    def _rejected(events: list[Event]) -> bool:
        return any(isinstance(e, RateLimitEvent) and e.status == "rejected" for e in events)

    @staticmethod
    def _latest_reset(events: list[Event]) -> datetime | None:
        resets = [e.resets_at for e in events if isinstance(e, RateLimitEvent) and e.resets_at]
        return max(resets) if resets else None

    def _write_log(
        self, req: ExecutionRequest, outcome: ExecutionOutcome, events: list[Event]
    ) -> None:
        if self.cfg.log_dir is None:
            return
        self.cfg.log_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "logged_at": datetime.now(tz=UTC).isoformat(),
            "backend": "claude_cli_subscription",
            "workflow": req.workflow,
            "model_requested": req.model,
            "effort": req.effort,
            "prompt_sha256": hashlib.sha256(req.prompt.encode()).hexdigest(),
            "outcome": {k: v for k, v in asdict(outcome).items() if k != "structured_output"},
            "events": [
                e.raw if hasattr(e, "raw") else {"unparsable": getattr(e, "text", "")}
                for e in events
            ],
        }
        path = self.cfg.log_dir / f"{req.request_id}.json"
        path.write_text(json.dumps(record, default=str, indent=1))

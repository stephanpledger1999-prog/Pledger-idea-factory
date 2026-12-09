"""Parsing of the Claude Code CLI `--output-format stream-json` event stream.

Only the fields the adapter relies on are interpreted; everything else is kept in
`raw` for the execution log. Field names were captured from Claude Code 2.1.340
(see tests/fixtures/claude_cli/) and are pinned by contract tests.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class InitEvent:
    session_id: str | None
    model: str | None
    api_key_source: str | None
    tools: tuple[str, ...]
    cli_version: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class UsageWindow:
    utilization: float | None  # 0.0 to 1.0
    resets_at: datetime | None


@dataclass(frozen=True)
class RateLimitEvent:
    status: str | None  # allowed | allowed_warning | rejected
    limit_type: str | None  # five_hour | seven_day | overage | ...
    utilization: float | None  # 0.0 to 1.0, for limit_type (often absent)
    resets_at: datetime | None
    is_using_overage: bool
    raw: dict[str, Any]
    # Per-window figures from rate_limit_info.unifiedWindows (observed with a real
    # Max subscription, CLI 2.1.280): {"five_hour": {...}, "seven_day": {...}}.
    windows: dict[str, UsageWindow] = field(default_factory=dict)

    def window_utilizations(self) -> dict[str, UsageWindow]:
        """All known windows, including the top-level one when it carries a figure."""
        merged = dict(self.windows)
        if self.limit_type and self.utilization is not None and self.limit_type not in merged:
            merged[self.limit_type] = UsageWindow(self.utilization, self.resets_at)
        return merged


@dataclass(frozen=True)
class ApiRetryEvent:
    attempt: int | None
    error: str | None
    error_status: int | None
    retry_delay_ms: int | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class ResultEvent:
    is_error: bool
    subtype: str | None
    result_text: str | None
    structured_output: Any
    api_error: str | None
    terminal_reason: str | None
    estimated_cost_usd: float | None  # API-equivalent estimate, never actual spend
    usage: dict[str, Any]
    session_id: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class OtherEvent:
    type: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class UnparsableLine:
    text: str
    error: str


Event = InitEvent | RateLimitEvent | ApiRetryEvent | ResultEvent | OtherEvent | UnparsableLine


@dataclass
class EventLog:
    events: list[Event] = field(default_factory=list)


def _ms_to_datetime(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    # resetsAt has been observed both in milliseconds and seconds; normalize.
    seconds = value / 1000 if value > 10**11 else value
    return datetime.fromtimestamp(seconds, tz=UTC)


def _opt_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _opt_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def parse_line(line: str) -> Event | None:
    """Parse one NDJSON line. Returns None for blank lines."""
    text = line.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return UnparsableLine(text=text[:2000], error=str(exc))
    if not isinstance(data, dict):
        return UnparsableLine(text=text[:2000], error="not a JSON object")

    kind = data.get("type")
    subtype = data.get("subtype")
    if kind == "system" and subtype == "init":
        tools = data.get("tools")
        return InitEvent(
            session_id=_opt_str(data.get("session_id")),
            model=_opt_str(data.get("model")),
            api_key_source=_opt_str(data.get("apiKeySource")),
            tools=tuple(t for t in tools if isinstance(t, str)) if isinstance(tools, list) else (),
            cli_version=_opt_str(data.get("claude_code_version")),
            raw=data,
        )
    if kind == "rate_limit_event":
        info = data.get("rate_limit_info")
        info = info if isinstance(info, dict) else {}
        util = info.get("utilization")
        windows: dict[str, UsageWindow] = {}
        unified = info.get("unifiedWindows")
        if isinstance(unified, dict):
            for name, w in unified.items():
                if isinstance(name, str) and isinstance(w, dict):
                    wu = w.get("utilization")
                    windows[name] = UsageWindow(
                        utilization=float(wu) if isinstance(wu, int | float) else None,
                        resets_at=_ms_to_datetime(w.get("resetsAt")),
                    )
        return RateLimitEvent(
            status=_opt_str(info.get("status")),
            limit_type=_opt_str(info.get("rateLimitType")),
            utilization=float(util) if isinstance(util, int | float) else None,
            resets_at=_ms_to_datetime(info.get("resetsAt")),
            is_using_overage=info.get("isUsingOverage") is True,
            raw=data,
            windows=windows,
        )
    if kind == "system" and subtype == "api_retry":
        return ApiRetryEvent(
            attempt=_opt_int(data.get("attempt")),
            error=_opt_str(data.get("error")),
            error_status=_opt_int(data.get("error_status")),
            retry_delay_ms=_opt_int(data.get("retry_delay_ms")),
            raw=data,
        )
    if kind == "result":
        cost = data.get("total_cost_usd")
        usage = data.get("usage")
        return ResultEvent(
            is_error=data.get("is_error") is True,
            subtype=_opt_str(subtype),
            result_text=_opt_str(data.get("result")),
            structured_output=data.get("structured_output"),
            api_error=_opt_str(data.get("api_error")),
            terminal_reason=_opt_str(data.get("terminal_reason")),
            estimated_cost_usd=float(cost) if isinstance(cost, int | float) else None,
            usage=usage if isinstance(usage, dict) else {},
            session_id=_opt_str(data.get("session_id")),
            raw=data,
        )
    return OtherEvent(type=_opt_str(kind), raw=data)

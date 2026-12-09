"""Simulated `claude` CLI for contract tests. Never contacts any service.

Usage: fake_claude.py <scenario> <record_path> [claude args...]
Writes the received argv, environment variable names and stdin to record_path.
"""

import json
import os
import signal
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
scenario, record_path, *argv = sys.argv[1:]
stdin = sys.stdin.read()
Path(record_path).write_text(
    json.dumps({"argv": argv, "env_keys": sorted(os.environ), "stdin": stdin, "cwd": os.getcwd()})
)


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def init(api_key_source: str = "none") -> None:
    emit(
        {
            "type": "system",
            "subtype": "init",
            "session_id": "sess-1",
            "model": "claude-sonnet-5-5",
            "apiKeySource": api_key_source,
            "tools": ["StructuredOutput"],
            "claude_code_version": "2.1.340",
        }
    )


def rate(status: str, kind: str, util: float, overage: bool = False, resets_ms: int | None = None):
    info = {"status": status, "rateLimitType": kind, "utilization": util, "isUsingOverage": overage}
    if resets_ms is not None:
        info["resetsAt"] = resets_ms
    emit({"type": "rate_limit_event", "rate_limit_info": info, "session_id": "sess-1"})


def result(structured=None, is_error=False, api_error=None, text="done") -> None:
    r = {
        "type": "result",
        "subtype": "success",
        "is_error": is_error,
        "result": text,
        "session_id": "sess-1",
        "total_cost_usd": 0.0123,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "api_error": api_error,
    }
    if structured is not None:
        r["structured_output"] = structured
    emit(r)


now_ms = int(time.time() * 1000)

if scenario.startswith("idea_batch:") and "artwork briefs" in stdin:
    fan = "Creative mode: fan_art" in stdin

    def brief(n: int) -> dict:
        b = {
            "title": f"Lantern Tide {n}",
            "description": "A lone lighthouse keeper releases paper lanterns over a black sea "
            "while the tide glows gold beneath them.",
            "style": ["gold-leaf ink painting", "cinematic matte painting"][n % 2],
            "subject": "lighthouse keeper and lanterns",
            "mood": "quiet wonder",
            "palette": ["black", "charcoal", "gold"],
            "composition": "low horizon, keeper small at left, lanterns rising in a spiral",
            "categories": ["maritime", "night scenes"],
            "techniques": ["ink wash"],
            "ip_basis": "original",
            "ip_references": [],
            "product_applications": ["poster", "canvas"],
            "aspect": "portrait",
            "render_prompt": "A lone lighthouse keeper on black rocks releasing glowing paper "
            "lanterns over a dark sea, gold reflections, ink wash texture, portrait.",
        }
        if fan:
            b["ip_basis"] = "fan_art"
            b["ip_references"] = [
                {"work": "Example Saga", "owner": "Example Studio", "elements": "hero"}
            ]
        return b

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"briefs": [brief(0), brief(1)]})
elif scenario.startswith("idea_batch:") and "Label the structure" in stdin:
    # Structure labelling call: every idea gets the same niche keepsake-set structure.
    import re

    refs = [int(r) for r in re.findall(r"^ref (\d+):", stdin, re.M)]
    labels = [
        {
            "ref": r,
            "archetype": "matched_set_or_bundle",
            "personalization": "name_or_text",
            "object_count": "three_plus",
            "audience_specificity": "niche",
            "value_driver": "sentimental",
            "novelty_axis": "new_audience",
        }
        for r in refs
    ]
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"labels": labels})
elif scenario.startswith("idea_batch:"):
    # Structured output read from a file named in the scenario (the CLI env is allowlisted).
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured=json.loads(Path(scenario.split(":", 1)[1]).read_text()))
elif scenario == "success_structured":
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"ok": True})
elif scenario == "real_not_logged_in":
    sys.stdout.write((HERE / "real_not_logged_in_2.1.340.ndjson").read_text())
    sys.exit(1)
elif scenario == "api_key_source":
    init("ANTHROPIC_API_KEY")
    time.sleep(30)
    result(structured={"ok": True})
elif scenario == "overage":
    init()
    rate("allowed", "overage", 0.0, overage=True)
    time.sleep(30)
    result(structured={"ok": True})
elif scenario == "rejected":
    init()
    rate("rejected", "five_hour", 1.0, resets_ms=now_ms + 3_600_000)
    result(is_error=True, api_error="rate_limit", text="usage limit reached")
    sys.exit(1)
elif scenario == "headroom":
    init()
    rate("allowed_warning", "five_hour", 0.7, resets_ms=now_ms + 1_800_000)
    result(structured={"ok": True})
elif scenario in ("unified_real_shape", "unified_weekly_high"):
    init()
    weekly = 0.19 if scenario == "unified_real_shape" else 0.55
    emit(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "rateLimitType": "five_hour",
                "isUsingOverage": False,
                "overageStatus": "rejected",
                "overageDisabledReason": "out_of_credits",
                "unifiedWindows": {
                    "five_hour": {"utilization": 0.14, "resetsAt": now_ms + 3_600_000},
                    "seven_day": {"utilization": weekly, "resetsAt": now_ms + 86_400_000},
                },
            },
            "session_id": "sess-1",
        }
    )
    result(structured={"ok": True})
elif scenario == "hang":
    init()
    time.sleep(60)
elif scenario == "stubborn":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    init()
    time.sleep(60)
elif scenario == "garbage":
    init()
    sys.stdout.write('{"type": "assistant", broken\n')
    result(structured={"ok": True})
elif scenario == "no_structured":
    init()
    result(text="I can't do that")
elif scenario == "crash":
    sys.stderr.write("boom\n")
    sys.exit(2)
else:
    sys.exit(f"unknown scenario {scenario}")

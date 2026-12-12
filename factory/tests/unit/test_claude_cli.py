"""Contract tests for the subscription backend (ADR 0016, acceptance E-01 to E-09).

All tests use a simulated CLI (tests/fixtures/claude_cli/fake_claude.py) or the
real CLI's recorded unauthenticated output. No test contacts any service.
"""

from __future__ import annotations

import asyncio
import json
import stat
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from idea_factory.adapters.claude_cli import (
    ClaudeCliConfig,
    ClaudeCliRunner,
    ExecutionRequest,
    GateState,
    OutcomeStatus,
    UsageGate,
)
from idea_factory.adapters.claude_cli.events import RateLimitEvent, parse_line
from idea_factory.adapters.claude_cli.runner import FORBIDDEN_ENV, build_command, build_env

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_cli"
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def make_cli(tmp_path: Path, scenario: str) -> tuple[str, Path]:
    record = tmp_path / f"{scenario}.record.json"
    script = tmp_path / f"claude-{scenario}"
    script.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{FIXTURES / "fake_claude.py"}" '
        f'{scenario} "{record}" "$@"\n'
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script), record


def runner_for(
    tmp_path: Path, scenario: str, gate: UsageGate | None = None, **cfg: float
) -> tuple[ClaudeCliRunner, Path]:
    binary, record = make_cli(tmp_path, scenario)
    config = ClaudeCliConfig(
        binary=binary,
        timeout_s=cfg.get("timeout_s", 20.0),
        cancel_grace_s=cfg.get("cancel_grace_s", 2.0),
        log_dir=tmp_path / "logs",
    )
    return ClaudeCliRunner(config, gate), record


def request(**kw: object) -> ExecutionRequest:
    args: dict[str, object] = {"prompt": "Generate one idea", "model": "sonnet", "effort": "low"}
    args["json_schema"] = SCHEMA
    args.update(kw)
    return ExecutionRequest(**args)  # type: ignore[arg-type]


def run(runner: ClaudeCliRunner, req: ExecutionRequest | None = None):  # type: ignore[no-untyped-def]
    return asyncio.run(runner.run(req or request()))


def test_long_single_line_answer_is_read(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "long_answer")
    outcome = run(runner)
    assert outcome.status == OutcomeStatus.SUCCEEDED, outcome.detail
    assert outcome.structured_output is not None
    assert len(outcome.structured_output["note"]) == 300_000


# E-01: locked-down command line, prompt via stdin, empty working directory
def test_command_disables_tools_settings_and_persistence(tmp_path: Path) -> None:
    runner, record = runner_for(tmp_path, "success_structured")
    outcome = run(runner, request(system_prompt="You are a designer"))
    assert outcome.status is OutcomeStatus.SUCCEEDED
    seen = json.loads(record.read_text())
    argv = seen["argv"]
    for flag, value in [
        ("--tools", ""),
        ("--setting-sources", ""),
        ("--permission-mode", "dontAsk"),
        ("--permission-prompts", "none"),
        ("--model", "sonnet"),
        ("--effort", "low"),
        ("--output-format", "stream-json"),
    ]:
        assert argv[argv.index(flag) + 1] == value
    for flag in (
        "-p",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
    ):
        assert flag in argv
    assert json.loads(argv[argv.index("--json-schema") + 1]) == SCHEMA
    assert "--bare" not in argv  # bare mode ignores subscription sign-in
    assert seen["stdin"] == "Generate one idea"
    assert "Generate one idea" not in argv  # prompt not visible in process list
    assert Path(seen["cwd"]).name.startswith("factory-claude-")


# E-02: paid-API credentials never reach the CLI
def test_forbidden_env_never_passed_even_if_allowlisted() -> None:
    parent = {k: "secret" for k in FORBIDDEN_ENV} | {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "t"}
    cfg = ClaudeCliConfig(env_allowlist=(*FORBIDDEN_ENV, "PATH", "CLAUDE_CODE_OAUTH_TOKEN"))
    env = build_env(cfg, parent)
    assert set(env) == {"PATH", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_DISABLE_AUTO_MEMORY"}


def test_child_process_does_not_receive_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    runner, record = runner_for(tmp_path, "success_structured")
    run(runner)
    env_keys = json.loads(record.read_text())["env_keys"]
    assert "ANTHROPIC_API_KEY" not in env_keys
    assert "ANTHROPIC_BASE_URL" not in env_keys


# E-03: a non-subscription credential stops the run and the backend
def test_api_key_source_stops_run_and_closes_gate(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "api_key_source")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.PAID_CREDENTIAL_DETECTED
    assert outcome.duration_s < 10  # killed, did not wait for the 30 s run
    assert runner.gate.check().state is GateState.SUSPENDED_MANUAL


# E-04: paid overage stops the run and requires a person to resume
def test_overage_stops_run_and_requires_manual_resume(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "overage")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.OVERAGE_BLOCKED
    assert outcome.duration_s < 10
    assert runner.gate.check().state is GateState.SUSPENDED_MANUAL
    later = run(runner)
    assert later.status is OutcomeStatus.GATE_CLOSED


# E-05: hard limit suspends the queue until reset; work is retryable
def test_rejected_limit_suspends_until_reset(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "rejected")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.USAGE_LIMITED
    assert outcome.retryable
    decision = runner.gate.check()
    assert decision.state is GateState.SUSPENDED_UNTIL
    assert decision.until is not None
    assert decision.until > datetime.now(tz=UTC) + timedelta(minutes=55)
    assert run(runner).status is OutcomeStatus.GATE_CLOSED


# E-06: headroom threshold suspends voluntarily after a successful run
def test_headroom_threshold_suspends_after_success(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "headroom")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert runner.gate.check().state is GateState.SUSPENDED_UNTIL


def test_gate_resumes_automatically_at_reset() -> None:
    now = [datetime(2026, 12, 9, 12, tzinfo=UTC)]
    gate = UsageGate(clock=lambda: now[0])
    reset = now[0] + timedelta(hours=1)
    gate.observe(RateLimitEvent("rejected", "five_hour", 1.0, reset, False, {}))
    assert not gate.check().allowed
    now[0] = reset
    assert gate.check().allowed


def test_gate_backs_off_when_reset_unknown_and_caps_backoff() -> None:
    now = [datetime(2026, 12, 9, 12, tzinfo=UTC)]
    gate = UsageGate(clock=lambda: now[0])
    untils = []
    for _ in range(8):
        gate.observe_limit_error(None)
        until = gate.check().until
        assert until is not None
        untils.append(until - now[0])
        now[0] = until
        assert gate.check().allowed
    assert untils[0] == timedelta(minutes=5)
    assert untils[1] == timedelta(minutes=10)
    assert max(untils) == timedelta(hours=1)


def test_manual_stop_is_not_downgraded_by_timed_suspension() -> None:
    gate = UsageGate()
    gate.suspend_manual("overage")
    gate.observe_limit_error(datetime.now(tz=UTC) + timedelta(minutes=1))
    assert gate.check().state is GateState.SUSPENDED_MANUAL


# E-07: timeout and cancellation stop the process tree
def test_timeout_interrupts_process(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "hang", timeout_s=1.0, cancel_grace_s=1.0)
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.TIMED_OUT
    assert outcome.retryable
    assert outcome.duration_s < 10


def test_timeout_escalates_when_sigint_is_ignored(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "stubborn", timeout_s=1.0, cancel_grace_s=1.0)
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.TIMED_OUT
    assert outcome.exit_code is not None  # process is gone
    assert outcome.duration_s < 10


def test_cancellation_stops_process(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "hang", cancel_grace_s=1.0)

    async def go() -> None:
        task = asyncio.create_task(runner.run(request()))
        await asyncio.sleep(1.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    logs = list((tmp_path / "logs").glob("*.json"))
    assert len(logs) == 1
    assert json.loads(logs[0].read_text())["outcome"]["status"] == "cancelled"


# E-08: concurrency limit
def test_concurrency_limit_is_respected(tmp_path: Path) -> None:
    binary, _ = make_cli(tmp_path, "hang")
    cfg = ClaudeCliConfig(binary=binary, timeout_s=1.5, cancel_grace_s=0.5, max_concurrency=2)
    runner = ClaudeCliRunner(cfg)

    async def go() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        await asyncio.gather(*(runner.run(request()) for _ in range(4)))
        return loop.time() - start

    elapsed = asyncio.run(go())
    assert elapsed >= 3.0  # two waves of 1.5 s, not one


# E-09: error classification and persistent logs
def test_real_unauthenticated_output_is_auth_failed(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "real_not_logged_in")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.AUTH_FAILED
    assert outcome.model == "claude-sonnet-5-5"
    assert runner.gate.check().allowed  # sign-in problems do not touch the usage gate


def test_garbage_line_is_tolerated_and_counted(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "garbage")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert outcome.unparsable_lines == 1


def test_missing_structured_output_is_invalid(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "no_structured")
    assert run(runner).status is OutcomeStatus.INVALID_OUTPUT


def test_crash_without_result_is_failed_with_stderr(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "crash")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.FAILED
    assert outcome.exit_code == 2
    assert "boom" in outcome.stderr_tail


def test_success_outcome_and_log(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "success_structured")
    req = request(workflow="discovery")
    outcome = run(runner, req)
    assert outcome.structured_output == {"ok": True}
    assert outcome.estimated_api_equivalent_usd == pytest.approx(0.0123)
    assert outcome.rate_limits[0]["rateLimitType"] == "five_hour"
    log = json.loads((tmp_path / "logs" / f"{req.request_id}.json").read_text())
    assert log["workflow"] == "discovery"
    assert log["outcome"]["status"] == "succeeded"
    assert "Generate one idea" not in json.dumps(log)  # prompt stored as a hash only


def test_parser_reads_recorded_real_fields() -> None:
    lines = (FIXTURES / "real_not_logged_in_2.1.340.ndjson").read_text().splitlines()
    init = parse_line(lines[0])
    assert init is not None
    assert getattr(init, "api_key_source", None) == "none"
    assert getattr(init, "tools", None) == ("StructuredOutput",)


def test_build_command_omits_optional_flags() -> None:
    cmd = build_command(ClaudeCliConfig(), ExecutionRequest(prompt="x", model="opus"))
    assert "--json-schema" not in cmd
    assert "--effort" not in cmd
    assert "--system-prompt" not in cmd


# Shape observed with a real Max subscription (CLI 2.1.280, 2026-12-09):
# utilization lives under rate_limit_info.unifiedWindows, not at the top level.
def test_unified_windows_are_read_and_below_headroom(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "unified_real_shape")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert outcome.window_utilization == {"five_hour": 0.14, "seven_day": 0.19}
    assert runner.gate.check().allowed


def test_weekly_window_over_headroom_suspends(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "unified_weekly_high")
    outcome = run(runner)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    decision = runner.gate.check()
    assert decision.state is GateState.SUSPENDED_UNTIL
    assert "seven_day" in decision.reason


# Regression (run 2691e2fd, 2026-12-10): the evaluator failed with "Semaphore ... is bound
# to a different event loop". DBOS runs each call in a worker thread with its own
# asyncio.run() loop; the runner's limit must hold across those threads and loops.
def test_concurrency_limit_holds_across_threads_and_event_loops(tmp_path: Path) -> None:
    import threading
    import time

    binary, _ = make_cli(tmp_path, "hang")
    cfg = ClaudeCliConfig(binary=binary, timeout_s=0.8, cancel_grace_s=0.3, max_concurrency=1)
    runner = ClaudeCliRunner(cfg)
    results: list[object] = []
    peak = 0

    def call() -> None:
        try:
            results.append(asyncio.run(runner.run(request())).status)
        except Exception as exc:  # noqa: BLE001 - the old asyncio.Semaphore raised here
            results.append(exc)

    def watch() -> None:
        nonlocal peak
        while any(t.is_alive() for t in threads):
            peak = max(peak, runner._sem.in_use)
            time.sleep(0.01)

    threads = [threading.Thread(target=call, daemon=True) for _ in range(3)]
    start = time.monotonic()
    for t in threads:
        t.start()
    watcher = threading.Thread(target=watch)
    watcher.start()
    for t in threads:
        t.join(30)
    watcher.join(5)
    assert not any(t.is_alive() for t in threads), "a call never finished"
    assert results == [OutcomeStatus.TIMED_OUT] * 3
    assert peak == 1
    assert time.monotonic() - start >= 2.4  # one at a time, not in parallel


def test_unreadable_image_fails_before_the_cli_starts(tmp_path: Path) -> None:
    # An attached file that cannot be read fails the call without starting a process
    # (nothing is left running).
    runner, record = runner_for(tmp_path, "success_structured")
    broken = tmp_path / "not-an-image.png"
    broken.write_text("plain text")
    for path in (tmp_path / "missing.png", broken):
        outcome = run(runner, request(images=(str(path),)))
        assert outcome.status == OutcomeStatus.FAILED
        assert outcome.detail.startswith("could not attach an image")
    assert not record.exists()

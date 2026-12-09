"""Contract tests for the Codex image backend (ADR 0017), against a simulated CLI.

No test contacts any service. tests/fixtures/codex_cli/fake_codex.py stands in for codex.
"""

from __future__ import annotations

import asyncio
import json
import stat
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from idea_factory.adapters.claude_cli import GateState, UsageGate
from idea_factory.adapters.codex_cli import (
    CodexConfig,
    CodexRunner,
    CodexStatus,
    ImageOutcome,
    ImageRequest,
    image_prompt,
)
from idea_factory.adapters.codex_cli.provider import codex_image_provider
from idea_factory.adapters.codex_cli.runner import FORBIDDEN_ENV, build_command, build_env
from idea_factory.knowledge.assets import store_file
from idea_factory.ops.dispatch import ProviderDeferred

FIXTURES = Path(__file__).parent.parent / "fixtures" / "codex_cli"


def make_cli(tmp_path: Path, scenario: str) -> tuple[str, Path]:
    record = tmp_path / f"{scenario}.record.json"
    script = tmp_path / f"codex-{scenario}"
    script.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{FIXTURES / "fake_codex.py"}" '
        f'{scenario} "{record}" "$@"\n'
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script), record


def runner_for(
    tmp_path: Path, scenario: str, gate: UsageGate | None = None, timeout_s: float = 20.0
) -> tuple[CodexRunner, Path]:
    binary, record = make_cli(tmp_path, scenario)
    cfg = CodexConfig(
        binary=binary,
        timeout_s=timeout_s,
        cancel_grace_s=2.0,
        codex_home=tmp_path / "codex-home",
        log_dir=tmp_path / "logs",
    )
    return CodexRunner(cfg, gate or UsageGate()), record


def run(runner: CodexRunner, prompt: str = "a gold mug") -> ImageOutcome:
    return asyncio.run(runner.run(ImageRequest(prompt=image_prompt(prompt))))


def test_env_never_carries_api_keys() -> None:
    parent = {k: "secret" for k in FORBIDDEN_ENV} | {"PATH": "/bin", "HOME": "/h", "X": "1"}
    env = build_env(CodexConfig(), parent)
    assert env == {"PATH": "/bin", "HOME": "/h"}
    env = build_env(CodexConfig(codex_home=Path("/ch")), parent)
    assert env["CODEX_HOME"] == "/ch"
    assert not FORBIDDEN_ENV & env.keys()


def test_command_is_headless_sandboxed_and_reads_prompt_from_stdin() -> None:
    cmd = build_command(
        CodexConfig(binary="codex", model="gpt-5.5"),
        ImageRequest(prompt="p", input_images=(Path("/a.png"),)),
        "/work",
    )
    assert cmd[:3] == ["codex", "exec", "--json"]
    assert cmd[cmd.index("-s") + 1] == "workspace-write"
    assert cmd[cmd.index("-C") + 1] == "/work"
    assert "--ignore-user-config" in cmd
    assert cmd[cmd.index("-i") + 1] == "/a.png"
    assert cmd[cmd.index("-m") + 1] == "gpt-5.5"
    assert cmd[-1] == "-"
    assert "--dangerously-bypass-approvals-and-sandbox" not in cmd


def test_image_prompt_uses_builtin_tool_only() -> None:
    p = image_prompt("  engraved slate coaster ")
    assert p.startswith("$imagegen engraved slate coaster")
    assert "Do not write code" in p


def test_success_finds_image_in_thread_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-never-reach-codex")
    runner, record = runner_for(tmp_path, "ok")
    out = run(runner)
    assert out.status is CodexStatus.SUCCEEDED, out.detail
    assert len(out.images) == 1
    assert out.thread_id
    assert out.thread_id in out.images[0]
    assert out.usage["input_tokens"] == 125000
    rec = json.loads(record.read_text())[0]
    assert "OPENAI_API_KEY" not in rec["env_keys"]
    assert rec["stdin"].startswith("$imagegen a gold mug")
    log = json.loads(next((tmp_path / "logs").glob("codex-*.json")).read_text())
    assert log["backend"] == "codex_cli_chatgpt"
    assert "a gold mug" not in json.dumps(log["prompt_sha256"])


def test_older_images_are_not_reported_again(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "ok")
    first = run(runner)
    second = run(runner)
    assert first.images
    assert second.images
    assert set(first.images).isdisjoint(second.images)


def test_api_key_login_is_refused_before_any_run(tmp_path: Path) -> None:
    gate = UsageGate()
    runner, record = runner_for(tmp_path, "apikey", gate)
    out = run(runner)
    assert out.status is CodexStatus.NOT_SUBSCRIPTION
    assert not record.exists()  # codex exec never started
    assert gate.check().state is GateState.SUSPENDED_MANUAL
    assert run(runner).status is CodexStatus.GATE_CLOSED


def test_usage_limit_closes_gate_and_queue_waits(tmp_path: Path) -> None:
    gate = UsageGate()
    runner, record = runner_for(tmp_path, "limit", gate)
    out = run(runner)
    assert out.status is CodexStatus.USAGE_LIMITED
    assert not gate.check().allowed
    again = run(runner)
    assert again.status is CodexStatus.GATE_CLOSED
    assert len(json.loads(record.read_text())) == 1  # no second attempt reached codex


def test_sign_in_problem_suspends(tmp_path: Path) -> None:
    gate = UsageGate()
    runner, _ = runner_for(tmp_path, "auth", gate)
    assert run(runner).status is CodexStatus.AUTH_FAILED
    assert gate.check().state is GateState.SUSPENDED_MANUAL


def test_finished_run_without_image(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "noimage")
    assert run(runner).status is CodexStatus.NO_IMAGE


def test_timeout_stops_the_process(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "slow", timeout_s=1.0)
    out = run(runner)
    assert out.status is CodexStatus.TIMED_OUT
    assert out.duration_s < 20


def test_provider_stores_images_and_charges_nothing(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "ok")
    provider = codex_image_provider(runner, tmp_path / "assets")
    result, cost = provider({"prompt": image_prompt("x")})
    assert cost == Decimal(0)
    (img,) = result["images"]
    assert (img["width"], img["height"]) == (16, 12)
    assert (tmp_path / "assets" / img["relpath"]).is_file()


def test_provider_defers_on_limits_and_fails_on_other_errors(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "limit")
    with pytest.raises(ProviderDeferred):
        codex_image_provider(runner, tmp_path / "a")({"prompt": "x"})
    runner, _ = runner_for(tmp_path, "noimage")
    with pytest.raises(RuntimeError, match="no_image"):
        codex_image_provider(runner, tmp_path / "a")({"prompt": "x"})


def test_store_is_content_addressed(tmp_path: Path) -> None:
    src = tmp_path / "a.png"
    src.write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00\x00\x00\x02\x00\x00\x00\x03"
    )
    one = store_file(tmp_path / "s", src)
    two = store_file(tmp_path / "s", src)
    assert one == two
    assert one.relpath.startswith(one.sha256[:2] + "/")
    assert (one.width, one.height) == (2, 3)
    bad = tmp_path / "a.gif"
    bad.write_bytes(b"GIF")
    with pytest.raises(ValueError, match="unsupported"):
        store_file(tmp_path / "s", bad)


def test_provider_keeps_only_the_final_image(tmp_path: Path) -> None:
    runner, _ = runner_for(tmp_path, "two")
    result, _ = codex_image_provider(runner, tmp_path / "assets")({"prompt": "x"})
    (img,) = result["images"]
    assert (img["width"], img["height"]) == (16, 12)
    assert len(result["discarded_intermediates"]) == 1

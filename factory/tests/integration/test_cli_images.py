"""Image commands end to end (V-07), against simulated Claude Code and Codex CLIs."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration
FAKE_CODEX = Path(__file__).parent.parent / "fixtures" / "codex_cli" / "fake_codex.py"


def _codex(bindir: Path, scenario: str) -> Path:
    script = bindir / "codex"
    record = bindir.parent / "codex-record.json"
    script.write_text(f'#!/bin/sh\nexec {sys.executable} {FAKE_CODEX} {scenario} {record} "$@"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return record


def _cli(db_url: str, bindir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_")}
    env |= {
        "DATABASE_URL": db_url,
        "FACTORY_ENV": "development",
        "PATH": f"{bindir}{os.pathsep}{env.get('PATH', '')}",
        "CODEX_HOME": str(bindir.parent / "codex-home"),
        "OPENAI_API_KEY": "sk-test-must-not-reach-codex",
    }
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "idea_factory.cli", *args],
        env=env,
        cwd=bindir.parent,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _ideas(db_url: str, bindir: Path) -> None:
    assert _cli(db_url, bindir, "setup").returncode == 0
    assert _cli(db_url, bindir, "authorize-subscription", "--by", "Stephan").returncode == 0
    out = _cli(db_url, bindir, "generate", "--ideas", "5", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stderr


def test_visualize_edit_and_list(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ideas(db_url, fake_cli)
    record = _codex(fake_cli, "ok")

    out = _cli(db_url, fake_cli, "visualize", "--ideas", "2")
    assert "Waiting" in out.stdout, out.stdout + out.stderr  # not authorized yet
    assert not record.exists()

    assert _cli(db_url, fake_cli, "authorize-codex", "--by", "Stephan").returncode == 0
    out = _cli(db_url, fake_cli, "visualize", "--ideas", "2")
    assert out.returncode == 0, out.stderr
    assert "Made visuals for 2 ideas." in out.stdout
    calls = json.loads(record.read_text())
    assert len(calls) == 2
    assert all("OPENAI_API_KEY" not in c["env_keys"] for c in calls)
    assert all(c["stdin"].startswith("$imagegen Product concept:") for c in calls)

    listing = _cli(db_url, fake_cli, "assets").stdout
    ids = re.findall(r"^([0-9a-f-]{36})\s+mockup", listing, re.M)
    assert len(ids) == 2

    out = _cli(db_url, fake_cli, "edit-asset", ids[0], "make the engraving gold")
    assert out.returncode == 0, out.stderr
    assert '"stored"' in out.stdout
    edit_call = json.loads(record.read_text())[-1]
    assert "-i" in edit_call["argv"]
    assert "Edit the attached image" in edit_call["stdin"]

    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            "SELECT kind, parent_id, provider, provider_ref, operation_id, storage_path "
            "FROM asset ORDER BY created_at"
        ).fetchall()
        assert [r[0] for r in rows] == ["mockup", "mockup", "edit"]
        assert str(rows[2][1]) == ids[0]
        assert all(r[2] == "codex_cli" and r[3] and r[4] for r in rows)
        for r in rows:
            assert (fake_cli.parent / "assets" / r[5]).is_file()
        ops = c.execute(
            "SELECT state, actual_usd FROM external_operation WHERE workflow='visual_concept'"
        ).fetchall()
        assert ops == [("succeeded", 0)] * 3

    # One shared asset root: move to a new root and gather the files, hash-checked.
    new_root = fake_cli.parent / "shared-assets"
    assert (
        _cli(db_url, fake_cli, "set-asset-root", str(new_root), "--by", "Stephan").returncode == 0
    )
    assert "[FILE MISSING]" in _cli(db_url, fake_cli, "assets").stdout
    out = _cli(db_url, fake_cli, "gather-assets", str(fake_cli.parent / "assets"))
    assert "Copied 3 files" in out.stdout, out.stdout + out.stderr
    assert "[FILE MISSING]" not in _cli(db_url, fake_cli, "assets").stdout


def test_usage_limit_pauses_image_queue(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ideas(db_url, fake_cli)
    assert _cli(db_url, fake_cli, "authorize-codex", "--by", "Stephan").returncode == 0
    record = _codex(fake_cli, "limit")
    out = _cli(db_url, fake_cli, "visualize", "--ideas", "3")
    assert out.returncode == EXIT_INCOMPLETE, out.stderr  # stopped early, not done
    assert "Made visuals for 0 ideas." in out.stdout
    assert len(json.loads(record.read_text())) == 1  # stopped after the first limit

    out = _cli(db_url, fake_cli, "visualize", "--ideas", "3")
    assert "Waiting" in out.stdout
    assert len(json.loads(record.read_text())) == 1  # the gate held; codex not called
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM asset").fetchone() == (0,)


def test_api_key_sign_in_is_refused(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ideas(db_url, fake_cli)
    assert _cli(db_url, fake_cli, "authorize-codex", "--by", "Stephan").returncode == 0
    record = _codex(fake_cli, "apikey")
    _cli(db_url, fake_cli, "visualize", "--ideas", "1")
    assert not record.exists()
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM asset").fetchone() == (0,)

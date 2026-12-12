"""Simulated `codex` CLI for contract tests. Never contacts any service.

Usage: fake_codex.py <scenario> <record_path> [codex args...]
Scenarios: ok, limit, noimage, slow, auth, apikey (login status reports an API key).
`codex login status` prints the sign-in mode; `codex exec` records argv, environment
variable names and stdin to record_path, then behaves as the scenario says. Images are
written to $CODEX_HOME/generated_images/<thread id>/ like the real CLI.
"""

import json
import os
import re
import struct
import sys
import time
import zlib
from pathlib import Path

scenario, record_path, *argv = sys.argv[1:]


def emit(obj: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def png(width: int, height: int, seed: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    raw = b"".join(b"\x00" + bytes([seed % 256, 0, 0]) * width for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


if argv[:2] == ["login", "status"]:
    print("Logged in using an API key" if scenario == "apikey" else "Logged in using ChatGPT")
    sys.exit(0)

stdin = sys.stdin.read()
records = []
if Path(record_path).exists():
    records = json.loads(Path(record_path).read_text())
records.append({"argv": argv, "env_keys": sorted(os.environ), "stdin": stdin})
Path(record_path).write_text(json.dumps(records))

thread = f"thread-{len(records)}-{os.getpid()}"
emit({"type": "thread.started", "thread_id": thread})
emit({"type": "turn.started"})

if scenario == "slow":
    time.sleep(60)

if scenario == "limit":
    emit({"type": "error", "message": "You've hit your usage limit. Try again in 3 hours."})
    emit({"type": "turn.failed", "error": {"message": "You've hit your usage limit."}})
    sys.exit(1)

if scenario == "auth":
    emit({"type": "error", "message": "401 Unauthorized: please sign in again"})
    sys.exit(1)

if scenario in ("ok", "two") and "ART CRITIQUE." in stdin[:200]:
    sys.path.insert(0, str(Path(__file__).parent.parent))
    import fake_critique

    emit(
        {
            "type": "item.completed",
            "item": {
                "type": "agent_message",
                "text": "```json\n" + json.dumps(fake_critique.critique(stdin)) + "\n```",
            },
        }
    )
elif scenario in ("ok", "two") and "REFERENCE STUDY." in stdin[:200]:
    # ADR 0033: guidance per attached reference, then a combined paragraph.
    n_images = len(re.findall(r"^Image \d+ \(", stdin, re.M))
    study = {
        "references": [
            {"n": i + 1, "guidance": f"Dense cross-hatched shadows and a bone palette ({i + 1})."}
            for i in range(n_images)
        ],
        "combined": "Heavy black ink, cross-hatched shadows, bone and aged-gold accents.",
    }
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(study)}})
elif scenario in ("ok", "two") and stdin.startswith("STYLE EXTRACTION."):
    # ADR 0034: the styles of an uploaded image, one new look the library lacks, and one
    # unknown key the factory must drop.
    seen = {
        "styles": [
            {"key": "engraving", "influence": 80},
            {"key": "gothic", "influence": 55},
            {"key": "pure_bw", "influence": 70},
            {"key": "full_color", "influence": 40},
            {"key": "not_a_style", "influence": 50},
        ],
        "primary": "engraving",
        "new_styles": [
            {
                "name": "Banknote guilloche",
                "category": "texture",
                "look": "fine interlaced spirograph lines like a banknote border",
            }
        ],
        "summary": "Engraved gothic linework in pure black and white.",
    }
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(seen)}})
elif scenario in ("ok", "two") and stdin.startswith("VISION CHECK."):
    seen = {"shapes": 3, "colors": ["red", "blue", "yellow"], "text": "Pledger"}
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(seen)}})
elif scenario in ("ok", "two") and stdin.startswith("VISUAL QUALITY REVIEW"):
    # The quality director: a middling score with one whole-image fix to suggest.
    crit = [
        "composition",
        "originality",
        "aesthetic",
        "emotional_impact",
        "typography",
        "visual_hierarchy",
        "anatomy_structure",
        "artifacts",
        "background",
        "brief_compliance",
        "brand_consistency",
        "manufacturing_suitability",
    ]
    expected = re.search(r'The intended text is exactly: "([^"]*)"', stdin)
    answer = {
        "scores": {k: (None if k == "brand_consistency" else 6) for k in crit},
        "explanations": {k: f"{k} is serviceable but not distinctive." for k in crit},
        "text_found": expected.group(1) if expected else "",
        "spelling_ok": True if expected else None,
        "defects": [{"kind": "muddy shading", "where": "lower left", "severity": "minor"}],
        "suggested_edits": [
            {
                "target": "the background",
                "instruction": "simplify it to one flat tone",
                "scope": "whole",
                "priority": 1,
            },
            {
                "target": "the left hand",
                "instruction": "redraw the fingers cleanly",
                "scope": "region",
                "priority": 2,
            },
        ],
        "summary": "A clear idea with average execution. Simplify the background.",
    }
    emit(
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "```json\n" + json.dumps(answer) + "\n```"},
        }
    )
elif scenario in ("ok", "two") and stdin.startswith(("VISUAL ANALYSIS", "VISUAL EXCLUSION")):
    # Looking at images: answer in text, make no image (simulated vision).
    if stdin.startswith("VISUAL ANALYSIS"):
        n = stdin.count("image ") or 1
        answer = {
            "images": [
                {
                    "n": 1,
                    "subject": "a lifter under a loaded barbell",
                    "style": "bold ink illustration",
                    "composition": "low angle, centered",
                    "colors": ["black", "red", "white"],
                    "typography": "PR OR DIE TRYING",
                    "symbols": ["barbell", "skull plate"],
                    "mood": "relentless",
                }
            ][:n],
            "shared": "heavy black linework, red accents, strength culture",
            "differences": "one is typographic, one is figurative",
        }
    else:
        hits = []
        if "nautical:" in stdin:
            hits.append(
                {
                    "rule": "nautical",
                    "severity": "core",
                    "reason": "a lighthouse and sea are the main subject",
                }
            )
        answer = {"violations": hits, "description": "a lighthouse keeper at night"}
    emit(
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "```json\n" + json.dumps(answer) + "\n```"},
        }
    )
elif scenario in ("ok", "two"):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    out = home / "generated_images" / thread
    out.mkdir(parents=True, exist_ok=True)
    if scenario == "two":  # an intermediate render first, then the final one
        (out / "exec-0.png").write_bytes(png(8, 8, 7))
        time.sleep(0.05)
    (out / "exec-1.png").write_bytes(png(16, 12, len(records) + len(stdin)))
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": "Image made."}})

emit(
    {
        "type": "turn.completed",
        "usage": {"input_tokens": 125000, "cached_input_tokens": 120000, "output_tokens": 300},
    }
)

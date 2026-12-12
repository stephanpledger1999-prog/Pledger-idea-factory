"""The vision check (ADR 0032): does a backend really see attached images on this computer?

Before Claude may critique finished art, one cheap call shows it a picture it cannot
guess: three shapes in three colours and a printed word, drawn here. The answer is
checked against what was drawn. A model that receives no image cannot pass. The result
is stored per backend (creative.vision_check) and the critic setting refuses Claude
until it has passed.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from dbos import DBOS

from idea_factory.generation.constraints import extract_json
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "vision_check"
WORD = "PLEDGER"
SHAPES = (("circle", "red", (220, 40, 40)), ("square", "blue", (40, 80, 220)),
          ("triangle", "yellow", (240, 200, 20)))  # fmt: skip
PROMPT = (
    "VISION CHECK. Look at the attached image. How many separate coloured shapes are on "
    "the white background (do not count letters), what colour is each, and what word is "
    'printed in black? Reply with only JSON: {"shapes": <number>, "colors": ["..."], '
    '"text": "..."}. If you cannot see an image, reply {"shapes": 0, "colors": [], '
    '"text": ""}.'
)


def make_image(out_dir: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (640, 400), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((40, 40, 180, 180), fill=SHAPES[0][2])
    d.rectangle((250, 40, 390, 180), fill=SHAPES[1][2])
    d.polygon([(530, 40), (460, 180), (600, 180)], fill=SHAPES[2][2])
    try:
        font: Any = ImageFont.load_default(size=72)
    except TypeError:  # Pillow before 10.1: the small bitmap font, scaled up below
        font = ImageFont.load_default()
    d.text((320, 300), WORD, fill="black", font=font, anchor="mm")
    path = out_dir / "vision-check.png"
    img.save(path)
    return path


def verify(answer: Any) -> tuple[bool, str]:
    """Whether the answer matches the drawing, and what was wrong if not."""
    if not isinstance(answer, dict):
        return False, "no JSON answer"
    problems = []
    try:
        shapes = int(answer.get("shapes") or 0)
    except (TypeError, ValueError):
        shapes = 0
    if shapes != len(SHAPES):
        problems.append(f"counted {shapes} shapes, not {len(SHAPES)}")
    colors = " ".join(str(c).lower() for c in answer.get("colors") or [])
    missing = [name for _, name, _ in SHAPES if name not in colors]
    if missing:
        problems.append("missed the colours " + ", ".join(missing))
    text = re.sub(r"[^A-Z]", "", str(answer.get("text") or "").upper())
    if WORD not in text:
        problems.append(f"read the word as {answer.get('text')!r}")
    return (not problems), ("; ".join(problems) or "saw all three shapes and the word")


@DBOS.workflow()
def vision_check(req: dict[str, Any]) -> dict[str, Any]:
    """One look at the test image by `req["backend"]`; stores and returns the result."""
    from idea_factory.generation.creative import settings as cset

    path = make_image(Path(req["asset_root"]) / "_tmp")
    payload: dict[str, Any] = {"prompt": PROMPT, "input_images": [str(path)],
                               "workflow": WORKFLOW}  # fmt: skip
    if req["backend"] == cset.CLAUDE_CRITIC:
        payload.update({"model": req["model"], "effort": req.get("effort")})
    else:
        payload["analyze"] = True
    out = dispatch(
        {
            "environment": req["environment"],
            "backend": req["backend"],
            "category": "subscription_usage",
            "workflow": WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req["idempotency_key"],
            "payload": payload,
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "ok": False,
                "detail": str(out.get("reason") or out.get("error") or "")}  # fmt: skip
    result = out["result"]
    answer = result.get("structured_output") or extract_json(str(result.get("text") or ""))
    ok, detail = verify(answer)
    return record_step(req["environment"], req["backend"], ok, detail, req["by"], answer)


@DBOS.step()
def record_step(
    env: str, backend: str, ok: bool, detail: str, by: str, answer: Any
) -> dict[str, Any]:
    from idea_factory.generation.creative import settings as cset

    at = datetime.now(tz=UTC).isoformat(timespec="seconds")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        cset.record_vision(conn, backend, ok, detail, at, by, env)
    return {"status": "succeeded", "ok": ok, "detail": detail, "at": at,
            "answer": json.loads(json.dumps(answer, default=str))}  # fmt: skip

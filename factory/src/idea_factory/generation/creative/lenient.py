"""Read a model's critique in the shapes models actually write.

Only the Claude CLI can be held to a JSON schema; Codex answers in free text that we parse
as JSON, and it names and shapes things its own way: plain strings where an object was
asked for, `type`/`change` instead of `scope`/`instruction`, a severity of "moderate", a
defect `description` instead of a `kind`, boxes as lists or percentages, numbers as text
(seen on Stephan's PC, 2026-12-12: every Codex critique was rejected). The strict models
in critic.py and director.py stay the contract for what is stored; these helpers map the
common variants onto it and drop what cannot be read, item by item, so one odd defect
does not throw away eleven good findings. Nothing here invents an observation: a field
the model did not give stays empty or the item is dropped.
"""

from __future__ import annotations

import re
from typing import Any

SEVERITY = {
    "minor": "minor", "low": "minor", "small": "minor", "slight": "minor", "cosmetic": "minor",
    "moderate": "minor", "medium": "minor", "mid": "minor", "noticeable": "minor",
    "major": "major", "high": "major", "serious": "major", "severe": "major",
    "significant": "major", "critical": "critical", "blocker": "critical",
    "fatal": "critical", "severe-critical": "critical",
}  # fmt: skip
SCOPE = {
    "region": "region", "local": "region", "area": "region", "localized": "region",
    "inpaint": "region", "spot": "region", "detail": "region",
    "whole": "whole", "global": "whole", "overall": "whole", "image": "whole",
    "composition": "whole", "layout": "whole", "full": "whole",
    "typography": "typography", "text": "typography", "lettering": "typography",
    "type": "typography", "font": "typography", "spelling": "typography",
    "color": "color", "colour": "color", "palette": "color", "colors": "color",
    "colours": "color", "tone": "color",
}  # fmt: skip
ASSESSMENT = {
    "strong": "strong", "excellent": "strong", "great": "strong",
    "works": "works", "good": "works", "solid": "works", "ok": "works", "fine": "works",
    "mixed": "mixed", "fair": "mixed", "uneven": "mixed", "moderate": "mixed",
    "weak": "weak", "poor": "weak", "bad": "weak", "fails": "weak",
    "not_applicable": "not_applicable", "not applicable": "not_applicable",
    "n/a": "not_applicable", "na": "not_applicable", "none": "not_applicable",
}  # fmt: skip


def text(v: Any, limit: int) -> str:
    """A string from whatever was given (lists joined, objects' values joined), cut to fit."""
    if v is None:
        return ""
    if isinstance(v, str):
        s = v
    elif isinstance(v, (list, tuple)):
        s = "; ".join(text(x, limit) for x in v if x not in (None, ""))
    elif isinstance(v, dict):
        s = ": ".join(text(x, limit) for x in v.values() if x not in (None, ""))
    else:
        s = str(v)
    s = " ".join(s.split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def first(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, "", [], {}):
            return d[k]
    return None


def strings(v: Any, *, items: int, limit: int = 300) -> list[str]:
    if v in (None, "", "none", "None"):
        return []
    seq = v if isinstance(v, (list, tuple)) else [v]
    out = [text(x, limit) for x in seq]
    return [s for s in out if s and s.lower() not in ("none", "n/a")][:items]


def boolean(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "y", "correct", "ok"):
            return True
        if s in ("false", "no", "n", "incorrect"):
            return False
    return None


def word(v: Any, table: dict[str, str]) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip().lower().replace("-", "_")
    return table.get(s) or table.get(s.replace("_", " "))


def number(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v)
        return float(m.group(0)) if m else None
    return None


def box(v: Any) -> dict[str, float] | None:
    """{x0, y0, x1, y1} as fractions; lists, x/y/width/height and percentages are read."""
    vals: list[float | None]
    if isinstance(v, (list, tuple)) and len(v) == 4:
        vals = [number(x) for x in v]
    elif isinstance(v, dict):
        if all(k in v for k in ("x0", "y0", "x1", "y1")):
            vals = [number(v[k]) for k in ("x0", "y0", "x1", "y1")]
        elif all(k in v for k in ("x", "y", "width", "height")):
            x, y, w, h = (number(v[k]) for k in ("x", "y", "width", "height"))
            vals = (
                [x, y, x + w, y + h] if None not in (x, y, w, h) else [None] * 4  # type: ignore[operator]
            )
        else:
            return None
    else:
        return None
    if any(x is None for x in vals):
        return None
    nums = [float(x) for x in vals if x is not None]
    if max(nums) > 1.0 and max(nums) <= 100.0:
        nums = [x / 100.0 for x in nums]
    nums = [min(1.0, max(0.0, x)) for x in nums]
    x0, y0, x1, y1 = nums
    if x1 - x0 < 0.01 or y1 - y0 < 0.01:
        return None
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def defect(d: Any) -> dict[str, Any] | None:
    """A located fault: kind, where, severity, box."""
    if isinstance(d, str):
        d = {"description": d}
    if not isinstance(d, dict):
        return None
    desc = text(first(d, "description", "detail", "issue", "problem", "note"), 400)
    kind = text(first(d, "kind", "type", "category", "name", "defect"), 60)
    if len(kind) < 2:
        kind = text(desc, 60)
    where = text(first(d, "where", "location", "region", "area", "position"), 160)
    if not where and desc and desc != kind:
        where = text(desc, 160)
    severity = word(first(d, "severity", "level", "impact"), SEVERITY) or "minor"
    if len(kind) < 2:
        return None
    return {
        "kind": kind,
        "where": where,
        "severity": severity,
        "box": box(first(d, "box", "bbox", "bounding_box", "region_box")),
    }


def fix(f: Any, i: int, *, dimensions: dict[str, str] | None = None) -> dict[str, Any] | None:
    """A targeted fix (critique v2) or suggested edit (v1): target, instruction, scope,
    priority, box, and the dimension when `dimensions` (synonym -> dimension) is given."""
    if isinstance(f, str):
        f = {"instruction": f}
    if not isinstance(f, dict):
        return None
    instruction = text(
        first(f, "instruction", "change", "fix", "action", "edit", "suggestion", "description"),
        400,
    )
    if len(instruction) < 5:
        return None
    b = box(first(f, "box", "bbox", "bounding_box"))
    scope = word(first(f, "scope", "type", "kind"), SCOPE) or ("region" if b else "whole")
    target = text(first(f, "target", "area", "element", "where", "location", "region"), 160)
    if len(target) < 2:
        target = text(instruction, 160)
    p = number(first(f, "priority", "rank", "order"))
    priority = int(min(3, max(1, round(p)))) if p is not None else min(3, i + 1)
    out: dict[str, Any] = {
        "target": target, "instruction": instruction, "scope": scope, "priority": priority,
    }  # fmt: skip
    if dimensions is not None:
        dim = word(first(f, "dimension", "criterion", "aspect"), dimensions)
        out["dimension"] = dim or {"typography": "typography", "color": "color"}.get(
            scope, "execution" if scope == "region" else "composition"
        )
        out["box"] = b
    return out

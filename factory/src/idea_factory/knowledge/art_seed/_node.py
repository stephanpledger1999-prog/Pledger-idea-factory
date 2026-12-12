"""One knowledge entry, written compactly in the seed modules."""

from __future__ import annotations

from typing import Any

Cite = tuple[str, str] | str
Link = tuple[str, str] | tuple[str, str, str]


def n(
    key: str,
    kind: str,
    name: str,
    summary: str,
    *,
    why: str,
    use: str,
    breaks: str = "",
    fails: str = "",
    signals: tuple[str, ...] = (),
    vocab: tuple[str, ...] = (),
    suits: tuple[str, ...] = (),
    cites: tuple[Cite, ...] = (),
    links: tuple[Link, ...] = (),
) -> dict[str, Any]:
    return {
        "key": key,
        "kind": kind,
        "name": name,
        "summary": summary,
        "why_it_works": why,
        "how_to_use": use,
        "when_to_break": breaks,
        "failure_modes": fails,
        "visual_signals": list(signals),
        "vocabulary": list(vocab),
        "suits": list(suits),
        "cites": [(c, "") if isinstance(c, str) else c for c in cites],
        "links": [(lk[0], lk[1], lk[2] if len(lk) > 2 else "") for lk in links],
    }

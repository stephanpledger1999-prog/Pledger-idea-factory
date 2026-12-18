"""Creative understanding and artistic research: the first stage of pipeline v2 (ADR 0032).

Before any concept is written, one reasoning call studies the request:

- Understanding: what the person actually wants (also from slang, shorthand and
  incomplete ideas), for whom, the culture around it (rituals, insider codes, what the
  audience would reject), what must be there and what must not, open questions with the
  assumption taken, and what success would look like to the audience.
- Research: which entries of the artistic knowledge base apply and why, a few genuinely
  different creative directions built from them, and the pitfalls this brief invites.
  Only known entries count; anything new the model knows of goes to `proposed_knowledge`
  and waits for a person.

The study is stored per batch (creative_study) and steers the concepts, the art
direction, the critique and the "why it works" explanation.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge.art_knowledge import KINDS, valid_keys

STUDY_VERSION = "study-v1"
STUDY_WORKFLOW = "creative_study"

STUDY_SYSTEM = (
    "You are the art director and cultural researcher of an independent design studio. "
    "Before anything is designed you work out what the person really wants, who it is for "
    "and what that audience's culture values, and you choose which principles of art and "
    "design the work should build on and why. You reason from principles, not style "
    "keywords. You never copy protected work. Reply with JSON that matches the provided "
    "schema and nothing else."
)

KindName = Literal[
    "principle", "composition", "color", "typography", "illustration", "drawing",
    "symbolism", "storytelling", "movement", "discipline", "aesthetic", "production",
    "pitfall",
]  # fmt: skip
assert set(KindName.__args__) == set(KINDS)  # type: ignore[attr-defined]  # noqa: S101


class OpenQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=200)
    assumption: str = Field(min_length=5, max_length=240)


class Understanding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str = Field(min_length=20, max_length=500)
    audience: str = Field(min_length=3, max_length=300)
    culture: str = Field(default="", max_length=700)
    must_have: list[str] = Field(default_factory=list, max_length=6)
    must_avoid: list[str] = Field(default_factory=list, max_length=6)
    open_questions: list[OpenQuestion] = Field(default_factory=list, max_length=4)
    success: str = Field(min_length=10, max_length=300)


class Influence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=2, max_length=61)
    why: str = Field(min_length=10, max_length=300)


class Direction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=80)
    idea: str = Field(min_length=20, max_length=400)
    keys: list[str] = Field(min_length=1, max_length=5)
    emotion: str = Field(default="", max_length=120)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=80)
    kind: KindName
    summary: str = Field(min_length=20, max_length=300)
    why_it_works: str = Field(min_length=20, max_length=400)


class HumanExperience(BaseModel):
    """One real experience of the audience (ADR 0039)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=80)
    behavior: str = Field(default="", max_length=200)
    motivation: str = Field(default="", max_length=200)
    insecurity_or_desire: str = Field(default="", max_length=200)
    emotion: str = Field(default="", max_length=120)
    source: Literal["given", "discovered"] = "given"


class Study(BaseModel):
    model_config = ConfigDict(extra="forbid")

    understanding: Understanding
    experiences: list[HumanExperience] = Field(default_factory=list, max_length=16)
    influences: list[Influence] = Field(min_length=1, max_length=10)
    directions: list[Direction] = Field(min_length=2, max_length=6)
    pitfalls: list[Influence] = Field(default_factory=list, max_length=6)
    proposed_knowledge: list[Proposal] = Field(default_factory=list, max_length=2)


def schema() -> dict[str, Any]:
    return Study.model_json_schema()


def prompt(
    *,
    brief: str,
    catalog: str,
    pinned: list[str],
    avoided: list[str],
    taste: str = "",
    count: int,
    art_direction: str = "",
    psychology: str = "",
) -> str:
    """`psychology` (ADR 0039): the audience profile and, for a brand, its creative world;
    the study then lists the human experiences the concepts will speak to."""
    parts = [
        "CREATIVE STUDY. Study this request before any concept is written.",
        "The request:\n" + brief.strip()[:3000],
    ]
    if psychology:
        parts.append(psychology)
    if art_direction:
        parts.append(art_direction)
    if taste:
        parts.append(taste)
    parts.append(
        "1. understanding: what the person actually wants. Read slang, shorthand and "
        "half-formed ideas generously and say plainly what they mean. intent (in your own "
        "words), audience (who wears or uses it, and where), culture (the audience's "
        "rituals, insider codes, references and humour, and what they would find fake or "
        "disrespectful), must_have, must_avoid, open_questions (only real ambiguities, "
        "each with the assumption you will work on), success (what would make the "
        "audience love it)."
    )
    parts.append(
        "2. influences: 3 to 8 entries from the knowledge list below that this work "
        "should build on, each with why it fits this brief specifically (not a definition). "
        "Mix kinds: at least one principle or composition entry, and colour or typography "
        "where they matter. Use the exact keys."
    )
    parts.append(
        f"3. directions: {min(max(3, count), 5)} genuinely different creative directions "
        "for this brief. Each has a name, the idea (what it says and how it looks, in two "
        "sentences), the keys of the entries it is built on, and the emotion it aims for. "
        "Directions must differ in idea and structure, not only in style or colour."
        + (
            " Build them on the interpretation methods in the settings above (symbol, "
            "metaphor, myth, inner state, mood, story, abstraction), not on the obvious "
            "picture of the audience, the activity or the slogan."
            if art_direction
            else ""
        )
    )
    parts.append(
        "4. pitfalls: the clichés and failure modes this brief invites (keys from the list, "
        "especially pitfalls), each with why it is a risk here."
    )
    parts.append(
        "5. proposed_knowledge (optional, at most 2): a principle, technique or cultural "
        "fact this brief needs that the list lacks. It is stored for a person to check and "
        "is not used until then."
    )
    if pinned:
        parts.append(
            "The person asked to build on these entries: " + ", ".join(pinned) + ". Include "
            "them in influences and use them in at least one direction."
        )
    if avoided:
        parts.append("The person asked not to use: " + ", ".join(avoided) + ".")
    parts.append("Knowledge list (key: name and one line):\n" + catalog)
    parts.append(
        'Return {"understanding": {...}, '
        + ('"experiences": [...], ' if psychology else "")
        + '"influences": [...], "directions": [...], '
        '"pitfalls": [...], "proposed_knowledge": [...]}.'
    )
    return "\n\n".join(parts)


def parse(data: Any, known: set[str], pinned: list[str] | None = None) -> dict[str, Any] | None:
    """A validated study with unknown keys removed, or None when unusable. Directions that
    lose all their keys keep their idea (they still steer concepts)."""
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("experiences"), (list, type(None))):
        data = {**data, "experiences": []}
    elif data.get("experiences"):
        # An experience the model wrote badly is dropped, not the whole study.
        good = []
        for e in data["experiences"][:16]:
            try:
                good.append(HumanExperience.model_validate(e).model_dump())
            except ValidationError:
                continue
        data = {**data, "experiences": good}
    try:
        s = Study.model_validate(data)
    except ValidationError:
        return None
    influences = [i.model_dump() for i in s.influences if i.key in known]
    have = {i["key"] for i in influences}
    for k in pinned or []:
        if k in known and k not in have:
            influences.append({"key": k, "why": "Asked for by the person."})
            have.add(k)
    directions = []
    for d in s.directions:
        dd = d.model_dump()
        dd["keys"] = valid_keys(dd["keys"], known, 5)
        directions.append(dd)
    return {
        "understanding": s.understanding.model_dump(),
        "experiences": [e.model_dump() for e in s.experiences],
        "influences": influences,
        "directions": directions,
        "pitfalls": [p.model_dump() for p in s.pitfalls if p.key in known],
        "proposed_knowledge": [p.model_dump() for p in s.proposed_knowledge],
        "version": STUDY_VERSION,
    }


def as_text(study: dict[str, Any]) -> str:
    """The study for the prompts after it (concepts, critique, art direction)."""
    u = study["understanding"]
    lines = [f"What the person wants: {u['intent']}", f"Audience: {u['audience']}"]
    if u.get("culture"):
        lines.append(f"Their culture: {u['culture']}")
    if u.get("must_have"):
        lines.append("Must have: " + "; ".join(u["must_have"]))
    if u.get("must_avoid"):
        lines.append("Must avoid: " + "; ".join(u["must_avoid"]))
    for q in u.get("open_questions") or []:
        lines.append(f"Open question: {q['question']} Working assumption: {q['assumption']}")
    lines.append(f"Success looks like: {u['success']}")
    if study.get("experiences"):
        lines.append(
            "Human experiences to speak to (each concept picks one; spread them):\n"
            + "\n".join(
                f"- {e['name']}: "
                + "; ".join(
                    x
                    for x in (
                        e.get("behavior"), e.get("motivation"),
                        e.get("insecurity_or_desire"), e.get("emotion"),
                    )
                    if x
                )
                for e in study["experiences"]
            )
        )  # fmt: skip
    if study.get("influences"):
        lines.append(
            "Build on: " + "; ".join(f"{i['key']} ({i['why']})" for i in study["influences"])
        )
    if study.get("pitfalls"):
        lines.append(
            "Pitfalls to avoid: " + "; ".join(f"{p['key']} ({p['why']})" for p in study["pitfalls"])
        )
    return "\n".join(lines)


def direction_lines(study: dict[str, Any]) -> list[str]:
    return [
        f"{d['name']}: {d['idea']}"
        + (f" Built on: {', '.join(d['keys'])}." if d.get("keys") else "")
        + (f" Emotion: {d['emotion']}." if d.get("emotion") else "")
        for d in study.get("directions") or []
    ]


def used_keys(study: dict[str, Any]) -> list[str]:
    keys = [i["key"] for i in study.get("influences") or []]
    for d in study.get("directions") or []:
        keys += d.get("keys") or []
    return list(dict.fromkeys(keys))

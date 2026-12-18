"""Audience psychology and creative worlds (ADR 0039).

Before developing artwork, the study explores what the audience actually lives through:
experiences, motivations, behaviours, insecurities, desires and emotions. A profile gives
it a starting list and the source material a brand draws on; the study always adds
experiences it discovers on its own.

- Built-in audience profiles (gym culture today) are detected from the request's words.
- A brand may have its own creative world (`brand_creative_world`, edited by a person). It
  is used only for that brand's work, so one brand's aesthetics never reach another.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from idea_factory.generation.creative import interpretation as ip

PROFILE_VERSION = "creative-profile-v1"


class Experience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=80)
    note: str = Field(default="", max_length=300)


class CreativeProfile(BaseModel):
    """An audience's psychology and, for a brand, the world its art draws from."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80)
    audience: str = Field(default="", max_length=400)
    experiences: list[Experience] = Field(default_factory=list, max_length=30)
    # Source material: sculpture, myths, philosophy, history... one line each.
    worlds: list[str] = Field(default_factory=list, max_length=30)
    # How subjects are treated (anatomy, material, gender, sensuality, palette words).
    subject_notes: list[str] = Field(default_factory=list, max_length=12)
    # Never in this brand's or audience's work.
    avoid: list[str] = Field(default_factory=list, max_length=12)
    # Favoured interpretation lenses, 1..3 (default 1 for every lens).
    lens_weights: dict[str, int] = Field(default_factory=dict)
    # Freedom: what may change from piece to piece while the brand stays recognisable.
    vary: list[str] = Field(default_factory=list, max_length=10)

    def model_post_init(self, _: Any) -> None:
        self.lens_weights = {
            k: max(1, min(3, int(v))) for k, v in self.lens_weights.items() if k in ip.LENSES
        }


GYM = CreativeProfile(
    name="Gym culture",
    audience="people who train seriously: lifters, bodybuilders, athletes and people "
    "rebuilding themselves through training",
    experiences=[
        Experience(name="Body dysmorphia", note="never seeing what others see in the mirror"),
        Experience(name="Training after heartbreak", note="turning grief into the next set"),
        Experience(name="The pursuit of perfection", note="the physique that is never done"),
        Experience(name="Quiet confidence", note="strength that no longer needs to be shown"),
        Experience(
            name="Physical and emotional exhaustion", note="the body and the mind both spent"
        ),
        Experience(
            name="Masculinity and femininity", note="what strength means for each, and between"
        ),
        Experience(name="Obsession with progress", note="numbers, photos, the log book"),
        Experience(name="Training as an escape", note="the one hour where nothing else exists"),
        Experience(name="Pre-workout rituals", note="music, chalk, wraps, the same order"),
        Experience(name="The loneliness of self-improvement", note="5 a.m. and nobody else awake"),
        Experience(
            name="The relationship between beauty and strength",
            note="being looked at versus being capable",
        ),
        Experience(
            name="Fear of becoming who you used to be", note="the old self is one bad month away"
        ),
    ],
    lens_weights={},
)

# Words that mark a request as gym culture (whole words, any of them).
_GYM_WORDS = (
    "gym", "lifting", "lifter", "lifters", "bodybuilding", "bodybuilder", "powerlifting",
    "fitness", "training", "workout", "physique", "strength", "gym_apparel", "athlete",
    "crossfit", "weightlifting", "shredded",
)  # fmt: skip

BUILTIN: dict[str, CreativeProfile] = {"gym": GYM}


def detect(*texts: str) -> str | None:
    """The built-in audience a request is about, if any."""
    low = " ".join(t for t in texts if t).lower().replace("-", " ")
    words = set(re.findall(r"[a-z_]+", low))
    if any(w in words for w in _GYM_WORDS):
        return "gym"
    return None


def profile_text(profile: CreativeProfile | None, *, brand: bool = False) -> str:
    """The profile for the study and concept calls."""
    if profile is None:
        return (
            "AUDIENCE PSYCHOLOGY. Explore the real experiences of this audience before any "
            "image: what they do, want, fear, hide and feel, in their own terms."
        )
    head = (
        f"CREATIVE WORLD OF {profile.name.upper()} (this brand only; do not carry it to "
        "other work)."
        if brand
        else f"AUDIENCE PSYCHOLOGY: {profile.name}."
    )
    parts = [head]
    if profile.audience:
        parts.append(f"Audience: {profile.audience}")
    if profile.experiences:
        parts.append(
            "Experiences to explore (a starting point; discover others yourself):\n"
            + "\n".join(
                f"- {e.name}" + (f": {e.note}" if e.note else "") for e in profile.experiences
            )
        )
    if profile.worlds:
        parts.append(
            "Source material to draw on (reinterpret, never copy a known work):\n- "
            + "\n- ".join(profile.worlds)
        )
    if profile.subject_notes:
        parts.append("How subjects are treated:\n- " + "\n- ".join(profile.subject_notes))
    if profile.vary:
        parts.append(
            "What changes from piece to piece (keep the brand recognisable, vary these): "
            + "; ".join(profile.vary)
        )
    if profile.avoid:
        parts.append("Never: " + "; ".join(profile.avoid))
    return "\n".join(parts)


def study_text(profile: CreativeProfile | None, *, brand: bool = False) -> str:
    """What the creative study is asked to add (its `experiences` list)."""
    return (
        profile_text(profile, brand=brand)
        + "\n\nIn experiences, list 8 to 14 real human experiences this work could speak "
        "to: each with the behaviour people show, the motivation underneath, the "
        "insecurity or desire involved and the emotion. Keep the ones above that fit this "
        "request, and discover at least four more yourself (source 'discovered')."
    )


def merged(brand: CreativeProfile | None, audience: str | None) -> CreativeProfile | None:
    """A brand's profile includes the audience's experiences it does not already name."""
    base = BUILTIN.get(audience or "")
    if brand is None:
        return base
    if base is None:
        return brand
    have = {e.name.lower() for e in brand.experiences}
    extra = [e for e in base.experiences if e.name.lower() not in have]
    room = 30 - len(brand.experiences)
    return brand.model_copy(update={"experiences": [*brand.experiences, *extra[: max(0, room)]]})

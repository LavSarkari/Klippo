"""Declarative per-sentence beat art direction schema and planners for Klippo V2."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from klippo.motion import SPRING_PRESETS, MotionConfig

BEAT_TYPES: tuple[str, ...] = (
    "metric_chart",
    "editorial_quote",
    "split_compare",
    "step_flow",
    "code_terminal",
    "callout_spotlight",
    "headline_poster",
    "map_journey",
)

VALID_SFX_TAGS: tuple[str, ...] = (
    "whoosh",
    "pop",
    "hit",
    "riser",
    "tick",
    "shutter",
    "sub_boom",
)

_METRIC_RE = re.compile(
    r"(?:\d+\s*%|\$\s*\d|\b\d+(?:\.\d+)?\s*(?:x|×|k|m|b|ms|s|sec|seconds?|hours?|minutes?)\b"
    r"|\b(?:drop(?:ped)?|grew|grow|increas(?:e|ed)|decreas(?:e|ed)|reduc(?:e|ed)|percent|cost|costs|revenue|spend|cheaper|faster)\b)",
    re.IGNORECASE,
)
_SPLIT_RE = re.compile(
    r"\b(?:before|after|vs\.?|versus|instead|old\s+way|new\s+way|compared\s+to|rather\s+than)\b",
    re.IGNORECASE,
)
_STEP_RE = re.compile(
    r"\b(?:first|second|third|step\s*\d*|then|next|finally)\b",
    re.IGNORECASE,
)
_CODE_RE = re.compile(
    r"(?:`[^`]+`|\(\)|\{\}|\b(?:uv|npm|npx|git|pip|ffmpeg|python|docker|cli|code|command|terminal|api|mcp|json)\b)",
    re.IGNORECASE,
)
_JOURNEY_RE = re.compile(
    r"(?:\bfrom\b.+\bto\b|\b\d+\s*(?:days?|weeks?|months?|years?)\b|\b(?:19|20)\d{2}\b)",
    re.IGNORECASE,
)


class SafeZone(BaseModel):
    """Reserved safe-zone margins (percent of stage) keeping graphics clear of captions."""

    top_pct: float = Field(default=6.0, ge=0.0, le=45.0)
    bottom_pct: float = Field(default=24.0, ge=0.0, le=45.0)
    left_pct: float = Field(default=6.0, ge=0.0, le=45.0)
    right_pct: float = Field(default=6.0, ge=0.0, le=45.0)
    caption_reserve: bool = True


class BeatSfxCue(BaseModel):
    """Relative CC0 SFX trigger anchored to a beat's ``start_ms``."""

    tag: str
    offset_ms: int = Field(default=0, ge=0)
    gain_db: float = Field(default=-9.0, ge=-40.0, le=6.0)


class CameraHint(BaseModel):
    """Optional camera rig hint synchronized to a SceneBeat."""

    move: str = "glide"
    at_ms: int = Field(default=0, ge=0)
    to_scale: float = Field(default=1.08, ge=1.0, le=2.0)
    parallax: float = Field(default=0.2, ge=0.0, le=1.0)


class SceneBeat(BaseModel):
    """One purpose-built visual composition tied to a spoken sentence or clause."""

    beat_id: str
    type: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    spoken_text: str = ""
    layer: Literal["behind_subject", "over_video", "full_scene"] = "over_video"
    layout: str = "full_scene"
    motion: MotionConfig = Field(default_factory=MotionConfig)
    camera_hint: CameraHint | None = None
    props: dict[str, Any] = Field(default_factory=dict)
    sfx: list[BeatSfxCue] = Field(default_factory=list)


class BeatPlan(BaseModel):
    """Complete declarative beat art-direction plan for a video timeline."""

    schema_version: str = "2.0"
    style_id: str = "klippo-depth-card"
    aspect_ratio: str = "9:16"
    safe_zone: SafeZone = Field(default_factory=lambda: default_safe_zone("9:16"))
    beats: list[SceneBeat] = Field(default_factory=list)


def default_safe_zone(aspect_ratio: str = "9:16") -> SafeZone:
    """Return canonical PROJECT.md caption-safe margins for an aspect ratio."""
    ar = str(aspect_ratio).strip()
    if ar == "1:1":
        return SafeZone(top_pct=6.0, bottom_pct=20.0, left_pct=6.0, right_pct=6.0, caption_reserve=True)
    if ar == "16:9":
        return SafeZone(top_pct=6.0, bottom_pct=21.0, left_pct=5.0, right_pct=5.0, caption_reserve=True)
    return SafeZone(top_pct=6.0, bottom_pct=24.0, left_pct=6.0, right_pct=6.0, caption_reserve=True)


def suggest_beat_type(text: str) -> str:
    """Deterministic fallback classifier mapping spoken text to a beat archetype."""
    clean = (text or "").strip()
    if not clean:
        return "editorial_quote"

    if _CODE_RE.search(clean):
        return "code_terminal"
    if _SPLIT_RE.search(clean):
        return "split_compare"
    if _STEP_RE.search(clean):
        return "step_flow"
    if _METRIC_RE.search(clean):
        return "metric_chart"
    if _JOURNEY_RE.search(clean):
        return "map_journey"

    words = clean.split()
    alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
    is_short_punch = (
        0 < len(words) <= 4
        and (clean.endswith("!") or (alpha_words and all(w.isupper() for w in alpha_words)))
    )
    if is_short_punch:
        return "headline_poster"

    return "editorial_quote"


def plan_sfx_for_beat(beat: SceneBeat) -> list[BeatSfxCue]:
    """Generate default synced CC0 SFX cues for a ``SceneBeat``."""
    btype = beat.type
    if btype == "metric_chart":
        return [
            BeatSfxCue(tag="whoosh", offset_ms=0, gain_db=-9.0),
            BeatSfxCue(tag="tick", offset_ms=260, gain_db=-13.0),
            BeatSfxCue(tag="pop", offset_ms=520, gain_db=-8.0),
        ]
    if btype == "split_compare":
        return [
            BeatSfxCue(tag="whoosh", offset_ms=0, gain_db=-8.0),
            BeatSfxCue(tag="hit", offset_ms=240, gain_db=-7.0),
        ]
    if btype == "step_flow":
        return [
            BeatSfxCue(tag="pop", offset_ms=0, gain_db=-10.0),
            BeatSfxCue(tag="tick", offset_ms=200, gain_db=-13.0),
            BeatSfxCue(tag="pop", offset_ms=400, gain_db=-10.0),
        ]
    if btype == "code_terminal":
        return [
            BeatSfxCue(tag="shutter", offset_ms=0, gain_db=-10.0),
            BeatSfxCue(tag="tick", offset_ms=320, gain_db=-14.0),
        ]
    if btype == "callout_spotlight":
        return [
            BeatSfxCue(tag="shutter", offset_ms=0, gain_db=-9.0),
            BeatSfxCue(tag="tick", offset_ms=220, gain_db=-12.0),
        ]
    if btype == "headline_poster":
        return [
            BeatSfxCue(tag="sub_boom", offset_ms=0, gain_db=-6.0),
            BeatSfxCue(tag="whoosh", offset_ms=max(0, (beat.end_ms - beat.start_ms) - 320), gain_db=-9.0),
        ]
    if btype == "map_journey":
        return [
            BeatSfxCue(tag="shutter", offset_ms=0, gain_db=-9.0),
            BeatSfxCue(tag="whoosh", offset_ms=180, gain_db=-9.0),
            BeatSfxCue(tag="tick", offset_ms=480, gain_db=-12.0),
        ]
    # editorial_quote (default)
    return [
        BeatSfxCue(tag="riser", offset_ms=0, gain_db=-10.0),
        BeatSfxCue(tag="pop", offset_ms=280, gain_db=-9.0),
    ]


def validate_beat_plan(plan: BeatPlan | dict[str, Any]) -> list[str]:
    """Validate a ``BeatPlan`` or raw dict. Returns list of errors (empty == valid)."""
    errors: list[str] = []

    if isinstance(plan, dict):
        try:
            parsed = BeatPlan.model_validate(plan)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err.get("loc", ()))
                errors.append(f"{loc}: {err.get('msg', 'validation error')}")
            return errors
    elif isinstance(plan, BeatPlan):
        parsed = plan
    else:
        return [f"Expected BeatPlan or dict, got {type(plan).__name__}"]

    sz = parsed.safe_zone
    if sz.top_pct + sz.bottom_pct >= 90.0:
        errors.append(
            f"safe_zone vertical margins too large: top_pct ({sz.top_pct}) + bottom_pct ({sz.bottom_pct}) >= 90"
        )
    if sz.left_pct + sz.right_pct >= 90.0:
        errors.append(
            f"safe_zone horizontal margins too large: left_pct ({sz.left_pct}) + right_pct ({sz.right_pct}) >= 90"
        )

    seen_ids: set[str] = set()
    for beat in parsed.beats:
        if beat.beat_id in seen_ids:
            errors.append(f"Duplicate beat_id '{beat.beat_id}'")
        seen_ids.add(beat.beat_id)

        if beat.type not in BEAT_TYPES:
            errors.append(
                f"Beat '{beat.beat_id}': unknown type '{beat.type}'. Valid types: {', '.join(BEAT_TYPES)}"
            )

        if beat.end_ms <= beat.start_ms:
            errors.append(
                f"Beat '{beat.beat_id}': end_ms ({beat.end_ms}) must be greater than start_ms ({beat.start_ms})"
            )

        if beat.motion.preset not in SPRING_PRESETS:
            errors.append(
                f"Beat '{beat.beat_id}': invalid motion.preset '{beat.motion.preset}'"
            )
        if beat.motion.hero_preset not in SPRING_PRESETS:
            errors.append(
                f"Beat '{beat.beat_id}': invalid motion.hero_preset '{beat.motion.hero_preset}'"
            )

        for cue in beat.sfx:
            if cue.tag not in VALID_SFX_TAGS:
                errors.append(
                    f"Beat '{beat.beat_id}': invalid sfx tag '{cue.tag}'. Valid tags: {', '.join(VALID_SFX_TAGS)}"
                )

    # Check overlapping windows on sorted beats
    ordered = sorted(parsed.beats, key=lambda b: (b.start_ms, b.end_ms))
    for i in range(1, len(ordered)):
        prev = ordered[i - 1]
        curr = ordered[i]
        if curr.start_ms < prev.end_ms:
            errors.append(
                f"Overlapping beats: '{prev.beat_id}' ({prev.start_ms}-{prev.end_ms}ms) "
                f"overlaps '{curr.beat_id}' ({curr.start_ms}-{curr.end_ms}ms)"
            )

    return errors

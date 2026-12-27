"""Pydantic v2 models for Klippo timeline.json schema v1.0."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from klippo.envelope import KlippoError, validate_safe_rel_path


class Canvas(BaseModel):
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: float = Field(default=30.0, gt=0)
    fps_num: int = Field(default=30000, gt=0)
    fps_den: int = Field(default=1000, gt=0)
    background_color: str = "#0D0E12"
    safe_zone_preset: str = "reels_shorts_tiktok_v1"

    def rational_fps(self) -> str:
        """Return exact rational FFmpeg fps string (e.g., 30000/1001 or 30000/1000)."""
        return f"{self.fps_num}/{self.fps_den}"


class StyleConfig(BaseModel):
    style_id: str = "klippo-clean-cuts"
    tier: int = 1
    palette: dict[str, str] = Field(
        default_factory=lambda: {
            "primary": "#F4F4F5",
            "accent": "#F59E0B",
            "surface": "rgba(17, 17, 24, 0.72)",
            "background": "#0D0E12",
        }
    )
    fonts: dict[str, str] = Field(
        default_factory=lambda: {
            "display": "Liberation Sans",
            "body": "Liberation Sans",
            "italic_accent": "Liberation Serif",
        }
    )
    color_grade: ColorGrade | None = None
    caption_style: dict[str, Any] = Field(default_factory=dict)
    transitions: dict[str, Any] = Field(default_factory=dict)
    sfx_cues: list[dict[str, Any]] = Field(default_factory=list)
    render_mode: Literal["ffmpeg", "unified"] = "ffmpeg"
    caption_preset: str | None = None
    seed: int = 42


class AudioMaster(BaseModel):
    target_lufs: float = -14.0
    true_peak_db: float = -1.5
    music_ducking: dict[str, Any] = Field(
        default_factory=lambda: {
            "enabled": True,
            "threshold": 0.03,
            "ratio": 6.0,
            "reduction_db": -13.0,
            "attack_ms": 25,
            "release_ms": 280,
        }
    )


class MediaAsset(BaseModel):
    asset_id: str
    role: Literal["primary", "broll", "music", "sfx", "image"] = "primary"
    path: str
    mode: Literal["reference", "copy"] = "reference"
    sha256: str
    duration_ms: int = Field(ge=0)
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    is_vfr: bool = False
    rotation: int = 0
    has_audio: bool = False
    sample_rate: int | None = None
    channels: int | None = None
    matte_path: str | None = None
    transcript_path: str | None = None
    license: str | None = None


class Transform(BaseModel):
    x: float = 0.5
    y: float = 0.5
    scale: float = Field(default=1.0, ge=0.05, le=8.0)
    rotation_deg: float = 0.0
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)


class ColorGrade(BaseModel):
    preset: str = "neutral"
    brightness: float = Field(default=0.0, ge=-1.0, le=1.0)
    contrast: float = Field(default=1.0, ge=0.0, le=3.0)
    saturation: float = Field(default=1.0, ge=0.0, le=3.0)
    grain: float = Field(default=0.0, ge=0.0, le=1.0)
    vignette: float = Field(default=0.0, ge=0.0, le=1.0)
    lut_path: str | None = None


class VideoClip(BaseModel):
    clip_id: str
    asset_id: str
    tl_start_ms: int = Field(ge=0)
    tl_end_ms: int = Field(gt=0)
    src_in_ms: int = Field(ge=0)
    src_out_ms: int = Field(gt=0)
    speed: float = Field(default=1.0, ge=0.25, le=4.0)
    preserve_pitch: bool = True
    layer_mode: str = "normal"
    transform: Transform = Field(default_factory=Transform)
    camera_keyframes: list[dict[str, Any]] = Field(default_factory=list)
    color_grade: ColorGrade = Field(default_factory=ColorGrade)
    fade_in_ms: int = Field(default=0, ge=0)
    fade_out_ms: int = Field(default=0, ge=0)
    audio_fade_ms: int = Field(default=15, ge=0)


class CaptionWord(BaseModel):
    word_id: str
    text: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    accent: bool = False


class CaptionClip(BaseModel):
    clip_id: str
    tl_start_ms: int = Field(ge=0)
    tl_end_ms: int = Field(gt=0)
    position: dict[str, float] = Field(default_factory=lambda: {"x": 0.5, "y": 0.78})
    text: str | None = None
    words: list[CaptionWord] = Field(default_factory=list)

    def resolved_text(self) -> str:
        if self.text:
            return self.text
        return " ".join(w.text for w in self.words).strip()


class AudioClip(BaseModel):
    clip_id: str
    asset_id: str
    tl_start_ms: int = Field(ge=0)
    tl_end_ms: int = Field(gt=0)
    src_in_ms: int = Field(ge=0)
    src_out_ms: int = Field(gt=0)
    gain_db: float = 0.0
    fade_in_ms: int = Field(default=0, ge=0)
    fade_out_ms: int = Field(default=0, ge=0)


class Track(BaseModel):
    track_id: str
    type: Literal["video", "audio", "captions", "graphics"]
    role: str | None = None
    z_index: int = 10
    muted: bool = False
    locked: bool = False
    preset_id: str | None = None
    render_behind_subject: bool = False
    clips: list[dict[str, Any]] = Field(default_factory=list)


class Timeline(BaseModel):
    schema_version: str = "1.0"
    project_id: str
    name: str
    created_at: str
    updated_at: str
    revision: int = 0
    canvas: Canvas = Field(default_factory=Canvas)
    style: StyleConfig = Field(default_factory=StyleConfig)
    audio_master: AudioMaster = Field(default_factory=AudioMaster)
    assets: list[MediaAsset] = Field(default_factory=list)
    tracks: list[Track] = Field(default_factory=list)

    def duration_ms(self) -> int:
        end = 0
        for trk in self.tracks:
            for clip in trk.clips:
                end = max(end, int(clip.get("tl_end_ms", 0)))
        return end

    def asset_map(self) -> dict[str, MediaAsset]:
        return {a.asset_id: a for a in self.assets}

    def get_track(self, track_type: str) -> Track | None:
        for trk in self.tracks:
            if trk.type == track_type:
                return trk
        return None


def validate_timeline_invariants(tl: Timeline) -> None:
    """Enforce semantic invariants from TIMELINE_SCHEMA.md before persisting."""
    assets = tl.asset_map()

    for asset in tl.assets:
        if asset.mode == "copy":
            validate_safe_rel_path(asset.path, "asset.path")
        validate_safe_rel_path(asset.matte_path, "asset.matte_path")
        validate_safe_rel_path(asset.transcript_path, "asset.transcript_path")

    for trk in tl.tracks:
        if trk.type == "video":
            parsed = [VideoClip.model_validate(c) for c in trk.clips]
            parsed.sort(key=lambda c: (c.tl_start_ms, c.tl_end_ms))
            prev_end = -1
            for c in parsed:
                if c.tl_end_ms <= c.tl_start_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Clip {c.clip_id}: tl_end_ms ({c.tl_end_ms}) must be > tl_start_ms ({c.tl_start_ms}).",
                    )
                if c.src_out_ms <= c.src_in_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Clip {c.clip_id}: src_out_ms ({c.src_out_ms}) must be > src_in_ms ({c.src_in_ms}).",
                    )
                asset = assets.get(c.asset_id)
                if asset is None:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Clip {c.clip_id} references unknown asset_id '{c.asset_id}'.",
                    )
                if c.src_out_ms > asset.duration_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Clip {c.clip_id}: src_out_ms ({c.src_out_ms}) exceeds asset duration_ms ({asset.duration_ms}).",
                        hint="Use klippo_media_probe to inspect actual asset duration.",
                    )
                expected_tl = (c.src_out_ms - c.src_in_ms) / c.speed
                if abs((c.tl_end_ms - c.tl_start_ms) - expected_tl) > 2.5:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Clip {c.clip_id}: timeline duration {c.tl_end_ms - c.tl_start_ms}ms "
                        f"does not match source duration/speed {expected_tl:.1f}ms.",
                    )
                if c.color_grade.lut_path:
                    validate_safe_rel_path(c.color_grade.lut_path, "color_grade.lut_path")
                if prev_end > c.tl_start_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Overlapping video clips on track {trk.track_id}: "
                        f"previous ends at {prev_end}ms, {c.clip_id} starts at {c.tl_start_ms}ms.",
                    )
                prev_end = c.tl_end_ms
        elif trk.type == "captions":
            for raw in trk.clips:
                cap = CaptionClip.model_validate(raw)
                if cap.tl_end_ms <= cap.tl_start_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Caption {cap.clip_id}: tl_end_ms must be > tl_start_ms.",
                    )
                prev_w = -1
                for w in cap.words:
                    if w.start_ms < prev_w or w.end_ms < w.start_ms:
                        raise KlippoError(
                            "VALIDATION_ERROR",
                            f"Caption {cap.clip_id}: words must be non-decreasing in timestamp order.",
                        )
                    prev_w = w.start_ms
        elif trk.type == "audio":
            for raw in trk.clips:
                aud = AudioClip.model_validate(raw)
                if aud.tl_end_ms <= aud.tl_start_ms or aud.src_out_ms <= aud.src_in_ms:
                    raise KlippoError("VALIDATION_ERROR", f"Audio clip {aud.clip_id} has invalid range.")
                asset = assets.get(aud.asset_id)
                if asset is None:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Audio clip {aud.clip_id} references unknown asset_id '{aud.asset_id}'.",
                    )
                if aud.src_out_ms > asset.duration_ms:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Audio clip {aud.clip_id}: src_out_ms exceeds asset duration_ms.",
                    )
        elif trk.type == "graphics":
            for raw in trk.clips:
                if not isinstance(raw, dict):
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Graphics track {trk.track_id} contains non-dict clip entry.",
                    )
                cid = str(raw.get("clip_id") or "gfx")
                try:
                    tl_start = int(raw.get("tl_start_ms", 0))
                    tl_end = int(raw.get("tl_end_ms", 0))
                except (TypeError, ValueError) as exc:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Graphics clip {cid}: tl_start_ms/tl_end_ms must be integers.",
                    ) from exc
                if tl_start < 0 or tl_end <= tl_start:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Graphics clip {cid}: requires tl_end_ms ({tl_end}) > tl_start_ms ({tl_start}) >= 0.",
                    )
                raw_ov = raw.get("overlay_path") or raw.get("path")
                if raw_ov is not None:
                    ov_str = str(raw_ov)
                    validate_safe_rel_path(ov_str, "graphics.overlay_path")

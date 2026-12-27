"""Unified Scene Graph compiler, camera rig evaluator, and streaming renderer.

Composites multi-plane animated environments, optional real video + pixel-locked
subject matte, behind-subject typography, all 8 declarative ``SceneBeat``
archetypes, HTML/CSS/SVG kinetic captions, film grain, and velocity-gated
directional motion blur inside ONE persistent headless Chromium page piped
directly into FFmpeg ``image2pipe`` stdin (zero loose PNG files on disk).

Apache-2.0 clean-room implementation. Zero external network fetches.
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from klippo.audio import build_ducked_mix_filter
from klippo.beats import BeatPlan, SceneBeat, default_safe_zone
from klippo.depth import depth_available
from klippo.envelope import KlippoError, ensure_within
from klippo.graphics import (
    _build_font_face_css,
    _find_chromium_executable,
    load_motion_runtime_js,
)
from klippo.media import probe_media
from klippo.models import AudioClip, CaptionClip, MediaAsset, Timeline, VideoClip
from klippo.motion import anticipate_snap, spring_value
from klippo.project import load_timeline
from klippo.render import (
    _atempo_chain,
    _canvas_dimensions,
    _measure_two_pass_loudnorm,
    _resolve_asset_path,
    get_ffmpeg_capabilities,
)
from klippo.styles import get_style

SCENE_RUNTIME_HTML = Path(__file__).parent / "scene_runtime.html"

VALID_CAPTION_PRESETS: tuple[str, ...] = (
    "editorial_pill",
    "serif_contrast",
    "kinetic_bold",
    "minimal_glass",
)

VALID_ENVIRONMENTS: tuple[str, ...] = (
    "dark_studio",
    "paper_drafting",
    "editorial_archival",
    "zine_halftone",
)

_STYLE_ENVIRONMENT_MAP: dict[str, str] = {
    "klippo-paper-board": "paper_drafting",
    "klippo-editorial-cutout": "editorial_archival",
    "klippo-zine-frame": "zine_halftone",
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _infer_aspect_ratio(width: int, height: int) -> str:
    ratio = width / max(1.0, float(height))
    if abs(ratio - 1.0) <= 0.12:
        return "1:1"
    if ratio > 1.2:
        return "16:9"
    return "9:16"


def _resolve_environment(style_id: str, explicit_env: str | None = None) -> str:
    if explicit_env and explicit_env in VALID_ENVIRONMENTS:
        return explicit_env
    return _STYLE_ENVIRONMENT_MAP.get(style_id, "dark_studio")


def _resolve_caption_preset(
    explicit: str | None,
    tl_preset: str | None,
    style_preset: str | None,
) -> str:
    for cand in (explicit, tl_preset, style_preset):
        if cand and str(cand) in VALID_CAPTION_PRESETS:
            return str(cand)
    return "editorial_pill"


def _eval_raw_camera_pose(
    keyframes: list[dict[str, Any]],
    t_sec: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float, float]:
    """Evaluate raw ``(scale, tx, ty, rot_deg, flash_boost)`` at ``t_sec``."""
    scale = 1.0
    tx = 0.0
    ty = 0.0
    rot_deg = 0.0
    flash_boost = 0.0

    w = max(1.0, float(width))
    h = max(1.0, float(height))
    t = float(t_sec)

    for kf in keyframes or ():
        if not isinstance(kf, dict):
            continue
        move = str(kf.get("move") or kf.get("type") or "").lower().strip()
        at_s = max(0.0, float(kf.get("at_ms", 0)) / 1000.0)
        dur_s = max(0.08, float(kf.get("duration_ms", 450)) / 1000.0)
        local_t = t - at_s
        seed = int(kf.get("seed", 42))

        fx = _clamp(kf.get("focus_x", 0.5), 0.1, 0.9)
        fy = _clamp(kf.get("focus_y", 0.5), 0.1, 0.9)

        if move == "zoom_out":
            z0 = _clamp(kf.get("from_scale", 1.18), 1.0, 2.5)
            z1 = _clamp(kf.get("to_scale", 1.0), 1.0, 2.5)
            p = spring_value(max(0.0, local_t), preset="editorial") if local_t > 0.0 else 0.0
            cur_z = z0 + (z1 - z0) * p
            scale *= cur_z
            tx += (0.5 - fx) * w * (cur_z - 1.0) * 0.5
            ty += (0.5 - fy) * h * (cur_z - 1.0) * 0.5

        elif move == "punch_in":
            z0 = _clamp(kf.get("from_scale", 1.0), 1.0, 2.5)
            z1 = _clamp(kf.get("to_scale", 1.16), 1.0, 2.5)
            if local_t > 0.0:
                snap = anticipate_snap(
                    local_t,
                    delay=0.0,
                    dip_duration=min(0.08, dur_s * 0.2),
                    dip_amount=0.06,
                    preset="snappy",
                )
                p = snap["value"]
                cur_z = max(0.95, z0 + (z1 - z0) * p)
                flash_boost = max(flash_boost, 0.22)
            else:
                cur_z = z0
            scale *= cur_z
            tx += (0.5 - fx) * w * (cur_z - 1.0) * 0.65
            ty += (0.5 - fy) * h * (cur_z - 1.0) * 0.65

        elif move == "head_lock":
            z_val = _clamp(kf.get("scale", 1.14), 1.02, 2.2)
            hx = _clamp(kf.get("head_x", 0.5), 0.15, 0.85)
            hy = _clamp(kf.get("head_y", 0.34), 0.15, 0.75)
            scale *= z_val
            tx += (0.5 - hx) * w * (z_val - 1.0) * 0.85
            ty += (0.5 - hy) * h * (z_val - 1.0) * 0.85

        elif move == "shake":
            amp_px = _clamp(kf.get("amplitude", 14.0), 1.0, 48.0)
            z_val = _clamp(kf.get("scale", 1.08), 1.04, 1.6)
            scale *= z_val
            if 0.0 <= local_t <= dur_s:
                decay = math.exp(-local_t * 7.5)
                tx += math.sin(local_t * 58.0 + seed) * amp_px * decay
                ty += math.cos(local_t * 67.0 + seed * 1.7) * amp_px * decay
                rot_deg += math.sin(local_t * 49.0 + seed * 0.5) * 1.35 * decay
                flash_boost = max(flash_boost, 0.14 * decay)

        elif move == "whip":
            direction = str(kf.get("direction", "left")).lower()
            z_val = _clamp(kf.get("scale", 1.18), 1.08, 1.8)
            whip_amp = float(kf.get("distance_px", w * 0.24))
            scale *= z_val
            if 0.0 <= local_t <= dur_s + 0.6:
                p = spring_value(local_t, from_val=0.0, to_val=1.0, preset="whip")
                rem = 1.0 - p
                # Directional whip snaps sharply into center with brief overshoot
                if direction == "right":
                    tx -= rem * whip_amp
                    rot_deg -= rem * 1.4
                elif direction == "up":
                    ty += rem * (whip_amp * (h / w) * 0.65)
                elif direction == "down":
                    ty -= rem * (whip_amp * (h / w) * 0.65)
                else:  # left
                    tx += rem * whip_amp
                    rot_deg += rem * 1.4
                flash_boost = max(flash_boost, 0.32)

        elif move == "glide":
            z_val = _clamp(kf.get("scale", 1.12), 1.02, 1.8)
            from_x = _clamp(kf.get("from_x", 0.44), 0.1, 0.9)
            to_x = _clamp(kf.get("to_x", 0.56), 0.1, 0.9)
            from_y = _clamp(kf.get("from_y", 0.5), 0.1, 0.9)
            to_y = _clamp(kf.get("to_y", 0.5), 0.1, 0.9)
            p = spring_value(max(0.0, local_t), from_val=0.0, to_val=1.0, preset="gentle") if local_t > 0.0 else 0.0
            cur_x = from_x + (to_x - from_x) * p
            cur_y = from_y + (to_y - from_y) * p
            scale *= z_val
            tx += (0.5 - cur_x) * w * (z_val - 1.0) * 1.2
            ty += (0.5 - cur_y) * h * (z_val - 1.0) * 1.2

    return (_clamp(scale, 0.85, 2.5), tx, ty, rot_deg, flash_boost)


def evaluate_camera_rig(
    keyframes: list[dict[str, Any]],
    t_sec: float,
    fps: float,
    width: int,
    height: int,
) -> dict[str, float]:
    """Evaluate deterministic camera state + finite-difference velocity at ``t_sec``.

    Returns dict with keys:
    ``scale``, ``tx``, ``ty``, ``rot_deg``, ``vx``, ``vy``, ``v_scale``,
    ``speed_px_s``, ``blur_x``, ``blur_y``, ``flash_opacity``,
    ``vignette_shift_x``, ``vignette_shift_y``.
    """
    fps_f = max(1.0, float(fps))
    dt = max(1e-4, 0.5 / fps_f)

    scale, tx, ty, rot_deg, flash_boost = _eval_raw_camera_pose(keyframes, t_sec, width, height)
    s_prev, tx_prev, ty_prev, _, _ = _eval_raw_camera_pose(keyframes, t_sec - dt, width, height)
    s_next, tx_next, ty_next, _, _ = _eval_raw_camera_pose(keyframes, t_sec + dt, width, height)

    vx = (tx_next - tx_prev) / (2.0 * dt)
    vy = (ty_next - ty_prev) / (2.0 * dt)
    v_scale = (s_next - s_prev) / (2.0 * dt)
    speed_px_s = math.hypot(vx, vy)

    # 180-degree shutter approximation driving directional motion blur
    shutter_angle = 0.45
    raw_bx = abs(vx) / fps_f * shutter_angle
    raw_by = abs(vy) / fps_f * shutter_angle
    iso = min(3.5, abs(v_scale) * 1.4) if abs(v_scale) >= 0.45 else 0.0

    blur_threshold = 0.6
    bx_cand = raw_bx + iso
    by_cand = raw_by + iso
    blur_x = _clamp(bx_cand, 0.0, 18.0) if bx_cand >= blur_threshold else 0.0
    blur_y = _clamp(by_cand, 0.0, 18.0) if by_cand >= blur_threshold else 0.0

    flash_intensity = min(1.0, (speed_px_s / 1800.0) + abs(v_scale) * 0.5)
    flash_opacity = _clamp(flash_boost * flash_intensity, 0.0, 0.35)

    vignette_shift_x = _clamp(-vx / 2400.0, -1.0, 1.0)
    vignette_shift_y = _clamp(-vy / 2400.0, -1.0, 1.0)

    return {
        "scale": round(scale, 5),
        "tx": round(tx, 3),
        "ty": round(ty, 3),
        "rot_deg": round(rot_deg, 4),
        "vx": round(vx, 3),
        "vy": round(vy, 3),
        "v_scale": round(v_scale, 5),
        "speed_px_s": round(speed_px_s, 3),
        "blur_x": round(blur_x, 3),
        "blur_y": round(blur_y, 3),
        "flash_opacity": round(flash_opacity, 4),
        "vignette_shift_x": round(vignette_shift_x, 4),
        "vignette_shift_y": round(vignette_shift_y, 4),
    }


def _normalize_beats(beat_plan: BeatPlan | dict[str, Any] | list[Any] | None) -> list[dict[str, Any]]:
    if beat_plan is None:
        return []
    if isinstance(beat_plan, BeatPlan):
        return [b.model_dump() for b in beat_plan.beats]
    if isinstance(beat_plan, dict):
        raw_beats = beat_plan.get("beats", [])
    elif isinstance(beat_plan, list):
        raw_beats = beat_plan
    else:
        return []

    out: list[dict[str, Any]] = []
    for item in raw_beats:
        if isinstance(item, SceneBeat):
            out.append(item.model_dump())
        elif isinstance(item, dict):
            out.append(dict(item))
    out.sort(key=lambda b: (int(b.get("start_ms", 0)), int(b.get("end_ms", 0))))
    return out


def build_scene_spec(
    tl: Timeline,
    project_dir: str | Path,
    *,
    width: int,
    height: int,
    fps: float,
    beat_plan: BeatPlan | dict[str, Any] | list[Any] | None = None,
    caption_preset: str | None = None,
    style_id: str | None = None,
    environment: str | None = None,
) -> dict[str, Any]:
    """Compile a Klippo ``Timeline`` into one self-contained scene-graph JSON spec."""
    pdir = Path(project_dir).expanduser().resolve()
    resolved_style_id = style_id or tl.style.style_id or "klippo-depth-card"
    try:
        style_dict = get_style(resolved_style_id)
    except KlippoError:
        style_dict = get_style("klippo-depth-card")
        resolved_style_id = style_dict["id"]

    resolved_caption_preset = _resolve_caption_preset(
        caption_preset,
        getattr(tl.style, "caption_preset", None),
        style_dict.get("caption_preset"),
    )
    aspect_ratio = _infer_aspect_ratio(int(width), int(height))
    safe_zone_obj = default_safe_zone(aspect_ratio)
    if isinstance(beat_plan, BeatPlan):
        safe_zone_dict = beat_plan.safe_zone.model_dump()
    elif isinstance(beat_plan, dict) and isinstance(beat_plan.get("safe_zone"), dict):
        safe_zone_dict = dict(beat_plan["safe_zone"])
    else:
        safe_zone_dict = safe_zone_obj.model_dump()

    resolved_env = _resolve_environment(resolved_style_id, environment)

    # Collect video clips & camera keyframes
    assets = tl.asset_map()
    video_clips_out: list[dict[str, Any]] = []
    camera_keyframes: list[dict[str, Any]] = []
    has_real_video = False
    has_matte = False

    vtrk = tl.get_track("video")
    if vtrk and vtrk.clips:
        for raw in sorted(vtrk.clips, key=lambda c: int(c.get("tl_start_ms", 0))):
            vc = VideoClip.model_validate(raw)
            asset = assets.get(vc.asset_id)
            ap_str: str | None = None
            mp_str: str | None = None
            if asset is not None:
                try:
                    ap = _resolve_asset_path(pdir, asset)
                    if ap.is_file():
                        ap_str = str(ap)
                        has_real_video = True
                except KlippoError:
                    ap_str = None
                if asset.matte_path:
                    try:
                        mp = ensure_within(pdir, asset.matte_path)
                        if mp.is_file():
                            mp_str = str(mp)
                            has_matte = True
                    except KlippoError:
                        mp_str = None
            video_clips_out.append({
                "clip_id": vc.clip_id,
                "asset_id": vc.asset_id,
                "tl_start_ms": vc.tl_start_ms,
                "tl_end_ms": vc.tl_end_ms,
                "src_in_ms": vc.src_in_ms,
                "src_out_ms": vc.src_out_ms,
                "speed": vc.speed,
                "path": ap_str,
                "matte_path": mp_str,
            })
            # Offset clip camera keyframes into timeline coordinates
            for kf in vc.camera_keyframes:
                if isinstance(kf, dict):
                    kf_copy = dict(kf)
                    kf_copy["at_ms"] = int(kf_copy.get("at_ms", 0)) + int(vc.tl_start_ms)
                    camera_keyframes.append(kf_copy)

    # Collect captions with word-level timestamps & accent flags
    captions_out: list[dict[str, Any]] = []
    for ctrk in tl.tracks:
        if ctrk.type != "captions" or ctrk.muted or not ctrk.clips:
            continue
        for raw in ctrk.clips:
            cap = CaptionClip.model_validate(raw)
            words = [
                {
                    "word_id": w.word_id,
                    "text": w.text,
                    "start_ms": int(w.start_ms),
                    "end_ms": int(w.end_ms),
                    "accent": bool(w.accent),
                }
                for w in cap.words
            ]
            captions_out.append({
                "clip_id": cap.clip_id,
                "tl_start_ms": int(cap.tl_start_ms),
                "tl_end_ms": int(cap.tl_end_ms),
                "text": cap.resolved_text(),
                "position": dict(cap.position),
                "words": words,
            })
    captions_out.sort(key=lambda c: (c["tl_start_ms"], c["tl_end_ms"]))

    beats_out = _normalize_beats(beat_plan)

    # Synthesize subtle camera hints from beats if timeline has no explicit keyframes
    if not camera_keyframes and beats_out:
        for b in beats_out:
            hint = b.get("camera_hint")
            if isinstance(hint, dict) and hint.get("move"):
                camera_keyframes.append({
                    "move": str(hint["move"]),
                    "at_ms": int(hint.get("at_ms", b.get("start_ms", 0))),
                    "duration_ms": int(hint.get("duration_ms", 500)),
                    "to_scale": float(hint.get("to_scale", 1.08)),
                    "scale": float(hint.get("scale", hint.get("to_scale", 1.12))),
                })

    tl_dur_ms = int(tl.duration_ms())
    beats_dur_ms = max((int(b.get("end_ms", 0)) for b in beats_out), default=0)
    caps_dur_ms = max((int(c["tl_end_ms"]) for c in captions_out), default=0)
    duration_ms = max(tl_dur_ms, beats_dur_ms, caps_dur_ms, 1000)

    depth_status = depth_available()
    color_grade = (
        tl.style.color_grade.model_dump()
        if tl.style.color_grade is not None
        else dict(style_dict.get("color_grade", {}))
    )

    palette = dict(style_dict.get("palette", {}))
    if tl.style.palette:
        palette.update(tl.style.palette)

    fonts = dict(style_dict.get("fonts", {}))
    if tl.style.fonts:
        fonts.update(tl.style.fonts)

    return {
        "schema_version": "2.0",
        "project_id": tl.project_id,
        "name": tl.name,
        "width": int(width),
        "height": int(height),
        "fps": float(fps),
        "aspect_ratio": aspect_ratio,
        "duration_ms": duration_ms,
        "style_id": resolved_style_id,
        "environment": resolved_env,
        "caption_preset": resolved_caption_preset,
        "palette": palette,
        "fonts": fonts,
        "motion": dict(style_dict.get("motion", {})),
        "color_grade": color_grade,
        "safe_zone": safe_zone_dict,
        "seed": int(tl.style.seed),
        "depth_ready": bool(depth_status.get("ready", False)),
        "has_real_video": has_real_video,
        "has_matte": has_matte,
        "video_clips": video_clips_out,
        "camera_keyframes": camera_keyframes,
        "captions": captions_out,
        "beats": beats_out,
    }


def _iter_mjpeg_frames(proc: subprocess.Popen[bytes]):
    """Yield individual JPEG byte payloads from an FFmpeg image2pipe stdout stream."""
    assert proc.stdout is not None
    buf = bytearray()
    soi = b"\xff\xd8"
    eoi = b"\xff\xd9"
    while True:
        chunk = proc.stdout.read(65536)
        if not chunk:
            break
        buf.extend(chunk)
        while True:
            start = buf.find(soi)
            if start < 0:
                if len(buf) > 2:
                    del buf[:-2]
                break
            end = buf.find(eoi, start + 2)
            if end < 0:
                if start > 0:
                    del buf[:start]
                break
            yield bytes(buf[start : end + 2])
            del buf[: end + 2]


def _start_video_decoder(
    video_path: str,
    *,
    width: int,
    height: int,
    fps: float,
    src_in_s: float = 0.0,
    src_out_s: float | None = None,
    speed: float = 1.0,
    grayscale: bool = False,
) -> subprocess.Popen[bytes] | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not Path(video_path).is_file():
        return None
    vf_parts = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase",
        f"crop={width}:{height}",
        f"fps={fps:.4f}",
    ]
    if abs(speed - 1.0) > 1e-3:
        vf_parts.insert(0, f"setpts=(PTS-STARTPTS)/{speed:.4f}")
    if grayscale:
        vf_parts.append("format=gray")

    cmd: list[str] = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    if src_in_s > 0.0:
        cmd.extend(["-ss", f"{src_in_s:.3f}"])
    if src_out_s is not None and src_out_s > src_in_s:
        cmd.extend(["-to", f"{src_out_s:.3f}"])
    cmd.extend([
        "-i", video_path,
        "-vf", ",".join(vf_parts),
        "-f", "image2pipe",
        "-c:v", "mjpeg",
        "-q:v", "4",
        "-",
    ])
    return subprocess.Popen(cmd, shell=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def _prepare_audio_mix(
    ffmpeg: str,
    pdir: Path,
    tl: Timeline | None,
    scene_spec: dict[str, Any],
    duration_s: float,
    profile: str,
    target_lufs: float,
    warnings: list[str],
) -> Path | None:
    """Build a standalone mixed + loudnorm WAV from timeline/spec audio tracks."""
    input_files: list[Path] = []
    file_index: dict[str, int] = {}
    audio_filter_parts: list[str] = []
    voice_labels: list[str] = []
    extra_input_flags: list[tuple[list[str], Path]] = []

    music_clips: list[tuple[int, float]] = []
    sfx_events: list[tuple[int, int, float]] = []

    def _add_input(path: Path) -> int:
        key = str(path)
        if key not in file_index:
            file_index[key] = len(input_files)
            input_files.append(path)
        return file_index[key]

    if tl is not None:
        assets = tl.asset_map()
        vtrk = tl.get_track("video")
        if vtrk and vtrk.clips:
            vclips = [VideoClip.model_validate(c) for c in sorted(vtrk.clips, key=lambda x: int(x["tl_start_ms"]))]
            any_v_audio = any(
                (assets.get(c.asset_id) is not None and assets[c.asset_id].has_audio)
                for c in vclips
            )
            if any_v_audio:
                for i, c in enumerate(vclips):
                    asset = assets.get(c.asset_id)
                    dur_c = max(0.02, (c.src_out_ms - c.src_in_ms) / (1000.0 * c.speed))
                    a_lbl = f"[va{i}]"
                    if asset is not None and asset.has_audio:
                        try:
                            ap = _resolve_asset_path(pdir, asset)
                            idx = _add_input(ap)
                            in_s = c.src_in_ms / 1000.0
                            out_s = c.src_out_ms / 1000.0
                            chain = [
                                f"atrim=start={in_s:.3f}:end={out_s:.3f}",
                                "asetpts=PTS-STARTPTS",
                            ]
                            chain.extend(_atempo_chain(c.speed))
                            chain.append("aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo")
                            audio_filter_parts.append(f"[{idx}:a]{','.join(chain)}{a_lbl}")
                        except KlippoError:
                            audio_filter_parts.append(
                                f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_c:.3f}{a_lbl}"
                            )
                    else:
                        audio_filter_parts.append(
                            f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_c:.3f}{a_lbl}"
                        )
                    voice_labels.append(a_lbl)

        for atrk in tl.tracks:
            if atrk.type != "audio" or atrk.muted or not atrk.clips:
                continue
            trk_role = (atrk.role or "").lower().strip()
            for raw in atrk.clips:
                aclip = AudioClip.model_validate(raw)
                asset = assets.get(aclip.asset_id)
                if asset is None:
                    continue
                try:
                    ap = _resolve_asset_path(pdir, asset)
                except KlippoError:
                    continue
                if not ap.is_file():
                    continue
                idx = _add_input(ap)
                if trk_role == "sfx" or asset.role == "sfx":
                    sfx_events.append((idx, int(aclip.tl_start_ms), float(aclip.gain_db)))
                else:
                    music_clips.append((idx, float(aclip.gain_db)))

    # Also support optional explicit sfx_events embedded in scene_spec
    for ev in scene_spec.get("sfx_events") or ():
        if not isinstance(ev, dict):
            continue
        p_raw = ev.get("path")
        if not p_raw:
            continue
        p_path = Path(str(p_raw))
        if not p_path.is_absolute():
            p_path = pdir / p_path
        if p_path.is_file():
            idx = _add_input(p_path)
            sfx_events.append((idx, int(ev.get("start_ms", 0)), float(ev.get("gain_db", -9.0))))

    if not voice_labels and not music_clips and not sfx_events:
        return None

    if voice_labels:
        if len(voice_labels) == 1:
            audio_filter_parts.append(f"{voice_labels[0]}anull[acat]")
        else:
            audio_filter_parts.append(f"{''.join(voice_labels)}concat=n={len(voice_labels)}:v=0:a=1[acat]")
    else:
        audio_filter_parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={duration_s:.3f}[acat]")

    a_out_label = "[acat]"
    if music_clips or sfx_events:
        music_idx = music_clips[0][0] if music_clips else None
        music_gain = music_clips[0][1] if music_clips else -10.0
        duck_cfg = (
            tl.audio_master.music_ducking
            if (tl is not None and isinstance(tl.audio_master.music_ducking, dict))
            else {}
        )
        mix_parts, mixed_lbl = build_ducked_mix_filter(
            "[acat]",
            music_idx,
            music_gain_db=music_gain,
            threshold=float(duck_cfg.get("threshold", 0.03)),
            ratio=float(duck_cfg.get("ratio", 6.0)),
            attack_ms=int(duck_cfg.get("attack_ms", 25)),
            release_ms=int(duck_cfg.get("release_ms", 280)),
            sfx_events=sfx_events,
            duration_s=max(0.2, duration_s),
        )
        audio_filter_parts.extend(mix_parts)
        a_out_label = mixed_lbl

    caps = get_ffmpeg_capabilities()
    if caps["filters"].get("loudnorm"):
        tp = float(tl.audio_master.true_peak_db) if tl is not None else -1.5
        if profile == "final":
            stats = _measure_two_pass_loudnorm(
                ffmpeg,
                pdir,
                input_files,
                extra_input_flags,
                audio_filter_parts,
                a_out_label,
                target_lufs,
                tp,
            )
            if stats is not None:
                audio_filter_parts.append(
                    f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11:"
                    f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                    f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                    f"offset={stats['target_offset']}:linear=true[aout]"
                )
            else:
                warnings.append("2-pass loudnorm measurement unavailable; using 1-pass loudnorm.")
                audio_filter_parts.append(f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11[aout]")
        else:
            audio_filter_parts.append(f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11[aout]")
        a_out_label = "[aout]"

    fd, wav_name = tempfile.mkstemp(prefix=".klippo_sg_audio_", suffix=".wav", dir=str(pdir))
    os.close(fd)
    wav_path = Path(wav_name)

    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for ap in input_files:
        cmd.extend(["-i", str(ap)])
    cmd.extend([
        "-filter_complex", ";".join(audio_filter_parts),
        "-map", a_out_label,
        "-ar", "48000",
        "-ac", "2",
        "-t", f"{duration_s:.3f}",
        str(wav_path),
    ])
    proc = subprocess.run(cmd, shell=False, cwd=str(pdir), capture_output=True, text=True, timeout=180, check=False)
    if proc.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size == 0:
        warnings.append(f"Audio mix skipped: {proc.stderr.strip()}")
        try:
            if wav_path.exists():
                wav_path.unlink()
        except OSError:
            pass
        return None
    return wav_path


def render_scene_graph(
    project_dir: str | Path,
    *,
    output_path: str | Path | None = None,
    profile: str = "final",
    target_lufs: float = -14.0,
    frame_format: str = "jpeg",
    scene_spec: dict[str, Any] | None = None,
    on_progress: Callable[[int, int, float], None] | None = None,
) -> dict[str, Any]:
    """Render the Unified Scene Graph directly from Chromium into FFmpeg stdin.

    Zero loose ``frame_*.png`` files are written to disk.
    """
    if profile not in ("draft", "final"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid profile '{profile}'. Use 'draft' or 'final'.")
    if frame_format not in ("jpeg", "png"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid frame_format '{frame_format}'. Use 'jpeg' or 'png'.")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")

    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "Playwright is not installed in this Python environment.",
            recoverable=True,
            hint="Install optional motion extra: uv sync --extra motion",
        ) from exc

    if not SCENE_RUNTIME_HTML.is_file():
        raise KlippoError("NOT_FOUND", f"Scene runtime HTML not found at '{SCENE_RUNTIME_HTML}'.")

    pdir = Path(project_dir).expanduser().resolve()
    pdir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    tl: Timeline | None = None
    tl_file = pdir / "timeline.json"
    if tl_file.is_file():
        tl = load_timeline(pdir)

    if scene_spec is None:
        if tl is None:
            raise KlippoError("NOT_FOUND", f"No timeline.json found in '{pdir}' and no scene_spec provided.")
        out_w, out_h = _canvas_dimensions(tl, profile)
        fps = float(tl.canvas.fps)
        spec = build_scene_spec(tl, pdir, width=out_w, height=out_h, fps=fps)
    else:
        spec = dict(scene_spec)
        if profile == "draft" and int(spec.get("width", 1080)) > 720 and "force_size" not in spec:
            w0 = int(spec["width"])
            h0 = int(spec["height"])
            scale_d = 540.0 / float(min(w0, h0))
            out_w = max(2, int(round(w0 * scale_d / 2.0)) * 2)
            out_h = max(2, int(round(h0 * scale_d / 2.0)) * 2)
            spec["width"] = out_w
            spec["height"] = out_h
        else:
            out_w = int(spec.get("width", 1080))
            out_h = int(spec.get("height", 1920))
        fps = float(spec.get("fps", 30.0))

    duration_ms = max(100, int(spec.get("duration_ms", 2000)))
    duration_s = duration_ms / 1000.0
    total_frames = max(1, int(round(duration_s * fps)))

    if output_path:
        dest = Path(output_path).expanduser().resolve()
    else:
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(spec.get("name", "render"))).strip("_") or "render"
        dest = pdir / "renders" / f"{safe_name}_unified_{profile}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Prepare audio track (reusing render.py ducking + loudnorm)
    mixed_wav: Path | None = _prepare_audio_mix(
        ffmpeg, pdir, tl, spec, duration_s, profile, target_lufs, warnings
    )

    # Optional real video / matte frame decoder (first clip for unified pipe)
    vid_proc: subprocess.Popen[bytes] | None = None
    matte_proc: subprocess.Popen[bytes] | None = None
    vid_iter = None
    matte_iter = None
    vclips_meta = spec.get("video_clips") or []
    if spec.get("use_real_video") and vclips_meta:
        first_vc = vclips_meta[0]
        if first_vc.get("path"):
            vid_proc = _start_video_decoder(
                str(first_vc["path"]),
                width=out_w,
                height=out_h,
                fps=fps,
                src_in_s=float(first_vc.get("src_in_ms", 0)) / 1000.0,
                src_out_s=float(first_vc.get("src_out_ms", duration_ms)) / 1000.0,
                speed=float(first_vc.get("speed", 1.0)),
                grayscale=False,
            )
            if vid_proc is not None:
                vid_iter = _iter_mjpeg_frames(vid_proc)
        if first_vc.get("matte_path"):
            matte_proc = _start_video_decoder(
                str(first_vc["matte_path"]),
                width=out_w,
                height=out_h,
                fps=fps,
                src_in_s=float(first_vc.get("src_in_ms", 0)) / 1000.0,
                src_out_s=float(first_vc.get("src_out_ms", duration_ms)) / 1000.0,
                speed=float(first_vc.get("speed", 1.0)),
                grayscale=True,
            )
            if matte_proc is not None:
                matte_iter = _iter_mjpeg_frames(matte_proc)

    fd, tmp_name = tempfile.mkstemp(prefix=".klippo_unified_", suffix=".mp4", dir=str(dest.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)

    codec_in = "mjpeg" if frame_format == "jpeg" else "png"
    preset = "ultrafast" if profile == "draft" else "medium"
    crf = "26" if profile == "draft" else "22"

    enc_cmd: list[str] = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "image2pipe",
        "-c:v", codec_in,
        "-r", f"{fps:.6f}",
        "-i", "-",
    ]
    if mixed_wav is not None:
        enc_cmd.extend(["-i", str(mixed_wav)])
    enc_cmd.extend([
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", crf,
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
    ])
    if mixed_wav is not None:
        enc_cmd.extend(["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest"])
    enc_cmd.append(str(tmp_path))

    chrome_exe = _find_chromium_executable()
    font_css = _build_font_face_css()
    motion_js = load_motion_runtime_js()
    camera_kfs = spec.get("camera_keyframes") or []
    jpeg_quality = 82 if profile == "draft" else 92

    launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu-sandbox",
        "--no-browser-gpu",
        "--disable-setuid-sandbox",
    ]
    launch_kwargs: dict[str, Any] = {"headless": True, "args": launch_args}
    if chrome_exe:
        launch_kwargs["executable_path"] = chrome_exe

    t0 = time.monotonic()
    enc_proc = subprocess.Popen(
        enc_cmd,
        shell=False,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert enc_proc.stdin is not None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(
                    viewport={"width": out_w, "height": out_h},
                    device_scale_factor=1,
                )
                page = context.new_page()
                # Strictly block all external network requests
                page.route(
                    "**/*",
                    lambda route: route.continue_()
                    if route.request.url.startswith(("file://", "data:", "blob:"))
                    else route.abort(),
                )
                page.goto(SCENE_RUNTIME_HTML.as_uri(), wait_until="load")
                if font_css:
                    page.add_style_tag(content=font_css)
                if motion_js:
                    page.add_script_tag(content=motion_js)
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                page.wait_for_function(
                    "typeof window.initScene === 'function' && typeof window.renderSceneFrame === 'function'",
                    timeout=5000,
                )
                assets_meta = {
                    "has_real_video": vid_iter is not None,
                    "has_matte": matte_iter is not None,
                    "fonts_loaded": True,
                }
                page.evaluate("([s, a]) => window.initScene(s, a)", [spec, assets_meta])
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")

                for frame_idx in range(total_frames):
                    t_sec = frame_idx / fps
                    cam = evaluate_camera_rig(camera_kfs, t_sec, fps, out_w, out_h)
                    payload: dict[str, Any] = {"camera": cam}
                    if vid_iter is not None:
                        vbytes = next(vid_iter, None)
                        if vbytes:
                            payload["videoFrame"] = "data:image/jpeg;base64," + base64.b64encode(vbytes).decode("ascii")
                    if matte_iter is not None:
                        mbytes = next(matte_iter, None)
                        if mbytes:
                            payload["matteFrame"] = "data:image/jpeg;base64," + base64.b64encode(mbytes).decode("ascii")

                    page.evaluate(
                        "([idx, t, pl]) => window.renderSceneFrame(idx, t, pl)",
                        [frame_idx, t_sec, payload],
                    )
                    if frame_format == "jpeg":
                        shot = page.screenshot(type="jpeg", quality=jpeg_quality)
                    else:
                        shot = page.screenshot(type="png")
                    enc_proc.stdin.write(shot)
                    if on_progress is not None:
                        on_progress(frame_idx + 1, total_frames, t_sec)
            finally:
                browser.close()

        enc_proc.stdin.close()
        stderr_data = enc_proc.stderr.read().decode("utf-8", errors="replace") if enc_proc.stderr else ""
        rc = enc_proc.wait(timeout=180)
        if rc != 0:
            raise KlippoError("RENDER_FAILED", f"FFmpeg unified encode failed: {stderr_data.strip()}")
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise KlippoError("RENDER_FAILED", "FFmpeg exited 0 but produced an empty unified MP4.")
        os.replace(tmp_path, dest)
    except Exception:
        try:
            if enc_proc.poll() is None:
                enc_proc.kill()
        except OSError:
            pass
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise
    finally:
        for proc in (vid_proc, matte_proc):
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
        if mixed_wav is not None and mixed_wav.exists():
            try:
                mixed_wav.unlink()
            except OSError:
                pass

    elapsed_sec = round(time.monotonic() - t0, 3)
    out_probe = probe_media(dest)
    return {
        "output_path": str(dest),
        "artifact_path": str(dest),
        "width": out_probe["width"],
        "height": out_probe["height"],
        "fps": round(fps, 4),
        "duration_sec": round(out_probe["duration_ms"] / 1000.0, 4),
        "duration_ms": out_probe["duration_ms"],
        "frames": total_frames,
        "render_mode": "unified",
        "elapsed_sec": elapsed_sec,
        "render_time_sec": elapsed_sec,
        "size_bytes": dest.stat().st_size,
        "video_codec": out_probe["video_codec"],
        "pix_fmt": out_probe["pix_fmt"],
        "has_audio": out_probe["has_audio"],
        "audio_codec": out_probe["audio_codec"],
        "encoder": "libx264",
        "profile": profile,
        "frame_format": frame_format,
        "warnings": warnings,
    }

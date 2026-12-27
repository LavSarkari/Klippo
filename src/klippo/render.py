"""Real FFmpeg multi-track compositor and zero-token visual QA inspector."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from klippo.audio import build_ducked_mix_filter, measure_lufs
from klippo.camera import build_camera_filters
from klippo.depth import check_safe_zone_collision
from klippo.envelope import KlippoError, ensure_within
from klippo.media import get_ffmpeg_capabilities, probe_media
from klippo.models import AudioClip, CaptionClip, ColorGrade, MediaAsset, Timeline, VideoClip
from klippo.project import load_timeline

_COLOR_PRESETS: dict[str, dict[str, Any]] = {
    "neutral": {},
    "clean_natural": {"contrast": 1.04, "saturation": 1.05},
    "crisp_studio": {"contrast": 1.08, "saturation": 1.06, "brightness": 0.01},
    "editorial_warm": {
        "contrast": 1.06,
        "saturation": 1.08,
        "colorbalance": "rs=0.04:gs=0.01:bs=-0.04:rm=0.03:bm=-0.03",
        "vignette": 0.16,
    },
    "moody_violet": {
        "brightness": -0.05,
        "contrast": 1.12,
        "saturation": 0.96,
        "colorbalance": "rs=0.03:gs=-0.02:bs=0.08:rh=0.04:bh=0.06",
        "vignette": 0.28,
        "grain": 0.10,
    },
    "eclipse_cobalt": {
        "brightness": -0.06,
        "contrast": 1.16,
        "saturation": 1.02,
        "colorbalance": "rs=-0.04:gs=0.0:bs=0.10:rm=-0.02:bm=0.06",
        "vignette": 0.30,
    },
    "aurora_warm": {
        "brightness": 0.01,
        "contrast": 1.08,
        "saturation": 1.10,
        "colorbalance": "rs=0.06:gs=0.02:bs=-0.05:rh=0.05:gh=0.02:bh=-0.04",
        "vignette": 0.18,
    },
    "wine_velvet": {
        "brightness": -0.03,
        "contrast": 1.12,
        "saturation": 1.04,
        "colorbalance": "rs=0.08:gs=-0.03:bs=0.02:rm=0.05:gm=-0.02",
        "vignette": 0.28,
        "grain": 0.08,
    },
    "paper_cream": {
        "brightness": 0.03,
        "contrast": 0.98,
        "saturation": 0.92,
        "colorbalance": "rs=0.04:gs=0.03:bs=-0.04",
        "grain": 0.10,
    },
    "retro_print": {
        "contrast": 1.10,
        "saturation": 0.88,
        "colorbalance": "rs=0.05:gs=0.02:bs=-0.06:rh=0.03:bh=-0.03",
        "vignette": 0.26,
        "grain": 0.22,
    },
}

_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)",
    re.IGNORECASE,
)


def _fmt_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    cs = (ms % 1000) // 10
    total_sec = ms // 1000
    s = total_sec % 60
    m = (total_sec // 60) % 60
    h = total_sec // 3600
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace(",", "\\,")
    )


def _hex_to_ass_color(value: str | None, default_hex: str = "#F4F4F5", alpha: int = 0x00) -> str:
    """Convert #RRGGBB or rgba(...) into ASS &HAABBGGRR format (alpha 0x00=opaque, 0xFF=transparent)."""
    raw = (value or "").strip()
    r, g, b = 244, 244, 245
    a = max(0, min(255, int(alpha)))

    m = _RGBA_RE.match(raw)
    if m:
        r = max(0, min(255, int(m.group(1))))
        g = max(0, min(255, int(m.group(2))))
        b = max(0, min(255, int(m.group(3))))
        if m.group(4) is not None:
            op = max(0.0, min(1.0, float(m.group(4))))
            a = int(round((1.0 - op) * 255))
        return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"

    candidate = raw if raw.startswith("#") else default_hex
    h = candidate.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) == 6:
        try:
            r = int(h[0:2], 16)
            g = int(h[2:4], 16)
            b = int(h[4:6], 16)
        except ValueError:
            pass
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _atempo_chain(speed: float) -> list[str]:
    """Chain FFmpeg atempo filters cleanly for any playback speed in [0.25, 4.0]."""
    spd = max(0.25, min(4.0, float(speed)))
    if abs(spd - 1.0) <= 1e-3:
        return []
    filters: list[str] = []
    remaining = spd
    while remaining > 2.0:
        filters.append("atempo=2.0000")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5000")
        remaining /= 0.5
    if abs(remaining - 1.0) > 1e-3:
        filters.append(f"atempo={remaining:.4f}")
    return filters


def _resolve_ass_alignment_and_margin(
    height: int,
    cap_style: dict[str, Any],
    captions: list[CaptionClip],
) -> tuple[int, int]:
    """Determine ASS Alignment (2=bottom, 5=center, 8=top) and safe-zone MarginV."""
    pos_name = str(cap_style.get("position", "")).lower().strip()
    if pos_name == "top":
        return 8, max(56, int(round(height * 0.11)))
    if pos_name in ("center", "middle"):
        return 5, max(20, int(round(height * 0.04)))
    if pos_name == "bottom":
        return 2, max(64, int(round(height * 0.16)))

    if captions:
        avg_y = sum(float(c.position.get("y", 0.78)) for c in captions) / len(captions)
        if avg_y < 0.34:
            return 8, max(56, int(round(height * max(0.08, avg_y * 0.65))))
        if avg_y < 0.64:
            return 5, max(20, int(round(height * 0.04)))
        margin = max(64, int(round(height * max(0.10, 1.0 - avg_y - 0.04))))
        return 2, margin
    return 2, max(64, int(round(height * 0.16)))


def _write_ass_file(
    ass_path: Path,
    width: int,
    height: int,
    captions: list[CaptionClip],
    font_name: str,
    *,
    tl: Timeline | None = None,
    preset_id: str | None = None,
) -> None:
    """Write styled ASS subtitles honoring style palette, fonts, caption_style, position, and word.accent."""
    palette = tl.style.palette if tl else {}
    fonts = tl.style.fonts if tl else {}
    cap_style = (tl.style.caption_style if tl and isinstance(tl.style.caption_style, dict) else {})

    font_scale = float(cap_style.get("font_scale", 1.0) or 1.0)
    font_scale = max(0.55, min(2.0, font_scale))
    font_size = max(24, int(round(height * 0.036 * font_scale)))
    uppercase = bool(cap_style.get("uppercase", False))

    animation = str(cap_style.get("animation") or preset_id or "karaoke").lower().strip()
    if "pill" in animation:
        mode = "pill"
    elif "pop" in animation or "bounce" in animation:
        mode = "pop"
    elif "slide" in animation:
        mode = "slide"
    elif "outline" in animation:
        mode = "outline"
    else:
        mode = "karaoke"

    primary_hex = palette.get("primary", "#F4F4F5")
    accent_hex = cap_style.get("accent_color") or palette.get("accent", "#F59E0B")
    bg_hex = palette.get("background", "#0D0E12")
    pill_raw = cap_style.get("pill_bg") or palette.get("surface") or "rgba(17,17,24,0.78)"

    primary_ass = _hex_to_ass_color(primary_hex, "#F4F4F5", 0x00)
    accent_ass = _hex_to_ass_color(accent_hex, "#F59E0B", 0x00)
    outline_ass = _hex_to_ass_color(bg_hex, "#0D0E12", 0x00)
    back_ass = _hex_to_ass_color(pill_raw, "#111118", 0x40)

    border_style = 3 if mode == "pill" else 1
    default_outline_px = 6 if mode == "outline" else (10 if mode == "pill" else 4)
    outline_px = max(1, int(cap_style.get("outline_px", default_outline_px)))
    shadow_px = 0 if mode == "pill" else 2
    if mode == "pill":
        outline_ass = back_ass

    body_font = (fonts.get("display") if mode in ("pop", "outline") else fonts.get("body")) or font_name or "Liberation Sans"
    italic_font = fonts.get("italic_accent") or "Liberation Serif"
    alignment, margin_v = _resolve_ass_alignment_and_margin(height, cap_style, captions)
    margin_lr = max(40, int(round(width * 0.06)))

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{body_font},{font_size},{primary_ass},{accent_ass},{outline_ass},{back_ass},"
        f"-1,0,0,0,100,100,1,0,{border_style},{outline_px},{shadow_px},{alignment},{margin_lr},{margin_lr},{margin_v},1",
        f"Style: Accent,{italic_font},{int(round(font_size * 1.06))},{accent_ass},{primary_ass},{outline_ass},{back_ass},"
        f"-1,1,0,0,100,100,1,0,{border_style},{outline_px},{shadow_px},{alignment},{margin_lr},{margin_lr},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for cap in captions:
        prefix_tags = ""
        if mode == "pop":
            prefix_tags = r"{\fscx86\fscy86\t(0,90,\fscx114\fscy114)\t(90,175,\fscx100\fscy100)}"
        elif mode == "slide":
            prefix_tags = r"{\fad(85,60)\fscx96\fscy96\t(0,110,\fscx100\fscy100)}"
        elif mode == "pill":
            prefix_tags = r"{\fad(50,50)}"

        if cap.words:
            parts: list[str] = []
            for w in cap.words:
                raw_w = w.text.upper() if uppercase else w.text
                w_txt = _escape_ass_text(raw_w)
                if not w_txt:
                    continue
                dur_cs = max(1, int(round((w.end_ms - w.start_ms) / 10.0)))
                if w.accent:
                    parts.append(
                        f"{{\\kf{dur_cs}\\c{accent_ass}\\fscx110\\fscy110}}{w_txt}"
                        f"{{\\c{primary_ass}\\fscx100\\fscy100}}"
                    )
                else:
                    parts.append(f"{{\\kf{dur_cs}}}{w_txt}")
            txt = prefix_tags + " ".join(parts)
        else:
            raw_t = cap.resolved_text()
            if uppercase:
                raw_t = raw_t.upper()
            txt = prefix_tags + _escape_ass_text(raw_t)
        if not txt.strip():
            continue
        lines.append(
            f"Dialogue: 0,{_fmt_ass_time(cap.tl_start_ms)},{_fmt_ass_time(cap.tl_end_ms)},Default,,0,0,0,,{txt}"
        )

    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _resolve_asset_path(project_dir: Path, asset: MediaAsset) -> Path:
    if asset.mode == "copy":
        return ensure_within(project_dir, asset.path)
    p = Path(asset.path).expanduser().resolve()
    if not p.exists():
        raise KlippoError("NOT_FOUND", f"Referenced asset missing: {p}")
    return p


def _canvas_dimensions(tl: Timeline, profile: str) -> tuple[int, int]:
    w, h = tl.canvas.width, tl.canvas.height
    if profile == "draft":
        scale = 540.0 / max(1, min(w, h))
        if scale < 1.0:
            w = int(round(w * scale))
            h = int(round(h * scale))
    w = max(2, w - (w % 2))
    h = max(2, h - (h % 2))
    return w, h


def _merged_color_grade(style_cg: ColorGrade | None, clip_cg: ColorGrade) -> dict[str, Any]:
    """Merge timeline style.color_grade preset/values with per-clip color_grade overrides."""
    base_preset = (style_cg.preset if style_cg else "neutral") or "neutral"
    preset_name = clip_cg.preset if clip_cg.preset and clip_cg.preset != "neutral" else base_preset
    preset_vals = dict(_COLOR_PRESETS.get(preset_name.lower(), {}))

    brightness = float(preset_vals.get("brightness", 0.0))
    contrast = float(preset_vals.get("contrast", 1.0))
    saturation = float(preset_vals.get("saturation", 1.0))
    grain = float(preset_vals.get("grain", 0.0))
    vignette = float(preset_vals.get("vignette", 0.0))
    colorbalance = preset_vals.get("colorbalance")
    lut_path: str | None = None

    if style_cg is not None:
        if abs(style_cg.brightness) > 1e-4:
            brightness += style_cg.brightness
        if abs(style_cg.contrast - 1.0) > 1e-4:
            contrast *= style_cg.contrast
        if abs(style_cg.saturation - 1.0) > 1e-4:
            saturation *= style_cg.saturation
        grain = max(grain, style_cg.grain)
        vignette = max(vignette, style_cg.vignette)
        if style_cg.lut_path:
            lut_path = style_cg.lut_path

    if abs(clip_cg.brightness) > 1e-4:
        brightness += clip_cg.brightness
    if abs(clip_cg.contrast - 1.0) > 1e-4:
        contrast *= clip_cg.contrast
    if abs(clip_cg.saturation - 1.0) > 1e-4:
        saturation *= clip_cg.saturation
    grain = max(grain, clip_cg.grain)
    vignette = max(vignette, clip_cg.vignette)
    if clip_cg.lut_path:
        lut_path = clip_cg.lut_path

    return {
        "preset": preset_name,
        "brightness": max(-1.0, min(1.0, brightness)),
        "contrast": max(0.0, min(3.0, contrast)),
        "saturation": max(0.0, min(3.0, saturation)),
        "grain": max(0.0, min(1.0, grain)),
        "vignette": max(0.0, min(1.0, vignette)),
        "colorbalance": colorbalance,
        "lut_path": lut_path,
    }


def _color_grade_filters(
    pdir: Path,
    style_cg: ColorGrade | None,
    clip: VideoClip,
    caps: dict[str, Any],
    warnings: list[str],
) -> list[str]:
    merged = _merged_color_grade(style_cg, clip.color_grade)
    out: list[str] = []

    if merged["lut_path"]:
        try:
            lut_abs = ensure_within(pdir, merged["lut_path"])
            if lut_abs.is_file():
                escaped = str(lut_abs).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                out.append(f"lut3d=file='{escaped}'")
            else:
                warnings.append(f"LUT file missing: {merged['lut_path']}")
        except KlippoError as exc:
            warnings.append(f"LUT path rejected: {exc.message}")

    b = merged["brightness"]
    c = merged["contrast"]
    s = merged["saturation"]
    if abs(b) >= 1e-4 or abs(c - 1.0) >= 1e-4 or abs(s - 1.0) >= 1e-4:
        out.append(f"eq=brightness={b:.3f}:contrast={c:.3f}:saturation={s:.3f}")

    if merged["colorbalance"]:
        out.append(f"colorbalance={merged['colorbalance']}")

    if merged["vignette"] > 1e-3:
        angle = 0.28 + 0.55 * merged["vignette"]
        out.append(f"vignette=angle={angle:.3f}")

    if merged["grain"] > 1e-3:
        strength = max(1, min(18, int(round(merged["grain"] * 18.0))))
        out.append(f"noise=alls={strength}:allf=t+u")

    return out


def _eq_filter(clip: VideoClip) -> str | None:
    """Backward-compatible single eq filter helper."""
    cg = clip.color_grade
    if abs(cg.brightness) < 1e-4 and abs(cg.contrast - 1.0) < 1e-4 and abs(cg.saturation - 1.0) < 1e-4:
        return None
    return f"eq=brightness={cg.brightness:.3f}:contrast={cg.contrast:.3f}:saturation={cg.saturation:.3f}"


def _resolve_overlay_input(
    pdir: Path,
    raw_ov: str,
    fps_expr: str,
    warnings: list[str],
    *,
    clip_fps: float | None = None,
    clip_duration_ms: int | None = None,
) -> tuple[list[str], Path] | None:
    """Validate and resolve a single image, video, or PNG-sequence (%05d) overlay."""
    is_seq = "%" in raw_ov
    ov_path = ensure_within(pdir, raw_ov)
    if is_seq:
        parent = ov_path.parent
        glob_pat = re.sub(r"%\d*d", "*", ov_path.name)
        seq_files = list(parent.glob(glob_pat)) if parent.is_dir() else []
        if not seq_files:
            warnings.append(f"Graphics sequence missing or empty: {raw_ov}")
            return None
        seq_fps = fps_expr
        if clip_fps is not None and float(clip_fps) > 0:
            seq_fps = f"{float(clip_fps):.6f}"
        elif clip_duration_ms is not None and clip_duration_ms > 0:
            inferred = len(seq_files) / (clip_duration_ms / 1000.0)
            if 0.5 <= inferred <= 240.0:
                seq_fps = f"{inferred:.6f}"
        return ["-framerate", seq_fps], ov_path
    if not ov_path.exists():
        warnings.append(f"Graphics overlay missing: {ov_path.name}")
        return None
    is_img = ov_path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
    flags = ["-loop", "1"] if is_img else []
    return flags, ov_path


def _measure_two_pass_loudnorm(
    ffmpeg: str,
    pdir: Path,
    input_files: list[Path],
    extra_input_flags: list[tuple[list[str], Path]],
    audio_filter_parts: list[str],
    audio_label: str,
    target_lufs: float,
    true_peak_db: float = -1.5,
) -> dict[str, Any] | None:
    """Run pass 1 audio-only FFmpeg loudnorm analysis and return measured stats JSON."""
    if not audio_filter_parts:
        return None
    parts = list(audio_filter_parts)
    parts.append(
        f"{audio_label}loudnorm=I={target_lufs:.1f}:TP={true_peak_db:.1f}:LRA=11:print_format=json[anorm1]"
    )
    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-nostats"]
    for ap in input_files:
        cmd.extend(["-i", str(ap)])
    for flags, ep in extra_input_flags:
        cmd.extend(flags)
        cmd.extend(["-i", str(ep)])
    cmd.extend(["-filter_complex", ";".join(parts), "-map", "[anorm1]", "-f", "null", "-"])
    proc = subprocess.run(
        cmd,
        shell=False,
        cwd=str(pdir),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    stderr = proc.stderr or ""
    # Extract the last JSON object printed by loudnorm
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        data = json.loads(stderr[start : end + 1])
    except json.JSONDecodeError:
        return None
    input_i = str(data.get("input_i", ""))
    if not input_i or "inf" in input_i.lower() or "nan" in input_i.lower():
        return None
    return data


def _build_contact_sheet(frame_paths: list[str], out_path: Path) -> str | None:
    """Stitch up to 4 QA frames into a clean 2x2 contact sheet PNG."""
    valid = [Path(p) for p in frame_paths if Path(p).is_file()]
    if not valid:
        return None
    imgs = [Image.open(p).convert("RGB") for p in valid[:4]]
    try:
        w, h = imgs[0].size
        cols = 2 if len(imgs) > 1 else 1
        rows = (len(imgs) + cols - 1) // cols
        pad = 12
        sheet = Image.new("RGB", (cols * w + (cols + 1) * pad, rows * h + (rows + 1) * pad), (13, 14, 18))
        for i, im in enumerate(imgs):
            if im.size != (w, h):
                im = im.resize((w, h), Image.Resampling.LANCZOS)
            cx = i % cols
            cy = i // cols
            sheet.paste(im, (pad + cx * (w + pad), pad + cy * (h + pad)))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_path)
        return str(out_path)
    finally:
        for im in imgs:
            im.close()


def render_video(
    project_dir: str,
    *,
    output_path: str | None = None,
    profile: str = "final",
    target_lufs: float = -14.0,
    render_mode: str = "ffmpeg",
) -> dict[str, Any]:
    if profile not in ("draft", "final"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid profile '{profile}'. Use 'draft' or 'final'.")
    if render_mode not in ("ffmpeg", "unified"):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Invalid render_mode '{render_mode}'. Use 'ffmpeg' or 'unified'.",
        )
    if render_mode == "unified":
        from klippo.scene_graph import render_scene_graph

        return render_scene_graph(
            project_dir,
            output_path=output_path,
            profile=profile,
            target_lufs=target_lufs,
        )

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")

    caps = get_ffmpeg_capabilities()
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    vtrk = tl.get_track("video")
    if not vtrk or not vtrk.clips:
        raise KlippoError("VALIDATION_ERROR", "Cannot render: video track has no clips.")

    clips = [VideoClip.model_validate(c) for c in sorted(vtrk.clips, key=lambda x: int(x["tl_start_ms"]))]
    assets = tl.asset_map()

    out_w, out_h = _canvas_dimensions(tl, profile)
    fps_expr = tl.canvas.rational_fps()
    warnings: list[str] = []

    if output_path:
        dest = Path(output_path).expanduser().resolve()
    else:
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in tl.name).strip("_") or "render"
        dest = pdir / "renders" / f"{safe_name}_{profile}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Deduplicate video input files
    input_files: list[Path] = []
    file_index: dict[str, int] = {}
    clip_inputs: list[tuple[VideoClip, MediaAsset, int]] = []
    for c in clips:
        asset = assets.get(c.asset_id)
        if asset is None:
            raise KlippoError("VALIDATION_ERROR", f"Unknown asset_id '{c.asset_id}'.")
        ap = _resolve_asset_path(pdir, asset)
        key = str(ap)
        if key not in file_index:
            file_index[key] = len(input_files)
            input_files.append(ap)
        clip_inputs.append((c, asset, file_index[key]))

    extra_input_flags: list[tuple[list[str], Path]] = []
    next_input_idx = len(input_files)

    # Collect audio track clips (music bed + timed SFX)
    music_clips: list[tuple[AudioClip, Path]] = []
    sfx_clips: list[tuple[AudioClip, Path]] = []
    for atrk in tl.tracks:
        if atrk.type != "audio" or atrk.muted or not atrk.clips:
            continue
        trk_role = (atrk.role or "").lower().strip()
        for raw in atrk.clips:
            aclip = AudioClip.model_validate(raw)
            asset = assets.get(aclip.asset_id)
            if asset is None:
                warnings.append(f"Audio clip {aclip.clip_id} references missing asset '{aclip.asset_id}'.")
                continue
            try:
                ap = _resolve_asset_path(pdir, asset)
            except KlippoError as exc:
                warnings.append(exc.message)
                continue
            if trk_role == "sfx" or asset.role == "sfx":
                sfx_clips.append((aclip, ap))
            else:
                music_clips.append((aclip, ap))

    any_video_audio = any(asset.has_audio for _, asset, _ in clip_inputs)
    any_audio = any_video_audio or bool(music_clips) or bool(sfx_clips)

    clip_durs_s = [max(0.02, (c.src_out_ms - c.src_in_ms) / (1000.0 * c.speed)) for c, _, _ in clip_inputs]
    total_dur_s = sum(clip_durs_s)

    # Check optional crossfade transition config
    trans_cfg = tl.style.transitions if isinstance(tl.style.transitions, dict) else {}
    req_xfade_ms = max(0, int(trans_cfg.get("crossfade_ms", 0) or 0))
    use_xfade = False
    xfade_s = 0.0
    if req_xfade_ms > 0 and len(clip_inputs) > 1 and caps["filters"].get("xfade", True):
        max_allowed = min(clip_durs_s) * 0.35
        xfade_s = min(req_xfade_ms / 1000.0, max_allowed)
        if xfade_s >= 0.04:
            use_xfade = True
            total_dur_s = max(0.05, total_dur_s - xfade_s * (len(clip_inputs) - 1))

    filter_parts: list[str] = []
    audio_filter_parts: list[str] = []
    video_labels: list[str] = []
    audio_labels: list[str] = []

    for i, (c, asset, idx) in enumerate(clip_inputs):
        in_s = c.src_in_ms / 1000.0
        out_s = c.src_out_ms / 1000.0
        dur_s = clip_durs_s[i]

        v_chain = [
            f"trim=start={in_s:.3f}:end={out_s:.3f}",
            f"setpts=(PTS-STARTPTS)/{c.speed:.4f}",
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase",
            f"crop={out_w}:{out_h}",
            f"fps={fps_expr}",
        ]
        cam_filters = build_camera_filters(
            c.camera_keyframes, out_w, out_h, fps_expr, tl.canvas.fps
        )
        v_chain.extend(cam_filters)
        v_chain.extend(["setsar=1", "format=yuv420p"])
        v_chain.extend(_color_grade_filters(pdir, tl.style.color_grade, c, caps, warnings))

        if c.fade_in_ms > 0:
            fi = min(dur_s * 0.45, c.fade_in_ms / 1000.0)
            v_chain.append(f"fade=t=in:st=0:d={fi:.3f}")
        if c.fade_out_ms > 0:
            fo = min(dur_s * 0.45, c.fade_out_ms / 1000.0)
            v_chain.append(f"fade=t=out:st={max(0.0, dur_s - fo):.3f}:d={fo:.3f}")

        v_lbl = f"[v{i}]"
        filter_parts.append(f"[{idx}:v]{','.join(v_chain)}{v_lbl}")
        video_labels.append(v_lbl)

        if any_audio:
            a_lbl = f"[a{i}]"
            if asset.has_audio:
                a_chain = [
                    f"atrim=start={in_s:.3f}:end={out_s:.3f}",
                    "asetpts=PTS-STARTPTS",
                ]
                a_chain.extend(_atempo_chain(c.speed))
                a_chain.append("aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo")
                # Micro-fades prevent clicks at jump cuts while keeping A/V sync exact.
                if not use_xfade:
                    mf_ms = max(0, c.audio_fade_ms)
                    mf_s = min(dur_s * 0.2, mf_ms / 1000.0)
                    if mf_s >= 0.004:
                        a_chain.append(f"afade=t=in:st=0:d={mf_s:.4f}")
                        a_chain.append(f"afade=t=out:st={max(0.0, dur_s - mf_s):.4f}:d={mf_s:.4f}")
                a_expr = f"[{idx}:a]{','.join(a_chain)}{a_lbl}"
            else:
                a_expr = f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_s:.3f}{a_lbl}"
            filter_parts.append(a_expr)
            audio_filter_parts.append(a_expr)
            audio_labels.append(a_lbl)

    n = len(clip_inputs)
    if use_xfade and n > 1:
        # Chain matched xfade (video) + acrossfade (audio) so A/V stays locked
        cur_v = video_labels[0]
        cur_a = audio_labels[0] if any_audio else ""
        acc_offset = clip_durs_s[0]
        for i in range(1, n):
            offset = max(0.0, acc_offset - xfade_s)
            next_v = f"[vx{i}]" if i < n - 1 else "[vcat]"
            filter_parts.append(
                f"{cur_v}{video_labels[i]}xfade=transition=fade:duration={xfade_s:.3f}:offset={offset:.3f}{next_v}"
            )
            cur_v = next_v
            if any_audio:
                next_a = f"[ax{i}]" if i < n - 1 else "[acat]"
                ax_expr = f"{cur_a}{audio_labels[i]}acrossfade=d={xfade_s:.3f}:c1=tri:c2=tri{next_a}"
                filter_parts.append(ax_expr)
                audio_filter_parts.append(ax_expr)
                cur_a = next_a
            acc_offset = offset + clip_durs_s[i]
    elif any_audio:
        concat_pairs = "".join(f"{video_labels[i]}{audio_labels[i]}" for i in range(n))
        filter_parts.append(f"{concat_pairs}concat=n={n}:v=1:a=1[vcat][acat]")
        audio_filter_parts.append(f"{''.join(audio_labels)}concat=n={n}:v=0:a=1[acat]")
    else:
        filter_parts.append(f"{''.join(video_labels)}concat=n={n}:v=1:a=0[vcat]")

    v_out_label = "[vcat]"

    # Multi-graphics-track layering: z_index < 20 (behind subject) and z_index >= 20 (foreground)
    gfx_tracks = sorted(
        [t for t in tl.tracks if t.type == "graphics" and not t.muted and t.clips],
        key=lambda t: (t.z_index, t.track_id),
    )
    behind_tracks = [t for t in gfx_tracks if t.render_behind_subject or t.z_index < 20]
    fg_tracks = [t for t in gfx_tracks if t not in behind_tracks]

    # Check if any clip actually has an existing matte_path
    clip_mattes: list[Path | None] = []
    has_any_matte = False
    if behind_tracks:
        for _, asset, _ in clip_inputs:
            mp: Path | None = None
            if asset.matte_path:
                try:
                    cand = ensure_within(pdir, asset.matte_path)
                    if cand.is_file():
                        mp = cand
                        has_any_matte = True
                except KlippoError:
                    mp = None
            clip_mattes.append(mp)
        if not has_any_matte:
            warnings.append(
                "render_behind_subject requested but no cached matte_path found; compositing graphics in foreground."
            )
            fg_tracks = behind_tracks + fg_tracks
            behind_tracks = []

    def _overlay_track_clips(
        base_lbl: str,
        tracks_to_draw: list[Any],
        prefix: str,
    ) -> str:
        nonlocal next_input_idx
        cur_lbl = base_lbl
        draw_i = 0
        for gtrk in tracks_to_draw:
            for gclip in gtrk.clips:
                raw_ov = gclip.get("overlay_path") or gclip.get("path")
                if not raw_ov:
                    continue
                clip_dur_ms = max(1, int(gclip.get("tl_end_ms", 1000)) - int(gclip.get("tl_start_ms", 0)))
                try:
                    resolved = _resolve_overlay_input(
                        pdir,
                        str(raw_ov),
                        fps_expr,
                        warnings,
                        clip_fps=gclip.get("fps"),
                        clip_duration_ms=clip_dur_ms,
                    )
                except KlippoError as exc:
                    warnings.append(exc.message)
                    continue
                if resolved is None:
                    continue
                flags, ov_path = resolved
                g_idx = next_input_idx
                next_input_idx += 1
                extra_input_flags.append((flags, ov_path))
                s_s = max(0.0, int(gclip.get("tl_start_ms", 0)) / 1000.0)
                e_s = max(s_s + 0.05, int(gclip.get("tl_end_ms", 1000)) / 1000.0)
                scaled_lbl = f"[{prefix}_s{draw_i}]"
                next_lbl = f"[{prefix}_b{draw_i}]"
                # Offset overlay PTS so video & PNG-sequence overlays start exactly at tl_start_ms.
                filter_parts.append(
                    f"[{g_idx}:v]scale={out_w}:{out_h},format=rgba,"
                    f"setpts=PTS-STARTPTS+{s_s:.3f}/TB{scaled_lbl}"
                )
                filter_parts.append(
                    f"{cur_lbl}{scaled_lbl}overlay=0:0:enable='between(t,{s_s:.3f},{e_s:.3f})':eof_action=pass{next_lbl}"
                )
                cur_lbl = next_lbl
                draw_i += 1
        return cur_lbl

    if behind_tracks and has_any_matte:
        # Build trimmed, speed-matched matte concat matching video clip segments
        matte_file_idx: dict[str, int] = {}
        matte_seg_labels: list[str] = []
        for i, ((c, _, _), mp) in enumerate(zip(clip_inputs, clip_mattes)):
            m_lbl = f"[mseg{i}]"
            if mp is not None:
                mkey = str(mp)
                if mkey not in matte_file_idx:
                    matte_file_idx[mkey] = next_input_idx
                    next_input_idx += 1
                    extra_input_flags.append(([], mp))
                midx = matte_file_idx[mkey]
                in_s = c.src_in_ms / 1000.0
                out_s = c.src_out_ms / 1000.0
                m_chain = [
                    f"trim=start={in_s:.3f}:end={out_s:.3f}",
                    f"setpts=(PTS-STARTPTS)/{c.speed:.4f}",
                    f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase",
                    f"crop={out_w}:{out_h}",
                    f"fps={fps_expr}",
                ]
                m_cam_filters = build_camera_filters(
                    c.camera_keyframes, out_w, out_h, fps_expr, tl.canvas.fps
                )
                m_chain.extend(m_cam_filters)
                m_chain.extend(["setsar=1", "format=gray"])
                filter_parts.append(f"[{midx}:v]{','.join(m_chain)}{m_lbl}")
            else:
                dur_s = clip_durs_s[i]
                filter_parts.append(
                    f"color=c=white:s={out_w}x{out_h}:r={fps_expr}:d={dur_s:.3f},format=gray{m_lbl}"
                )
            matte_seg_labels.append(m_lbl)

        if len(matte_seg_labels) > 1:
            filter_parts.append(f"{''.join(matte_seg_labels)}concat=n={len(matte_seg_labels)}:v=1:a=0[matte_g]")
        else:
            filter_parts.append(f"{matte_seg_labels[0]}null[matte_g]")

        filter_parts.append(f"{v_out_label}split=2[vbg][vfg_raw]")
        filter_parts.append("[vfg_raw][matte_g]alphamerge[vfg]")
        bg_after = _overlay_track_clips("[vbg]", behind_tracks, "gfx_bg")
        filter_parts.append(f"{bg_after}[vfg]overlay=0:0:format=auto[vcomp]")
        v_out_label = "[vcomp]"

    if fg_tracks:
        v_out_label = _overlay_track_clips(v_out_label, fg_tracks, "gfx_fg")

    # Styled ASS captions (collect from all non-muted caption tracks)
    cap_tracks = [t for t in tl.tracks if t.type == "captions" and not t.muted and t.clips]
    captions = [
        CaptionClip.model_validate(x)
        for t in cap_tracks
        for x in t.clips
    ]
    ctrk_preset = cap_tracks[0].preset_id if cap_tracks else None
    if captions:
        captions.sort(key=lambda c: (c.tl_start_ms, c.tl_end_ms))
        if caps["filters"].get("ass"):
            ass_rel = Path("qa") / "render_captions.ass"
            ass_abs = pdir / ass_rel
            font_name = tl.style.fonts.get("body", "Liberation Sans")
            _write_ass_file(
                ass_abs,
                out_w,
                out_h,
                captions,
                font_name,
                tl=tl,
                preset_id=ctrk_preset,
            )
            rel_posix = ass_rel.as_posix()
            filter_parts.append(f"{v_out_label}ass={rel_posix}[vsub]")
            v_out_label = "[vsub]"
        elif caps["filters"].get("drawtext"):
            warnings.append("libass filter unavailable; falling back to drawtext captions.")
            dt_filters: list[str] = []
            font_size = max(22, int(round(out_h * 0.036)))
            for cap in captions:
                txt = _escape_drawtext(cap.resolved_text())
                if not txt:
                    continue
                s = cap.tl_start_ms / 1000.0
                e = cap.tl_end_ms / 1000.0
                dt_filters.append(
                    f"drawtext=text='{txt}':fontcolor=white:fontsize={font_size}:"
                    f"box=1:boxcolor=black@0.55:boxborderw=8:"
                    f"x=(w-text_w)/2:y=h*0.78-text_h/2:enable='between(t,{s:.3f},{e:.3f})'"
                )
            if dt_filters:
                filter_parts.append(f"{v_out_label}{','.join(dt_filters)}[vsub]")
                v_out_label = "[vsub]"
        else:
            warnings.append("Neither libass nor drawtext is available in FFmpeg; captions skipped.")

    # Audio track compositing: ducked music bed + timed SFX via audio.build_ducked_mix_filter()
    a_out_label = "[acat]"
    if any_audio and (music_clips or sfx_clips):
        music_idx: int | None = None
        music_gain_db = -10.0
        if music_clips:
            mclip, mpath = music_clips[0]
            music_idx = next_input_idx
            next_input_idx += 1
            extra_input_flags.append(([], mpath))
            music_gain_db = float(mclip.gain_db)

        sfx_events: list[tuple[int, int, float]] = []
        for sclip, spath in sfx_clips:
            s_idx = next_input_idx
            next_input_idx += 1
            extra_input_flags.append(([], spath))
            sfx_events.append((s_idx, int(sclip.tl_start_ms), float(sclip.gain_db)))

        duck_cfg = tl.audio_master.music_ducking if isinstance(tl.audio_master.music_ducking, dict) else {}
        duck_threshold = float(duck_cfg.get("threshold", 0.03))
        duck_ratio = float(duck_cfg.get("ratio", 6.0))
        duck_attack = int(duck_cfg.get("attack_ms", 25))
        duck_release = int(duck_cfg.get("release_ms", 280))

        mix_parts, mixed_lbl = build_ducked_mix_filter(
            "[acat]",
            music_idx,
            music_gain_db=music_gain_db,
            threshold=duck_threshold,
            ratio=duck_ratio,
            attack_ms=duck_attack,
            release_ms=duck_release,
            sfx_events=sfx_events,
            duration_s=max(0.2, total_dur_s),
        )
        filter_parts.extend(mix_parts)
        audio_filter_parts.extend(mix_parts)
        a_out_label = mixed_lbl

    # Loudness normalization: 2-pass on final, 1-pass on draft
    if any_audio:
        if caps["filters"].get("loudnorm"):
            tp = float(tl.audio_master.true_peak_db)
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
                    filter_parts.append(
                        f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11:"
                        f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                        f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                        f"offset={stats['target_offset']}:linear=true[aout]"
                    )
                    a_out_label = "[aout]"
                else:
                    warnings.append("2-pass loudnorm measurement unavailable; using 1-pass loudnorm.")
                    filter_parts.append(f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11[aout]")
                    a_out_label = "[aout]"
            else:
                filter_parts.append(f"{a_out_label}loudnorm=I={target_lufs:.1f}:TP={tp:.1f}:LRA=11[aout]")
                a_out_label = "[aout]"
        else:
            warnings.append("loudnorm filter unavailable; audio loudness normalization skipped.")

    encoder = "libx264"
    preset = "ultrafast" if profile == "draft" else "medium"
    crf = "28" if profile == "draft" else "20"

    fd, tmp_name = tempfile.mkstemp(prefix=".klippo_render_", suffix=".mp4", dir=str(dest.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)

    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for ap in input_files:
        cmd.extend(["-i", str(ap)])
    for flags, ep in extra_input_flags:
        cmd.extend(flags)
        cmd.extend(["-i", str(ep)])
    cmd.extend(["-filter_complex", ";".join(filter_parts)])
    cmd.extend(["-map", v_out_label])
    if any_audio:
        cmd.extend(["-map", a_out_label])
    cmd.extend(
        [
            "-c:v",
            encoder,
            "-preset",
            preset,
            "-crf",
            crf,
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    )
    if any_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "128k", "-ar", "48000"])
    cmd.append(str(tmp_path))

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            cwd=str(pdir),
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        if proc.returncode != 0:
            raise KlippoError("RENDER_FAILED", f"FFmpeg render failed: {proc.stderr.strip()}")
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise KlippoError("RENDER_FAILED", "FFmpeg exited 0 but produced an empty file.")
        os.replace(tmp_path, dest)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise
    render_time_sec = round(time.monotonic() - t0, 3)

    out_probe = probe_media(dest)
    return {
        "artifact_path": str(dest),
        "size_bytes": dest.stat().st_size,
        "duration_ms": out_probe["duration_ms"],
        "width": out_probe["width"],
        "height": out_probe["height"],
        "video_codec": out_probe["video_codec"],
        "pix_fmt": out_probe["pix_fmt"],
        "has_audio": out_probe["has_audio"],
        "audio_codec": out_probe["audio_codec"],
        "render_time_sec": render_time_sec,
        "encoder": encoder,
        "profile": profile,
        "warnings": warnings,
    }


# Alias matching PROJECT.md Interface Contracts
render_timeline = render_video


def _find_latest_render(pdir: Path) -> Path | None:
    renders_dir = pdir / "renders"
    if not renders_dir.exists():
        return None
    mp4s = sorted(renders_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    return mp4s[0] if mp4s else None


def _probe_stream_durations_ms(mp4: Path) -> tuple[int | None, int | None]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None, None
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_streams", str(mp4)],
        shell=False,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return None, None
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, None
    v_ms: int | None = None
    a_ms: int | None = None
    for s in payload.get("streams", []):
        dur = s.get("duration")
        if dur is None:
            continue
        try:
            ms = int(round(float(dur) * 1000.0))
        except (TypeError, ValueError):
            continue
        if s.get("codec_type") == "video" and v_ms is None:
            v_ms = ms
        elif s.get("codec_type") == "audio" and a_ms is None:
            a_ms = ms
    return v_ms, a_ms


def qa_inspect(
    project_dir: str,
    *,
    timestamps_ms: list[int] | None = None,
) -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")

    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    mp4 = _find_latest_render(pdir)
    if mp4 is None:
        raise KlippoError(
            "NOT_FOUND",
            f"No rendered MP4 found in {pdir / 'renders'}.",
            hint="Call klippo_render_video first.",
        )

    probe = probe_media(mp4)
    duration_ms = probe["duration_ms"]
    checks: list[dict[str, Any]] = [
        {
            "rule": "file_exists",
            "status": "pass" if mp4.exists() and mp4.stat().st_size > 0 else "fail",
            "timestamp_ms": 0,
            "detail": f"{mp4.name} ({mp4.stat().st_size} bytes)",
        },
        {
            "rule": "duration_positive",
            "status": "pass" if duration_ms > 0 else "fail",
            "timestamp_ms": duration_ms,
            "detail": f"duration_ms={duration_ms}",
        },
    ]

    # A/V duration drift check
    if probe.get("has_audio"):
        v_ms, a_ms = _probe_stream_durations_ms(mp4)
        if v_ms is not None and a_ms is not None:
            drift_ms = abs(v_ms - a_ms)
            drift_status = "fail" if drift_ms > 250 else ("warn" if drift_ms > 80 else "pass")
            checks.append(
                {
                    "rule": "av_duration_drift",
                    "status": drift_status,
                    "timestamp_ms": 0,
                    "detail": f"video_ms={v_ms}, audio_ms={a_ms}, drift_ms={drift_ms}",
                }
            )
        # Integrated LUFS check
        try:
            lufs_info = measure_lufs(mp4)
            i_lufs = lufs_info.get("integrated_lufs")
            if i_lufs is not None:
                target = float(tl.audio_master.target_lufs)
                diff = abs(i_lufs - target)
                l_status = "warn" if diff > 3.5 else "pass"
                checks.append(
                    {
                        "rule": "audio_lufs",
                        "status": l_status,
                        "timestamp_ms": 0,
                        "detail": f"integrated_lufs={i_lufs:.1f}, target={target:.1f}, true_peak_db={lufs_info.get('true_peak_db')}",
                    }
                )
        except KlippoError:
            pass

    # Safe-zone margins check on caption positions (across all non-muted caption tracks)
    all_cap_clips = [
        raw
        for t in tl.tracks
        if t.type == "captions" and not t.muted and t.clips
        for raw in t.clips
    ]
    if all_cap_clips:
        sz_issues: list[dict[str, Any]] = []
        for raw in all_cap_clips:
            cap = CaptionClip.model_validate(raw)
            cy = float(cap.position.get("y", 0.78))
            sz_issues.extend(check_safe_zone_collision(cy, None))
        checks.append(
            {
                "rule": "safe_zone_margins",
                "status": "warn" if sz_issues else "pass",
                "timestamp_ms": 0,
                "detail": (
                    sz_issues[0]["detail"]
                    if sz_issues
                    else f"All {len(all_cap_clips)} caption block(s) within vertical safe zone."
                ),
            }
        )

    if timestamps_ms:
        picks = [max(0, min(max(0, duration_ms - 50), int(t))) for t in timestamps_ms[:4]]
    else:
        if duration_ms <= 0:
            picks = []
        else:
            fracs = (0.1, 0.35, 0.65, 0.9)
            picks = [int(round(duration_ms * f)) for f in fracs]

    qa_dir = pdir / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    frame_paths: list[str] = []

    for idx, ts_ms in enumerate(picks):
        frame_path = qa_dir / f"qa_frame_{idx:02d}_{ts_ms}ms.png"
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{ts_ms / 1000.0:.3f}",
                "-i",
                str(mp4),
                "-frames:v",
                "1",
                "-vf",
                "scale=540:-2",
                str(frame_path),
            ],
            shell=False,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not frame_path.exists():
            checks.append(
                {
                    "rule": "frame_extract",
                    "status": "fail",
                    "timestamp_ms": ts_ms,
                    "detail": proc.stderr.strip() or "Failed to extract frame.",
                }
            )
            continue

        frame_paths.append(str(frame_path))
        with Image.open(frame_path) as img:
            gray = img.convert("L")
            mean_luma = round(float(ImageStat.Stat(gray).mean[0]), 2)
        status = "fail" if mean_luma < 4.0 else ("warn" if mean_luma < 12.0 else "pass")
        checks.append(
            {
                "rule": "black_frame_luminance",
                "status": status,
                "timestamp_ms": ts_ms,
                "detail": f"mean_luminance={mean_luma}",
            }
        )

    contact_sheet = _build_contact_sheet(frame_paths, qa_dir / "contact_sheet.png")
    return {
        "artifact_path": str(mp4),
        "duration_ms": duration_ms,
        "revision": tl.revision,
        "checks": checks,
        "frames": frame_paths,
        "contact_sheet": contact_sheet,
    }

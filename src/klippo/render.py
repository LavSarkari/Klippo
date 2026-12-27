"""Real FFmpeg vertical-slice renderer and zero-token visual QA inspector."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from klippo.envelope import KlippoError, ensure_within
from klippo.media import get_ffmpeg_capabilities, probe_media
from klippo.models import CaptionClip, MediaAsset, Timeline, VideoClip
from klippo.project import load_timeline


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


def _write_ass_file(ass_path: Path, width: int, height: int, captions: list[CaptionClip], font_name: str) -> None:
    font_size = max(24, int(round(height * 0.036)))
    margin_v = max(40, int(round(height * 0.16)))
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
        f"Style: Default,{font_name},{font_size},&H00F5F4F4,&H000B9EF5,&H00120E0D,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,40,40,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cap in captions:
        txt = _escape_ass_text(cap.resolved_text())
        if not txt:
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


def _eq_filter(clip: VideoClip) -> str | None:
    cg = clip.color_grade
    if abs(cg.brightness) < 1e-4 and abs(cg.contrast - 1.0) < 1e-4 and abs(cg.saturation - 1.0) < 1e-4:
        return None
    return f"eq=brightness={cg.brightness:.3f}:contrast={cg.contrast:.3f}:saturation={cg.saturation:.3f}"


def render_video(
    project_dir: str,
    *,
    output_path: str | None = None,
    profile: str = "final",
    target_lufs: float = -14.0,
) -> dict[str, Any]:
    if profile not in ("draft", "final"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid profile '{profile}'. Use 'draft' or 'final'.")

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
    fps = int(round(tl.canvas.fps))
    warnings: list[str] = []

    if output_path:
        dest = Path(output_path).expanduser().resolve()
    else:
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in tl.name).strip("_") or "render"
        dest = pdir / "renders" / f"{safe_name}_{profile}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Deduplicate input files to keep FFmpeg command minimal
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

    any_audio = any(asset.has_audio for _, asset, _ in clip_inputs)

    filter_parts: list[str] = []
    concat_labels: list[str] = []
    for i, (c, asset, idx) in enumerate(clip_inputs):
        in_s = c.src_in_ms / 1000.0
        out_s = c.src_out_ms / 1000.0
        v_chain = [
            f"trim=start={in_s:.3f}:end={out_s:.3f}",
            f"setpts=(PTS-STARTPTS)/{c.speed:.4f}",
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase",
            f"crop={out_w}:{out_h}",
            f"fps={fps}",
            "setsar=1",
            "format=yuv420p",
        ]
        eq = _eq_filter(c)
        if eq:
            v_chain.append(eq)
        filter_parts.append(f"[{idx}:v]{','.join(v_chain)}[v{i}]")
        concat_labels.append(f"[v{i}]")

        if any_audio:
            dur_s = max(0.01, (c.src_out_ms - c.src_in_ms) / (1000.0 * c.speed))
            if asset.has_audio:
                a_chain = [
                    f"atrim=start={in_s:.3f}:end={out_s:.3f}",
                    "asetpts=PTS-STARTPTS",
                ]
                if abs(c.speed - 1.0) > 1e-3:
                    # Clamp single atempo step cleanly for vertical slice
                    spd = max(0.5, min(2.0, c.speed))
                    a_chain.append(f"atempo={spd:.4f}")
                a_chain.append("aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo")
                filter_parts.append(f"[{idx}:a]{','.join(a_chain)}[a{i}]")
            else:
                filter_parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_s:.3f}[a{i}]")
            concat_labels.append(f"[a{i}]")

    n = len(clip_inputs)
    if any_audio:
        filter_parts.append(f"{''.join(concat_labels)}concat=n={n}:v=1:a=1[vcat][acat]")
    else:
        filter_parts.append(f"{''.join(concat_labels)}concat=n={n}:v=1:a=0[vcat]")

    v_out_label = "[vcat]"
    ctrk = tl.get_track("captions")
    captions = [CaptionClip.model_validate(x) for x in ctrk.clips] if ctrk and ctrk.clips else []

    if captions:
        if caps["filters"].get("ass"):
            ass_rel = Path("qa") / "render_captions.ass"
            ass_abs = pdir / ass_rel
            font_name = tl.style.fonts.get("body", "DejaVu Sans")
            _write_ass_file(ass_abs, out_w, out_h, captions, font_name)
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

    a_out_label = "[acat]"
    if any_audio:
        if caps["filters"].get("loudnorm"):
            filter_parts.append(f"[acat]loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]")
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


def _find_latest_render(pdir: Path) -> Path | None:
    renders_dir = pdir / "renders"
    if not renders_dir.exists():
        return None
    mp4s = sorted(renders_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    return mp4s[0] if mp4s else None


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

    return {
        "artifact_path": str(mp4),
        "duration_ms": duration_ms,
        "revision": tl.revision,
        "checks": checks,
        "frames": frame_paths,
    }

"""Local creator-style quantitative analyzer.

Measures *only* honest, computable editing parameters from user-supplied local
reference videos: cut cadence (cuts/min & avg shot ms), dominant color palette
(Pillow quantization), contrast profile, and overall integrated LUFS.
Never copies frames, audio, scripts, or creator assets.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from klippo.audio import measure_lufs
from klippo.envelope import KlippoError
from klippo.media import probe_media

_PTS_RE = re.compile(r"pts_time:([0-9.]+)")


def _detect_scene_cuts_ffmpeg(video_path: Path, threshold: float = 0.30) -> list[float]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(video_path),
        "-vf",
        f"select='gt(scene,{threshold:.2f})',showinfo",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, shell=False, timeout=120)
    cuts: list[float] = []
    for line in (res.stderr or "").splitlines():
        if "pts_time:" in line:
            m = _PTS_RE.search(line)
            if m:
                cuts.append(float(m.group(1)))
    return cuts


def _extract_palette(video_path: Path, duration_ms: int, samples: int = 4) -> tuple[list[str], float]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or duration_ms <= 0:
        return [], 0.0
    rgb_counts: dict[tuple[int, int, int], int] = {}
    std_devs: list[float] = []
    with tempfile.TemporaryDirectory(prefix="klippo_pal_") as td:
        for i in range(samples):
            t_s = ((i + 0.5) / samples) * (duration_ms / 1000.0)
            out_png = Path(td) / f"f{i}.png"
            cmd = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{t_s:.3f}", "-i", str(video_path),
                "-frames:v", "1", "-vf", "scale=160:-1", str(out_png),
            ]
            subprocess.run(cmd, capture_output=True, shell=False, timeout=30)
            if not out_png.exists():
                continue
            with Image.open(out_png).convert("RGB") as img:
                std_devs.append(float(sum(ImageStat.Stat(img).stddev) / 3.0))
                quant = img.quantize(colors=4, method=Image.Quantize.MEDIANCUT).convert("RGB")
                for count, col in (quant.getcolors(maxcolors=256) or []):
                    if isinstance(col, tuple) and len(col) >= 3:
                        key = (int(col[0]), int(col[1]), int(col[2]))
                        rgb_counts[key] = rgb_counts.get(key, 0) + int(count)
    top = sorted(rgb_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    hex_palette = [f"#{r:02X}{g:02X}{b:02X}" for (r, g, b), _ in top]
    avg_contrast = round(sum(std_devs) / len(std_devs), 2) if std_devs else 0.0
    return hex_palette, avg_contrast


def analyze_reference_style(
    project_dir: str | Path,
    video_paths: list[str],
    save_as_style_id: str,
) -> dict[str, Any]:
    """Analyze 1-5 local reference clips and write style_profile.json."""
    if not video_paths:
        raise KlippoError("VALIDATION_ERROR", "Provide at least one local video path.")
    if len(video_paths) > 5:
        raise KlippoError("VALIDATION_ERROR", "Maximum 5 reference clips per analysis.")

    total_dur_s = 0.0
    total_cuts = 0
    lufs_vals: list[float] = []
    contrasts: list[float] = []
    all_palette: list[str] = []

    for vp in video_paths:
        p = Path(vp).expanduser().resolve()
        if not p.exists():
            raise KlippoError("NOT_FOUND", f"Reference video not found: {p}")
        meta = probe_media(str(p))
        dur_ms = int(meta["duration_ms"])
        dur_s = max(0.1, dur_ms / 1000.0)
        total_dur_s += dur_s
        cuts = _detect_scene_cuts_ffmpeg(p)
        total_cuts += len(cuts)
        pal, con = _extract_palette(p, dur_ms)
        all_palette.extend(pal)
        if con > 0:
            contrasts.append(con)
        lufs = measure_lufs(p)
        if lufs.get("integrated_lufs") is not None:
            lufs_vals.append(float(lufs["integrated_lufs"]))

    cuts_per_min = round((total_cuts / total_dur_s) * 60.0, 1) if total_dur_s > 0 else 0.0
    avg_shot_ms = int(round((total_dur_s * 1000.0) / max(1, total_cuts + len(video_paths))))
    unique_palette = list(dict.fromkeys(all_palette))[:6]
    avg_lufs = round(sum(lufs_vals) / len(lufs_vals), 1) if lufs_vals else None
    avg_contrast = round(sum(contrasts) / len(contrasts), 2) if contrasts else 0.0

    profile = {
        "schema_version": "1.0",
        "style_id": save_as_style_id,
        "clips_analyzed": len(video_paths),
        "total_duration_s": round(total_dur_s, 2),
        "cuts_per_minute": cuts_per_min,
        "avg_shot_ms": avg_shot_ms,
        "dominant_palette_hex": unique_palette,
        "contrast_stddev": avg_contrast,
        "overall_lufs": avg_lufs,
        "notes": "Quantitative grammar only; no reference frames or audio copied.",
    }
    pdir = Path(project_dir).expanduser().resolve()
    out_dir = pdir / "styles"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{save_as_style_id}.json"
    out_path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return {"profile_path": str(out_path), "profile": profile}

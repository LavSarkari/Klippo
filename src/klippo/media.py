"""System diagnostics, ffprobe media probing, and safe media import."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError, ensure_within
from klippo.models import MediaAsset


def _run_cmd(args: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            f"Required executable not found: {args[0]}",
            hint="Install ffmpeg/ffprobe and ensure they are on PATH.",
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise KlippoError("FFMPEG_ERROR", f"Command timed out after {timeout}s: {args[0]}") from exc


def _detect_ram_gb() -> float | None:
    try:
        if Path("/proc/meminfo").exists():
            text = Path("/proc/meminfo").read_text(encoding="utf-8")
            m = re.search(r"^MemTotal:\s+(\d+)\s+kB", text, re.MULTILINE)
            if m:
                return round(int(m.group(1)) / (1024 * 1024), 2)
    except OSError:
        pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return round((pages * page_size) / (1024**3), 2)
    except (AttributeError, ValueError, OSError):
        pass
    return None


def get_ffmpeg_capabilities() -> dict[str, Any]:
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    info: dict[str, Any] = {
        "found": bool(ffmpeg_path and ffprobe_path),
        "path": ffmpeg_path,
        "ffprobe_path": ffprobe_path,
        "version": None,
        "is_gpl": False,
        "filters": {
            "subtitles": False,
            "ass": False,
            "drawtext": False,
            "loudnorm": False,
        },
        "hw_encoders": [],
        "has_libx264": False,
    }
    if not ffmpeg_path:
        return info

    ver = _run_cmd([ffmpeg_path, "-version"])
    first_line = ver.stdout.splitlines()[0] if ver.stdout else ""
    info["version"] = first_line.strip()
    info["is_gpl"] = "--enable-gpl" in ver.stdout

    flt = _run_cmd([ffmpeg_path, "-hide_banner", "-filters"])
    for line in flt.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            name = parts[1]
            if name in info["filters"]:
                info["filters"][name] = True

    enc = _run_cmd([ffmpeg_path, "-hide_banner", "-encoders"])
    candidates = ("h264_nvenc", "h264_qsv", "h264_amf", "h264_videotoolbox", "h264_vaapi")
    for line in enc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            name = parts[1]
            if name == "libx264":
                info["has_libx264"] = True
            if name in candidates:
                info["hw_encoders"].append(name)

    return info


def system_doctor() -> dict[str, Any]:
    ram_gb = _detect_ram_gb()
    free_disk_gb = round(shutil.disk_usage(Path.cwd()).free / (1024**3), 2)
    ffmpeg_info = get_ffmpeg_capabilities()

    if ffmpeg_info["hw_encoders"] and (ram_gb or 0) >= 12:
        profile = "creator_gpu"
    elif (ram_gb or 0) >= 12:
        profile = "recommended"
    else:
        profile = "low_spec"

    return {
        "python_version": sys.version.split()[0],
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "ram_gb": ram_gb,
        "free_disk_gb": free_disk_gb,
        "ffmpeg": ffmpeg_info,
        "recommended_profile": profile,
    }


def _parse_rate(raw: str | None) -> float | None:
    if not raw or raw in ("0/0", "N/A"):
        return None
    try:
        frac = Fraction(raw)
        if frac.denominator == 0 or frac == 0:
            return None
        return round(float(frac), 3)
    except (ValueError, ZeroDivisionError):
        return None


def probe_media(path: str | Path) -> dict[str, Any]:
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise KlippoError("NOT_FOUND", f"Media file not found: {target}")
    if not target.is_file():
        raise KlippoError("VALIDATION_ERROR", f"Media path is not a file: {target}")

    ffprobe_path = shutil.which("ffprobe")
    if not ffprobe_path:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "ffprobe executable not found on PATH.",
            hint="Install ffmpeg/ffprobe.",
        )

    proc = _run_cmd(
        [
            ffprobe_path,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(target),
        ]
    )
    if proc.returncode != 0:
        raise KlippoError("FFMPEG_ERROR", f"ffprobe failed: {proc.stderr.strip()}")

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise KlippoError("FFMPEG_ERROR", f"Invalid ffprobe JSON output: {exc}") from exc

    streams = payload.get("streams", [])
    fmt = payload.get("format", {})

    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_sec = fmt.get("duration") or (vstream or {}).get("duration") or (astream or {}).get("duration")
    duration_ms = int(round(float(duration_sec) * 1000)) if duration_sec else 0

    fps: float | None = None
    is_vfr = False
    width: int | None = None
    height: int | None = None
    rotation = 0
    video_codec: str | None = None
    pix_fmt: str | None = None

    if vstream:
        width = int(vstream["width"]) if vstream.get("width") else None
        height = int(vstream["height"]) if vstream.get("height") else None
        video_codec = vstream.get("codec_name")
        pix_fmt = vstream.get("pix_fmt")
        avg_fps = _parse_rate(vstream.get("avg_frame_rate"))
        r_fps = _parse_rate(vstream.get("r_frame_rate"))
        fps = avg_fps or r_fps
        if avg_fps and r_fps and abs(avg_fps - r_fps) > 0.05:
            is_vfr = True
        tags = vstream.get("tags") or {}
        if "rotate" in tags:
            try:
                rotation = int(round(float(tags["rotate"])))
            except (TypeError, ValueError):
                rotation = 0
        if rotation == 0:
            for side in vstream.get("side_data_list") or []:
                if not isinstance(side, dict):
                    continue
                if "rotation" in side and side.get("rotation") is not None:
                    try:
                        rotation = int(round(float(side["rotation"])))
                        break
                    except (TypeError, ValueError):
                        continue

    sample_rate = int(astream["sample_rate"]) if astream and astream.get("sample_rate") else None
    channels = int(astream["channels"]) if astream and astream.get("channels") else None
    audio_codec = astream.get("codec_name") if astream else None

    return {
        "path": str(target),
        "duration_ms": duration_ms,
        "width": width,
        "height": height,
        "fps": fps,
        "is_vfr": is_vfr,
        "rotation": rotation,
        "video_codec": video_codec,
        "pix_fmt": pix_fmt,
        "has_audio": astream is not None,
        "audio_codec": audio_codec,
        "sample_rate": sample_rate,
        "channels": channels,
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_imported_asset(
    project_dir: Path,
    source_path: str,
    *,
    asset_id: str,
    mode: str = "reference",
    role: str = "primary",
) -> MediaAsset:
    if mode not in ("reference", "copy"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid import mode: {mode!r}. Use 'reference' or 'copy'.")
    if role not in ("primary", "broll", "music", "sfx", "image"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid asset role: {role!r}.")

    src = Path(source_path).expanduser().resolve()
    probe = probe_media(src)
    digest = sha256_file(src)

    if mode == "copy":
        media_dir = project_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        dest = ensure_within(project_dir, media_dir / src.name)
        if src != dest:
            shutil.copy2(src, dest)
        stored_path = str(dest.relative_to(project_dir.resolve()))
    else:
        stored_path = str(src)

    return MediaAsset(
        asset_id=asset_id,
        role=role,  # type: ignore[arg-type]
        path=stored_path,
        mode=mode,  # type: ignore[arg-type]
        sha256=digest,
        duration_ms=probe["duration_ms"],
        width=probe["width"],
        height=probe["height"],
        fps=probe["fps"],
        is_vfr=probe["is_vfr"],
        rotation=probe["rotation"],
        has_audio=probe["has_audio"],
        sample_rate=probe["sample_rate"],
        channels=probe["channels"],
    )

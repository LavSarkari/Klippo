"""YouTube & local MP3/video ingestion and analysis for Klippo repurposing workflows.

Designed for both local desktops and remote Antigravity VMs (e.g., mobile workflows):
- Uses ``yt-dlp`` (when installed or via ``uvx``) for metadata, subtitle, audio, or video fetch.
- Never bypasses CAPTCHAs or bot checks: if YouTube blocks a cloud/VM IP with HTTP 403
  or a JS/sign-in challenge, raises a structured ``UPSTREAM_BLOCKED`` error with an
  actionable fallback hint prompting the user to upload the ``.mp3``/``.mp4`` or paste
  the transcript directly.
- ``analyze_media_for_repurpose`` probes any local MP3/M4A/WAV/MP4, runs silence detection
  and optional ``faster-whisper`` transcription, and computes pacing/WPM metrics ready
  for summarizing, rewriting tone, translating, re-voicing, and re-rendering.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from klippo.envelope import KlippoError, ensure_within
from klippo.intel import detect_silences
from klippo.media import probe_media
from klippo.project import import_media
from klippo.transcribe import transcribe_asset

_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
        "www.youtu.be",
        "music.youtube.com",
    }
)
_BLOCK_PATTERNS = re.compile(
    r"(HTTP Error 403|Forbidden|Sign in to confirm|bot|CAPTCHA|challenge solving failed|rate-limit)",
    re.IGNORECASE,
)


def validate_youtube_url(url: str) -> str:
    """Validate that url is an http(s) YouTube URL (prevents arbitrary SSRF/flags)."""
    raw = str(url or "").strip()
    if not raw or raw.startswith("-"):
        raise KlippoError("VALIDATION_ERROR", f"Invalid YouTube URL: '{url}'.")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Unsupported URL scheme '{parsed.scheme}'. Use https://youtube.com or https://youtu.be.",
        )
    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Host '{host}' is not a supported YouTube domain.",
            hint="Pass a youtube.com or youtu.be link, or import a local file via klippo_media_import.",
        )
    return raw


def _yt_dlp_cmd() -> list[str]:
    """Return executable command prefix for yt-dlp (direct binary or uvx fallback)."""
    direct = shutil.which("yt-dlp")
    if direct:
        return [direct]
    uvx = shutil.which("uvx")
    if uvx:
        return [uvx, "yt-dlp"]
    raise KlippoError(
        "DEPENDENCY_MISSING",
        "yt-dlp is not installed and uvx is not on PATH.",
        recoverable=True,
        hint="Install optional ingest extra: uv sync --extra ingest (or uv pip install 'klippo[ingest]').",
    )


def fetch_youtube_media(
    url: str,
    out_dir: str | Path,
    *,
    mode: str = "audio",
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """Fetch metadata, audio-only, or video from a YouTube URL via yt-dlp.

    Modes:
      - ``"metadata"``: JSON title, duration, uploader, description (no media download).
      - ``"audio"`` (default): best audio-only stream (``.m4a`` / ``.webm`` / ``.mp3``).
      - ``"video"``: MP4 video + audio up to 1080p.
    """
    clean_url = validate_youtube_url(url)
    if mode not in ("metadata", "audio", "video"):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Invalid mode '{mode}'. Use 'metadata', 'audio', or 'video'.",
        )

    target_dir = Path(out_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    base_cmd = _yt_dlp_cmd()

    # Pass node runtime automatically if present (helps yt-dlp format discovery)
    js_args = ["--js-runtimes", "node"] if shutil.which("node") else []

    if mode == "metadata":
        cmd = [*base_cmd, *js_args, "--no-playlist", "--dump-single-json", "--skip-download", clean_url]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        except subprocess.TimeoutExpired as exc:
            raise KlippoError("TIMEOUT", f"yt-dlp metadata fetch timed out after {timeout_sec}s.") from exc
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[-500:]
            code = "UPSTREAM_BLOCKED" if _BLOCK_PATTERNS.search(err) else "INGEST_ERROR"
            raise KlippoError(
                code,
                f"yt-dlp failed fetching metadata: {err}",
                recoverable=True,
                hint="Upload the .mp3/.mp4 directly or paste the transcript text to continue.",
            )
        info = json.loads(proc.stdout)
        return {
            "mode": "metadata",
            "url": clean_url,
            "id": info.get("id"),
            "title": info.get("title"),
            "uploader": info.get("uploader"),
            "duration_sec": info.get("duration"),
            "view_count": info.get("view_count"),
            "description": (info.get("description") or "")[:800],
            "subtitles_available": sorted(list((info.get("subtitles") or {}).keys()))[:20],
            "auto_captions_available": sorted(list((info.get("automatic_captions") or {}).keys()))[:20],
        }

    # Media download (audio or video)
    out_tmpl = str(target_dir / "yt_%(id)s.%(ext)s")
    if mode == "audio":
        fmt_args = ["-f", "bestaudio[ext=m4a]/bestaudio"]
    else:
        fmt_args = ["-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"]

    before = set(p.resolve() for p in target_dir.glob("yt_*"))
    cmd = [*base_cmd, *js_args, "--no-playlist", *fmt_args, "-o", out_tmpl, "--print", "after_move:filepath", clean_url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired as exc:
        raise KlippoError("TIMEOUT", f"yt-dlp {mode} download timed out after {timeout_sec}s.") from exc

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[-600:]
        if _BLOCK_PATTERNS.search(err):
            raise KlippoError(
                "UPSTREAM_BLOCKED",
                f"YouTube blocked direct {mode} download from this environment (common on cloud/VM IPs).",
                recoverable=True,
                hint="Ask the user to upload the .mp3/.m4a/.mp4 file directly or paste the transcript text, then run klippo_media_analyze.",
            )
        raise KlippoError(
            "INGEST_ERROR",
            f"yt-dlp {mode} download failed: {err}",
            recoverable=True,
            hint="Verify the URL is public and try again, or upload the local audio/video file.",
        )

    # Locate downloaded file
    printed = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    downloaded: Path | None = None
    if printed and Path(printed[-1]).is_file():
        downloaded = Path(printed[-1]).resolve()
    else:
        after = sorted(set(p.resolve() for p in target_dir.glob("yt_*")) - before)
        if after:
            downloaded = after[-1]

    if downloaded is None or not downloaded.is_file():
        raise KlippoError(
            "INGEST_ERROR",
            "yt-dlp exited 0 but no downloaded media file was found.",
            recoverable=True,
            hint="Try uploading the audio/video file directly.",
        )

    ensure_within(target_dir, downloaded)
    meta = probe_media(str(downloaded))
    return {
        "mode": mode,
        "url": clean_url,
        "path": str(downloaded),
        "size_bytes": downloaded.stat().st_size,
        "duration_ms": meta["duration_ms"],
        "has_audio": meta["has_audio"],
        "width": meta.get("width"),
        "height": meta.get("height"),
    }


def analyze_media_for_repurpose(
    project_dir: str | Path,
    source_path: str | Path,
    *,
    model_size: str = "auto",
    language: str | None = None,
    min_silence_ms: int = 450,
    run_transcribe: bool = True,
) -> dict[str, Any]:
    """Import a local MP3/M4A/WAV/MP4 and return transcript + pacing metrics for remixing.

    Output is designed for agents to:
    1. Summarize the original content.
    2. Rewrite tone/hook/script.
    3. Translate into another language (and re-voice with TTS or user upload).
    4. Republish in any of Klippo's 10 styles.
    """
    pdir = Path(project_dir).expanduser().resolve()
    src = Path(source_path).expanduser().resolve()
    if not src.exists():
        raise KlippoError("NOT_FOUND", f"Source media not found: {src}")

    role = "primary" if src.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm") else "music"
    tl, asset = import_media(str(pdir), str(src), mode="reference", role=role)
    asset_id = asset["asset_id"]
    dur_ms = int(asset["duration_ms"])
    warnings: list[str] = []

    silence_info: dict[str, Any] | None = None
    silence_ratio = 0.0
    if asset.get("has_audio") and dur_ms > 0:
        try:
            silence_info = detect_silences(src, dur_ms, min_silence_ms=min_silence_ms)
            silence_ratio = round(float(silence_info["removable_silence_ms"]) / float(dur_ms), 3)
        except Exception as exc:
            warnings.append(f"Silence detection skipped: {exc}")

    transcript_text = ""
    word_count = 0
    wpm = 0.0
    detected_lang = language
    if run_transcribe and asset.get("has_audio"):
        try:
            tr = transcribe_asset(str(pdir), asset_id, model_size=model_size, language=language)
            words = tr.get("words") or []
            word_count = int(tr.get("word_count") or len(words))
            transcript_text = str(tr.get("full_text") or " ".join(str(w.get("text", "")) for w in words)).strip()
            detected_lang = tr.get("language") or detected_lang
            if dur_ms > 0 and word_count > 0:
                wpm = round(word_count / (dur_ms / 60000.0), 1)
        except Exception as exc:
            warnings.append(f"Transcription skipped: {exc}")

    pace_label = "fast" if wpm >= 165 else "medium" if wpm >= 120 else "calm" if wpm > 0 else "unknown"
    return {
        "project_dir": str(pdir),
        "asset_id": asset_id,
        "source_path": str(src),
        "duration_ms": dur_ms,
        "has_audio": bool(asset.get("has_audio")),
        "language": detected_lang,
        "word_count": word_count,
        "wpm": wpm,
        "pace_label": pace_label,
        "silence_ratio": silence_ratio,
        "removable_silence_ms": silence_info["removable_silence_ms"] if silence_info else 0,
        "full_text": transcript_text,
        "warnings": warnings,
        "repurpose_options": [
            "summarize",
            "rewrite_tone",
            "translate_and_revoice",
            "apply_klippo_style",
            "extract_audio_only",
        ],
        "revision": tl.revision,
    }

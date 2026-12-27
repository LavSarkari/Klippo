"""Local speech-to-text transcription and paginated transcript reader.

Uses ``faster-whisper`` (MIT, CTranslate2) lazily via the optional ``[asr]`` extra.
Full word-level transcripts are persisted to ``<project>/transcripts/<asset_id>.json``
so ``timeline.json`` remains compact and safely under MCP payload limits.
"""

from __future__ import annotations

import gc
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError, ensure_within
from klippo.media import system_doctor
from klippo.project import _persist_timeline, load_timeline


def _extract_wav_16k(ffmpeg: str, media_path: Path, wav_path: Path) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, shell=False, timeout=180)
    if res.returncode != 0:
        raise KlippoError(
            "FFMPEG_ERROR",
            f"Audio extraction failed: {(res.stderr or '').strip()[:400]}",
        )


def _select_model_size(requested: str) -> str:
    if requested and requested != "auto":
        return requested
    info = system_doctor()
    ram = float(info.get("ram_gb") or 8.0)
    if ram < 12.0:
        return "base"
    if info.get("recommended_profile") == "creator_gpu":
        return "small"
    return "small"


def _write_transcript_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tr_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def transcribe_asset(
    project_dir: str | Path,
    asset_id: str,
    model_size: str = "auto",
    language: str | None = None,
) -> dict[str, Any]:
    """Extract 16kHz mono audio and transcribe with faster-whisper word timestamps."""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError as exc:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "faster-whisper is not installed in this environment.",
            recoverable=True,
            hint="Install the optional ASR extra: uv pip install 'klippo[asr]'",
        ) from exc

    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    asset = tl.asset_map().get(asset_id)
    if asset is None:
        raise KlippoError("NOT_FOUND", f"Asset '{asset_id}' not found in timeline.")
    if not asset.has_audio:
        raise KlippoError("VALIDATION_ERROR", f"Asset '{asset_id}' has no audio stream.")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")

    media_path = (
        Path(asset.path)
        if asset.mode == "reference"
        else ensure_within(pdir, pdir / asset.path)
    )
    wav_path = pdir / ".cache" / "audio" / f"{asset_id}_16k.wav"
    _extract_wav_16k(ffmpeg, media_path, wav_path)

    chosen = _select_model_size(model_size)
    model = None
    words: list[dict[str, Any]] = []
    segments_out: list[dict[str, Any]] = []
    detected_lang = language or "unknown"

    try:
        model = WhisperModel(chosen, device="auto", compute_type="int8")
        seg_iter, info = model.transcribe(
            str(wav_path),
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )
        detected_lang = getattr(info, "language", detected_lang) or detected_lang
        w_idx = 1
        for seg in seg_iter:
            seg_word_ids: list[str] = []
            for w in getattr(seg, "words", None) or []:
                text = (w.word or "").strip()
                if not text:
                    continue
                wid = f"w_{w_idx:04d}"
                w_idx += 1
                start_ms = max(0, int(round(float(w.start) * 1000)))
                end_ms = max(start_ms + 10, int(round(float(w.end) * 1000)))
                conf = float(getattr(w, "probability", 1.0) or 1.0)
                words.append(
                    {
                        "word_id": wid,
                        "text": text,
                        "start_ms": start_ms,
                        "end_ms": end_ms,
                        "confidence": round(conf, 3),
                    }
                )
                seg_word_ids.append(wid)
            segments_out.append(
                {
                    "text": (seg.text or "").strip(),
                    "start_ms": max(0, int(round(float(seg.start) * 1000))),
                    "end_ms": max(0, int(round(float(seg.end) * 1000))),
                    "word_ids": seg_word_ids,
                }
            )
    finally:
        # Release model RAM immediately for 8 GB laptop safety
        del model
        gc.collect()
        try:
            wav_path.unlink(missing_ok=True)
        except OSError:
            pass

    rel_path = f"transcripts/{asset_id}.json"
    out_path = pdir / rel_path
    payload = {
        "schema_version": "1.0",
        "asset_id": asset_id,
        "provider": "faster_whisper",
        "model_size": chosen,
        "language": detected_lang,
        "duration_ms": asset.duration_ms,
        "word_count": len(words),
        "segments": segments_out,
        "words": words,
    }
    _write_transcript_atomic(out_path, payload)

    # Record transcript_path reference on asset (keep full words[] out of timeline.json)
    asset.transcript_path = rel_path
    _persist_timeline(pdir, tl, f"Attach transcript for {asset_id}", bump_revision=False)

    return {
        "asset_id": asset_id,
        "transcript_path": rel_path,
        "model_size": chosen,
        "language": detected_lang,
        "word_count": len(words),
        "duration_ms": asset.duration_ms,
    }


def load_transcript(project_dir: str | Path, asset_id: str) -> dict[str, Any]:
    pdir = Path(project_dir).expanduser().resolve()
    tpath = pdir / "transcripts" / f"{asset_id}.json"
    if not tpath.exists():
        raise KlippoError(
            "NOT_FOUND",
            f"Transcript for '{asset_id}' not found.",
            hint="Run klippo_transcribe_start first or write transcripts/<asset_id>.json.",
        )
    return json.loads(tpath.read_text(encoding="utf-8"))


def read_transcript(
    project_dir: str | Path,
    asset_id: str,
    offset_word: int = 0,
    limit_words: int = 300,
    include_timestamps: bool = True,
    fmt: str = "compact",
) -> dict[str, Any]:
    """Return a paginated, token-budgeted slice of a stored transcript."""
    data = load_transcript(project_dir, asset_id)
    words = data.get("words", [])
    start = max(0, int(offset_word))
    limit = max(1, min(1000, int(limit_words)))
    sliced = words[start : start + limit]

    if fmt == "json":
        return {
            "asset_id": asset_id,
            "language": data.get("language"),
            "total_words": len(words),
            "offset_word": start,
            "returned_words": len(sliced),
            "words": sliced,
        }

    lines: list[str] = []
    for w in sliced:
        if include_timestamps:
            lines.append(f"[{w['word_id']} {w['start_ms']}-{w['end_ms']}ms] {w['text']}")
        else:
            lines.append(f"[{w['word_id']}] {w['text']}")
    return {
        "asset_id": asset_id,
        "language": data.get("language"),
        "total_words": len(words),
        "offset_word": start,
        "returned_words": len(sliced),
        "text": "\n".join(lines),
    }

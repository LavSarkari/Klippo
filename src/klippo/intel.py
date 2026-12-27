"""Video & audio intelligence: silence detection and non-destructive cut planning.

Uses ``silero-vad`` (MIT) when installed via ``klippo[asr]``; automatically falls
back to FFmpeg's built-in ``silencedetect`` filter when Silero is unavailable.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError
from klippo.project import load_timeline
from klippo.transcribe import load_transcript

DEFAULT_FILLERS = frozenset({"um", "uh", "uhh", "erm", "er", "ah", "hmm"})
_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")


def detect_silences(
    media_path: str | Path,
    duration_ms: int,
    min_silence_ms: int = 350,
    speech_pad_ms: int = 120,
    noise_db: float = -32.0,
) -> dict[str, Any]:
    """Return speech and silence spans in ms. Falls back to FFmpeg silencedetect."""
    mpath = Path(media_path).expanduser().resolve()
    if not mpath.exists():
        raise KlippoError("NOT_FOUND", f"Media file not found: {mpath}")

    engine = "ffmpeg_silencedetect"
    raw_silences: list[tuple[int, int]] = []

    try:
        from silero_vad import get_speech_timestamps, load_silero_vad, read_audio  # type: ignore[import-not-found]

        model = load_silero_vad()
        wav = read_audio(str(mpath), sampling_rate=16000)
        speech_ts = get_speech_timestamps(
            wav,
            model,
            sampling_rate=16000,
            min_silence_duration_ms=min_silence_ms,
            speech_pad_ms=speech_pad_ms,
        )
        engine = "silero_vad"
        cursor = 0
        for st in speech_ts:
            s_ms = max(0, int(round(st["start"] * 1000 / 16000)))
            e_ms = min(duration_ms, int(round(st["end"] * 1000 / 16000)))
            if s_ms - cursor >= min_silence_ms:
                raw_silences.append((cursor, s_ms))
            cursor = max(cursor, e_ms)
        if duration_ms - cursor >= min_silence_ms:
            raw_silences.append((cursor, duration_ms))
    except ImportError:
        raw_silences = _ffmpeg_silencedetect(
            mpath, duration_ms, min_silence_ms=min_silence_ms, noise_db=noise_db
        )

    spans: list[dict[str, Any]] = []
    cursor = 0
    for s_ms, e_ms in sorted(raw_silences):
        # Preserve speech padding at boundaries so words aren't clipped
        adj_s = min(duration_ms, s_ms + speech_pad_ms) if s_ms > 0 else 0
        adj_e = max(0, e_ms - speech_pad_ms) if e_ms < duration_ms else duration_ms
        if adj_e - adj_s < min_silence_ms:
            continue
        if adj_s > cursor:
            spans.append({"start_ms": cursor, "end_ms": adj_s, "kind": "speech"})
        spans.append({"start_ms": adj_s, "end_ms": adj_e, "kind": "silence"})
        cursor = adj_e
    if cursor < duration_ms:
        spans.append({"start_ms": cursor, "end_ms": duration_ms, "kind": "speech"})

    removable = sum(sp["end_ms"] - sp["start_ms"] for sp in spans if sp["kind"] == "silence")
    return {
        "engine": engine,
        "duration_ms": duration_ms,
        "removable_silence_ms": removable,
        "spans": spans,
    }


def _ffmpeg_silencedetect(
    media_path: Path,
    duration_ms: int,
    min_silence_ms: int = 350,
    noise_db: float = -32.0,
) -> list[tuple[int, int]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")
    min_d = max(0.05, min_silence_ms / 1000.0)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(media_path),
        "-af",
        f"silencedetect=noise={noise_db:.1f}dB:d={min_d:.3f}",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, shell=False, timeout=120)
    if res.returncode != 0:
        raise KlippoError(
            "FFMPEG_ERROR",
            f"silencedetect failed: {(res.stderr or '').strip()[:300]}",
        )
    silences: list[tuple[int, int]] = []
    cur_start: int | None = None
    for line in (res.stderr or "").splitlines():
        ms = _SILENCE_START_RE.search(line)
        if ms:
            cur_start = max(0, int(round(float(ms.group(1)) * 1000)))
            continue
        me = _SILENCE_END_RE.search(line)
        if me and cur_start is not None:
            end_ms = min(duration_ms, int(round(float(me.group(1)) * 1000)))
            if end_ms > cur_start:
                silences.append((cur_start, end_ms))
            cur_start = None
    if cur_start is not None and duration_ms > cur_start:
        silences.append((cur_start, duration_ms))
    return silences


def _norm_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _merge_ranges(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return []
    ordered = sorted(items, key=lambda r: (int(r["start_ms"]), int(r["end_ms"])))
    merged: list[dict[str, Any]] = [dict(ordered[0])]
    for cur in ordered[1:]:
        prev = merged[-1]
        if int(cur["start_ms"]) <= int(prev["end_ms"]):
            prev["end_ms"] = max(int(prev["end_ms"]), int(cur["end_ms"]))
            reasons = set(prev["reason"].split("+")) | set(cur["reason"].split("+"))
            prev["reason"] = "+".join(sorted(reasons))
            if cur.get("snippet"):
                prev["snippet"] = (prev.get("snippet", "") + " " + cur["snippet"]).strip()
        else:
            merged.append(dict(cur))
    return merged


def plan_cleanup(
    project_dir: str | Path,
    asset_id: str,
    remove_silences: bool = True,
    remove_fillers: bool = True,
    detect_retakes: bool = True,
    min_pause_ms: int = 400,
    fillers: list[str] | None = None,
    noise_db: float = -32.0,
) -> dict[str, Any]:
    """Build a dry-run cut plan (does NOT mutate timeline.json)."""
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    asset = tl.asset_map().get(asset_id)
    if asset is None:
        raise KlippoError("NOT_FOUND", f"Asset '{asset_id}' not found in timeline.")

    media_path = Path(asset.path) if asset.mode == "reference" else (pdir / asset.path)
    duration_ms = asset.duration_ms
    removed: list[dict[str, Any]] = []
    engine_used = "transcript_only"
    warnings: list[str] = []

    if remove_silences and asset.has_audio:
        vad = detect_silences(media_path, duration_ms, min_silence_ms=min_pause_ms, noise_db=noise_db)
        engine_used = vad["engine"]
        for sp in vad["spans"]:
            if sp["kind"] == "silence":
                removed.append(
                    {
                        "start_ms": sp["start_ms"],
                        "end_ms": sp["end_ms"],
                        "reason": "silence",
                        "snippet": "",
                    }
                )

    words: list[dict[str, Any]] = []
    try:
        tr = load_transcript(pdir, asset_id)
        words = tr.get("words", [])
    except KlippoError:
        if remove_fillers or detect_retakes:
            warnings.append("No transcript found; filler and retake detection skipped.")

    filler_set = {_norm_token(f) for f in fillers} if fillers else DEFAULT_FILLERS
    if remove_fillers and words:
        for w in words:
            tok = _norm_token(w.get("text", ""))
            if tok in filler_set:
                removed.append(
                    {
                        "start_ms": int(w["start_ms"]),
                        "end_ms": int(w["end_ms"]),
                        "reason": "filler",
                        "snippet": w.get("text", ""),
                    }
                )

    # Heuristic retake detection: repeated 3-word prefix within 8 seconds
    if detect_retakes and len(words) >= 6:
        norm_words = [_norm_token(w.get("text", "")) for w in words]
        i = 0
        while i + 3 <= len(words):
            trig = tuple(norm_words[i : i + 3])
            if not all(trig):
                i += 1
                continue
            found_j = None
            for j in range(i + 3, min(len(words) - 2, i + 25)):
                if int(words[j]["start_ms"]) - int(words[i]["start_ms"]) > 8000:
                    break
                if tuple(norm_words[j : j + 3]) == trig:
                    found_j = j
                    break
            if found_j is not None:
                removed.append(
                    {
                        "start_ms": int(words[i]["start_ms"]),
                        "end_ms": int(words[found_j]["start_ms"]),
                        "reason": "retake",
                        "snippet": " ".join(w["text"] for w in words[i:found_j]),
                    }
                )
                i = found_j
            else:
                i += 1

    merged_removed = _merge_ranges(removed)
    kept: list[dict[str, Any]] = []
    cursor = 0
    for r in merged_removed:
        s, e = int(r["start_ms"]), int(r["end_ms"])
        if s > cursor:
            kept.append({"start_ms": cursor, "end_ms": s})
        cursor = max(cursor, e)
    if cursor < duration_ms:
        kept.append({"start_ms": cursor, "end_ms": duration_ms})

    after_ms = sum(k["end_ms"] - k["start_ms"] for k in kept)
    saved_ms = max(0, duration_ms - after_ms)
    saved_pct = round((saved_ms / duration_ms) * 100.0, 1) if duration_ms > 0 else 0.0

    return {
        "asset_id": asset_id,
        "silence_engine": engine_used,
        "before_ms": duration_ms,
        "after_ms": after_ms,
        "time_saved_ms": saved_ms,
        "time_saved_pct": saved_pct,
        "removed_ranges": merged_removed,
        "kept_ranges": kept,
        "warnings": warnings,
    }

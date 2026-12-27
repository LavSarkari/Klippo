"""Generate word-level caption blocks from stored transcripts mapped onto timeline clips."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError
from klippo.models import CaptionClip, VideoClip
from klippo.project import _ensure_track, _persist_timeline, load_timeline
from klippo.transcribe import load_transcript

_CLAUSE_BREAK_RE = re.compile(r"[.!?,;:]+[\"'”’\)\]]*$")
_NUMBER_OR_CURRENCY_RE = re.compile(r"([$€£¥₹]|%|\d)")
_EMPHASIS_WORDS = frozenset(
    {
        "never",
        "always",
        "secret",
        "actually",
        "exact",
        "exactly",
        "only",
        "best",
        "worst",
        "free",
        "zero",
        "stop",
        "wait",
        "huge",
        "massive",
        "fast",
        "fastest",
        "first",
        "last",
        "real",
        "truth",
        "why",
        "how",
        "now",
        "today",
        "instantly",
        "everything",
        "nothing",
        "every",
        "million",
        "billion",
        "thousand",
        "double",
        "triple",
        "important",
        "critical",
        "broken",
        "mistake",
        "hack",
        "fix",
        "build",
        "ship",
        "launch",
        "grow",
        "money",
        "profit",
        "revenue",
        "viral",
        "key",
        "power",
        "system",
        "ai",
        "pro",
    }
)


def _is_accent_word(raw_text: str) -> bool:
    """Detect words worthy of emphasis highlight: numbers, currency, %, ALL-CAPS, strong keywords."""
    cleaned = raw_text.strip()
    if not cleaned:
        return False
    if _NUMBER_OR_CURRENCY_RE.search(cleaned):
        return True
    alpha = re.sub(r"[^A-Za-z]", "", cleaned)
    if len(alpha) >= 2 and alpha.isupper():
        return True
    lower = alpha.lower()
    return lower in _EMPHASIS_WORDS


def _chunk_words_by_punctuation(
    mapped_words: list[dict[str, Any]],
    max_words: int,
) -> list[list[dict[str, Any]]]:
    """Group mapped words into readable phrases, breaking on punctuation before max_words."""
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for w in mapped_words:
        current.append(w)
        raw_t = str(w.get("_raw_text", w.get("text", "")))
        ends_clause = bool(_CLAUSE_BREAK_RE.search(raw_t.strip()))
        if len(current) >= max_words or ends_clause:
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    # Strip internal helper key before serializing
    for chunk in chunks:
        for w in chunk:
            w.pop("_raw_text", None)
    return chunks


def generate_captions_from_transcript(
    project_dir: str | Path,
    asset_id: str,
    *,
    preset_id: str = "karaoke_gold",
    max_words: int = 3,
    uppercase: bool = False,
    replace: bool = True,
) -> dict[str, Any]:
    """Map transcript words onto active timeline video clips and add caption blocks."""
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    tr = load_transcript(pdir, asset_id)
    words = tr.get("words", [])
    if not words:
        raise KlippoError("VALIDATION_ERROR", f"Transcript for '{asset_id}' has no words.")

    vtrk = tl.get_track("video")
    if not vtrk or not vtrk.clips:
        raise KlippoError("VALIDATION_ERROR", "Cannot generate captions: video track has no clips.")

    matching_clips = [
        VideoClip.model_validate(c)
        for c in sorted(vtrk.clips, key=lambda x: int(x["tl_start_ms"]))
        if c.get("asset_id") == asset_id
    ]
    if not matching_clips:
        raise KlippoError("VALIDATION_ERROR", f"No video clips reference asset '{asset_id}'.")

    # Project source words onto timeline timestamps for each kept clip
    mapped_words: list[dict[str, Any]] = []
    for clip in matching_clips:
        for w in words:
            ws = int(w["start_ms"])
            we = int(w["end_ms"])
            if we <= clip.src_in_ms or ws >= clip.src_out_ms:
                continue
            clipped_s = max(ws, clip.src_in_ms)
            clipped_e = min(we, clip.src_out_ms)
            tl_s = clip.tl_start_ms + int(round((clipped_s - clip.src_in_ms) / clip.speed))
            tl_e = clip.tl_start_ms + int(round((clipped_e - clip.src_in_ms) / clip.speed))
            if tl_e <= tl_s:
                tl_e = tl_s + 10
            raw_text = str(w.get("text", "")).strip()
            if not raw_text:
                continue
            text = raw_text.upper() if uppercase else raw_text
            mapped_words.append(
                {
                    "word_id": str(w["word_id"]),
                    "text": text,
                    "start_ms": tl_s,
                    "end_ms": tl_e,
                    "accent": _is_accent_word(raw_text),
                    "_raw_text": raw_text,
                }
            )

    if not mapped_words:
        raise KlippoError("VALIDATION_ERROR", "No transcript words fall within active clip ranges.")

    group_size = max(1, min(8, int(max_words)))
    chunks = _chunk_words_by_punctuation(mapped_words, group_size)

    # Determine default caption vertical position from style.caption_style if set
    cap_style = tl.style.caption_style if isinstance(tl.style.caption_style, dict) else {}
    pos_name = str(cap_style.get("position", "bottom")).lower()
    y_norm = {"top": 0.16, "center": 0.50, "middle": 0.50, "bottom": 0.78}.get(pos_name, 0.78)

    ctrk = _ensure_track(tl, "captions")
    ctrk.preset_id = preset_id
    if replace:
        ctrk.clips = []

    base_idx = len(ctrk.clips)
    new_clips: list[dict[str, Any]] = []
    accent_count = 0
    for i, chunk in enumerate(chunks):
        accent_count += sum(1 for w in chunk if w.get("accent"))
        cap = CaptionClip(
            clip_id=f"cap_{base_idx + i + 1:03d}",
            tl_start_ms=chunk[0]["start_ms"],
            tl_end_ms=max(chunk[0]["start_ms"] + 50, chunk[-1]["end_ms"]),
            position={"x": 0.5, "y": y_norm},
            words=chunk,  # type: ignore[arg-type]
        )
        new_clips.append(cap.model_dump())

    ctrk.clips.extend(new_clips)
    summary = f"Generate {len(new_clips)} {preset_id} caption block(s) from {asset_id}"
    new_tl = _persist_timeline(pdir, tl, summary, bump_revision=True)
    return {
        "asset_id": asset_id,
        "preset_id": preset_id,
        "replaced_existing": replace,
        "caption_blocks_added": len(new_clips),
        "words_mapped": len(mapped_words),
        "accent_words": accent_count,
        "changed_counts": {"captions_added": len(new_clips)},
        "new_revision": new_tl.revision,
    }

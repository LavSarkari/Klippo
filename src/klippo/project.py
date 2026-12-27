"""Project lifecycle, atomic timeline persistence, ops, and undo/redo history."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError, ensure_within
from klippo.media import build_imported_asset
from klippo.models import (
    Canvas,
    CaptionClip,
    CaptionWord,
    ColorGrade,
    Timeline,
    Track,
    VideoClip,
    validate_timeline_invariants,
)

ASPECT_CANVAS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _timeline_path(project_dir: Path) -> Path:
    return project_dir / "timeline.json"


def _history_index_path(project_dir: Path) -> Path:
    return project_dir / "history" / "index.json"


def _snapshot_path(project_dir: Path, revision: int) -> Path:
    return project_dir / "history" / f"rev_{revision:04d}.json"


def _save_snapshot(project_dir: Path, tl: Timeline, summary: str, *, clear_redo: bool = True) -> None:
    hist_dir = project_dir / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(_snapshot_path(project_dir, tl.revision), tl.model_dump(mode="json"))

    idx_path = _history_index_path(project_dir)
    if idx_path.exists():
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    else:
        idx = {"current_revision": tl.revision, "entries": []}

    entries: list[dict[str, Any]] = idx.get("entries", [])
    if clear_redo:
        entries = [e for e in entries if e["revision"] < tl.revision]
        # Clean up stale redo snapshots beyond current revision
        for snap in hist_dir.glob("rev_*.json"):
            try:
                rev_num = int(snap.stem.split("_")[1])
                if rev_num > tl.revision:
                    snap.unlink()
            except (IndexError, ValueError, OSError):
                pass
    entries.append({"revision": tl.revision, "summary": summary, "timestamp": _now_iso()})
    idx = {"current_revision": tl.revision, "entries": entries}
    _atomic_write_json(idx_path, idx)


def load_timeline(project_dir: str | Path) -> Timeline:
    pdir = Path(project_dir).expanduser().resolve()
    tpath = _timeline_path(pdir)
    if not tpath.exists():
        raise KlippoError("NOT_FOUND", f"timeline.json not found in {pdir}")
    data = json.loads(tpath.read_text(encoding="utf-8"))
    return Timeline.model_validate(data)


def _persist_timeline(project_dir: Path, tl: Timeline, summary: str, *, bump_revision: bool = True) -> Timeline:
    validate_timeline_invariants(tl)
    if bump_revision:
        tl.revision += 1
    tl.updated_at = _now_iso()
    _atomic_write_json(_timeline_path(project_dir), tl.model_dump(mode="json"))
    _save_snapshot(project_dir, tl, summary, clear_redo=True)
    return tl


def create_project(
    project_dir: str,
    name: str,
    *,
    aspect_ratio: str = "9:16",
    fps: float = 30.0,
) -> Timeline:
    if aspect_ratio not in ASPECT_CANVAS:
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Unsupported aspect_ratio '{aspect_ratio}'. Choose from {sorted(ASPECT_CANVAS)}.",
        )
    if fps <= 0:
        raise KlippoError("VALIDATION_ERROR", "fps must be > 0.")

    pdir = Path(project_dir).expanduser().resolve()
    for sub in ("media", "renders", "qa", "history"):
        (pdir / sub).mkdir(parents=True, exist_ok=True)

    width, height = ASPECT_CANVAS[aspect_ratio]
    now = _now_iso()
    tl = Timeline(
        schema_version="1.0",
        project_id=f"proj_{uuid.uuid4().hex[:8]}",
        name=name,
        created_at=now,
        updated_at=now,
        revision=0,
        canvas=Canvas(width=width, height=height, fps=fps),
        tracks=[
            Track(track_id="trk_video_main", type="video", z_index=10, clips=[]),
            Track(track_id="trk_captions", type="captions", z_index=40, preset_id="editorial_accent_v1", clips=[]),
        ],
    )
    validate_timeline_invariants(tl)
    _atomic_write_json(_timeline_path(pdir), tl.model_dump(mode="json"))
    _save_snapshot(pdir, tl, f"Created project '{name}'", clear_redo=True)
    return tl


def import_media(
    project_dir: str,
    source_path: str,
    *,
    mode: str = "reference",
    role: str = "primary",
) -> tuple[Timeline, dict[str, Any]]:
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    next_num = len(tl.assets) + 1
    asset_id = f"ast_{next_num:02d}"
    asset = build_imported_asset(pdir, source_path, asset_id=asset_id, mode=mode, role=role)
    tl.assets.append(asset)
    tl = _persist_timeline(pdir, tl, f"Imported media {asset_id} ({Path(source_path).name})")
    return tl, asset.model_dump(mode="json")


def _ensure_track(tl: Timeline, track_type: str) -> Track:
    trk = tl.get_track(track_type)
    if trk is None:
        z_map = {"video": 10, "graphics": 15, "captions": 40, "audio": 0}
        trk = Track(
            track_id=f"trk_{track_type}_main",
            type=track_type,  # type: ignore[arg-type]
            z_index=z_map.get(track_type, 10),
            clips=[],
        )
        tl.tracks.append(trk)
    return trk


def _repack_video_track(trk: Track) -> None:
    cursor = 0
    clips = sorted(trk.clips, key=lambda c: (int(c["tl_start_ms"]), int(c["tl_end_ms"])))
    for c in clips:
        speed = float(c.get("speed", 1.0))
        dur = max(1, int(round((int(c["src_out_ms"]) - int(c["src_in_ms"])) / speed)))
        c["tl_start_ms"] = cursor
        c["tl_end_ms"] = cursor + dur
        cursor += dur
    trk.clips = clips


def _apply_cut_ranges(tl: Timeline, ranges: list[dict[str, Any]]) -> int:
    normalized: list[tuple[int, int]] = []
    for r in ranges:
        s = int(r["start_ms"])
        e = int(r["end_ms"])
        if e <= s or s < 0:
            raise KlippoError("VALIDATION_ERROR", f"Invalid cut range: start_ms={s}, end_ms={e}")
        normalized.append((s, e))
    normalized.sort()
    # Merge overlapping cut ranges
    merged: list[tuple[int, int]] = []
    for s, e in normalized:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    vtrk = _ensure_track(tl, "video")
    new_clips: list[dict[str, Any]] = []
    seq = 0
    for c in sorted(vtrk.clips, key=lambda x: int(x["tl_start_ms"])):
        cs, ce = int(c["tl_start_ms"]), int(c["tl_end_ms"])
        speed = float(c.get("speed", 1.0))
        src_in = int(c["src_in_ms"])
        keep_segments = [(cs, ce)]
        for rs, re in merged:
            next_segs: list[tuple[int, int]] = []
            for ks, ke in keep_segments:
                if re <= ks or rs >= ke:
                    next_segs.append((ks, ke))
                else:
                    if ks < rs:
                        next_segs.append((ks, rs))
                    if re < ke:
                        next_segs.append((re, ke))
            keep_segments = next_segs
        for idx, (ks, ke) in enumerate(keep_segments):
            if ke - ks <= 0:
                continue
            seg_src_in = src_in + int(round((ks - cs) * speed))
            seg_src_out = src_in + int(round((ke - cs) * speed))
            if seg_src_out <= seg_src_in:
                continue
            seg = dict(c)
            if len(keep_segments) > 1:
                seq += 1
                seg["clip_id"] = f"{c['clip_id']}_p{seq}"
            seg["src_in_ms"] = seg_src_in
            seg["src_out_ms"] = seg_src_out
            seg["tl_start_ms"] = ks
            seg["tl_end_ms"] = ke
            new_clips.append(seg)
    vtrk.clips = new_clips
    _repack_video_track(vtrk)
    return len(merged)


def apply_timeline_ops(
    project_dir: str,
    summary: str,
    ops: list[dict[str, Any]],
    *,
    expected_revision: int | None = None,
    dry_run: bool = False,
) -> tuple[Timeline, dict[str, int]]:
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    if expected_revision is not None and tl.revision != expected_revision:
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Revision mismatch: expected {expected_revision}, actual {tl.revision}.",
        )

    counts: dict[str, int] = {}
    assets = tl.asset_map()

    for raw_op in ops:
        op_type = raw_op.get("op") or raw_op.get("type")
        if not op_type:
            raise KlippoError("VALIDATION_ERROR", "Each operation requires an 'op' field.")
        counts[op_type] = counts.get(op_type, 0) + 1

        if op_type == "add_clip":
            vtrk = _ensure_track(tl, "video")
            asset_id = str(raw_op["asset_id"])
            asset = assets.get(asset_id)
            if asset is None:
                raise KlippoError("VALIDATION_ERROR", f"Unknown asset_id '{asset_id}'.")
            src_in = int(raw_op.get("src_in_ms", 0))
            src_out = int(raw_op.get("src_out_ms", asset.duration_ms))
            speed = float(raw_op.get("speed", 1.0))
            default_start = max((int(c["tl_end_ms"]) for c in vtrk.clips), default=0)
            tl_start = int(raw_op.get("tl_start_ms", default_start))
            tl_dur = int(round((src_out - src_in) / speed))
            tl_end = int(raw_op.get("tl_end_ms", tl_start + tl_dur))
            clip_id = str(raw_op.get("clip_id") or f"clp_{len(vtrk.clips) + 1:02d}")
            clip = VideoClip(
                clip_id=clip_id,
                asset_id=asset_id,
                tl_start_ms=tl_start,
                tl_end_ms=tl_end,
                src_in_ms=src_in,
                src_out_ms=src_out,
                speed=speed,
            )
            vtrk.clips.append(clip.model_dump(mode="json"))

        elif op_type == "trim_clip":
            vtrk = _ensure_track(tl, "video")
            clip_id = str(raw_op["clip_id"])
            target = next((c for c in vtrk.clips if c["clip_id"] == clip_id), None)
            if target is None:
                raise KlippoError("NOT_FOUND", f"Clip '{clip_id}' not found.")
            if "src_in_ms" in raw_op:
                target["src_in_ms"] = int(raw_op["src_in_ms"])
            if "src_out_ms" in raw_op:
                target["src_out_ms"] = int(raw_op["src_out_ms"])
            if "speed" in raw_op:
                target["speed"] = float(raw_op["speed"])
            _repack_video_track(vtrk)

        elif op_type == "cut_ranges":
            ranges = raw_op.get("ranges")
            if not isinstance(ranges, list) or not ranges:
                raise KlippoError("VALIDATION_ERROR", "cut_ranges requires a non-empty 'ranges' list.")
            _apply_cut_ranges(tl, ranges)

        elif op_type == "add_caption_block":
            ctrk = _ensure_track(tl, "captions")
            clip_id = str(raw_op.get("clip_id") or f"cap_{len(ctrk.clips) + 1:02d}")
            tl_start = int(raw_op.get("tl_start_ms", raw_op.get("start_ms", 0)))
            tl_end = int(raw_op.get("tl_end_ms", raw_op.get("end_ms", tl_start + 1000)))
            text = raw_op.get("text")
            words_raw = raw_op.get("words") or []
            words = [CaptionWord.model_validate(w) for w in words_raw]
            position = raw_op.get("position") or {"x": 0.5, "y": 0.78}
            cap = CaptionClip(
                clip_id=clip_id,
                tl_start_ms=tl_start,
                tl_end_ms=tl_end,
                position=position,
                text=text,
                words=words,
            )
            ctrk.clips.append(cap.model_dump(mode="json"))

        elif op_type == "set_color_grade":
            vtrk = _ensure_track(tl, "video")
            grade_data = {
                k: raw_op[k]
                for k in ("preset", "brightness", "contrast", "saturation", "lut_path")
                if k in raw_op
            }
            if "grade" in raw_op and isinstance(raw_op["grade"], dict):
                grade_data = {**raw_op["grade"], **grade_data}
            grade = ColorGrade.model_validate(grade_data)
            target_id = raw_op.get("clip_id")
            if target_id:
                target = next((c for c in vtrk.clips if c["clip_id"] == target_id), None)
                if target is None:
                    raise KlippoError("NOT_FOUND", f"Clip '{target_id}' not found.")
                target["color_grade"] = grade.model_dump(mode="json")
            else:
                for c in vtrk.clips:
                    c["color_grade"] = grade.model_dump(mode="json")

        else:
            raise KlippoError("VALIDATION_ERROR", f"Unsupported timeline op: '{op_type}'.")

    validate_timeline_invariants(tl)
    if not dry_run:
        tl = _persist_timeline(pdir, tl, summary)
    return tl, counts


def _step_history(project_dir: str, steps: int, direction: int) -> Timeline:
    if steps < 1:
        raise KlippoError("VALIDATION_ERROR", "steps must be >= 1.")
    pdir = Path(project_dir).expanduser().resolve()
    idx_path = _history_index_path(pdir)
    if not idx_path.exists():
        raise KlippoError("NOT_FOUND", "No history index found for project.")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    current = int(idx["current_revision"])
    target = current + (direction * steps)
    snap_path = ensure_within(pdir, _snapshot_path(pdir, target))
    if not snap_path.exists():
        label = "undo" if direction < 0 else "redo"
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Cannot {label} {steps} step(s) from revision {current}: target revision {target} does not exist.",
        )
    restored = Timeline.model_validate(json.loads(snap_path.read_text(encoding="utf-8")))
    validate_timeline_invariants(restored)
    _atomic_write_json(_timeline_path(pdir), restored.model_dump(mode="json"))
    idx["current_revision"] = target
    _atomic_write_json(idx_path, idx)
    return restored


def undo_history(project_dir: str, steps: int = 1) -> Timeline:
    return _step_history(project_dir, steps, direction=-1)


def redo_history(project_dir: str, steps: int = 1) -> Timeline:
    return _step_history(project_dir, steps, direction=1)

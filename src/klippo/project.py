"""Project lifecycle, atomic timeline persistence, ops, and undo/redo history."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterator

from klippo.envelope import KlippoError, ensure_within
from klippo.media import build_imported_asset
from klippo.models import (
    AudioClip,
    Canvas,
    CaptionClip,
    CaptionWord,
    ColorGrade,
    StyleConfig,
    Timeline,
    Track,
    Transform,
    VideoClip,
    validate_timeline_invariants,
)

ASPECT_CANVAS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}

_NTSC_FPS_MAP: dict[float, tuple[int, int]] = {
    23.976: (24000, 1001),
    23.98: (24000, 1001),
    29.97: (30000, 1001),
    59.94: (60000, 1001),
    119.88: (120000, 1001),
}

_TRAILING_INT_RE = re.compile(r"(\d+)$")


def _fps_to_rational(fps: float) -> tuple[int, int]:
    """Derive exact rational (fps_num, fps_den) from a float frame rate."""
    for target, pair in _NTSC_FPS_MAP.items():
        if abs(fps - target) < 0.015:
            return pair
    if abs(fps - round(fps)) < 1e-4:
        return int(round(fps)) * 1000, 1000
    frac = Fraction(fps).limit_denominator(1001)
    return int(frac.numerator), int(frac.denominator)


def _next_id(existing_ids: list[str], prefix: str) -> str:
    max_n = 0
    for eid in existing_ids:
        if not eid.startswith(f"{prefix}_"):
            continue
        m = _TRAILING_INT_RE.search(eid)
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"{prefix}_{max_n + 1:02d}"


@contextmanager
def _timeline_lock(project_dir: Path) -> Iterator[None]:
    """Advisory file lock (.timeline.lock) around atomic timeline mutations."""
    project_dir.mkdir(parents=True, exist_ok=True)
    lock_path = project_dir / ".timeline.lock"
    fh = open(lock_path, "a+", encoding="utf-8")
    locked_kind: str | None = None
    try:
        try:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            locked_kind = "fcntl"
        except (ImportError, OSError):
            try:
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                locked_kind = "msvcrt"
            except (ImportError, OSError):
                locked_kind = None
        yield
    finally:
        try:
            if locked_kind == "fcntl":
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            elif locked_kind == "msvcrt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        fh.close()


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
    fps_num, fps_den = _fps_to_rational(fps)
    now = _now_iso()
    tl = Timeline(
        schema_version="1.0",
        project_id=f"proj_{uuid.uuid4().hex[:8]}",
        name=name,
        created_at=now,
        updated_at=now,
        revision=0,
        canvas=Canvas(width=width, height=height, fps=fps, fps_num=fps_num, fps_den=fps_den),
        tracks=[
            Track(track_id="trk_video_main", type="video", z_index=10, clips=[]),
            Track(track_id="trk_captions", type="captions", z_index=40, preset_id="editorial_accent_v1", clips=[]),
        ],
    )
    validate_timeline_invariants(tl)
    with _timeline_lock(pdir):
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
    with _timeline_lock(pdir):
        tl = load_timeline(pdir)
        asset_id = _next_id([a.asset_id for a in tl.assets], "ast")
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


def _ensure_graphics_track(tl: Timeline, *, render_behind_subject: bool = False) -> Track:
    target_z = 15 if render_behind_subject else 30
    for trk in tl.tracks:
        if trk.type == "graphics" and bool(trk.render_behind_subject) == bool(render_behind_subject):
            return trk
    track_id = "trk_graphics_behind" if render_behind_subject else "trk_graphics_fg"
    trk = Track(
        track_id=track_id,
        type="graphics",
        z_index=target_z,
        render_behind_subject=render_behind_subject,
        clips=[],
    )
    tl.tracks.append(trk)
    return trk


def _ensure_audio_track(tl: Timeline, role: str = "sfx") -> Track:
    for trk in tl.tracks:
        if trk.type == "audio" and (trk.role == role or (trk.role is None and role == "sfx")):
            return trk
    trk = Track(
        track_id=f"trk_audio_{role}",
        type="audio",
        role=role,
        z_index=0,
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


def _ripple_interval(start_ms: int, end_ms: int, merged_cuts: list[tuple[int, int]]) -> tuple[int, int] | None:
    """Map an interval [start_ms, end_ms) across merged cut ranges.

    Returns None if the entire interval is removed.
    """
    keep_segs = [(start_ms, end_ms)]
    for rs, re in merged_cuts:
        next_segs: list[tuple[int, int]] = []
        for ks, ke in keep_segs:
            if re <= ks or rs >= ke:
                next_segs.append((ks, ke))
            else:
                if ks < rs:
                    next_segs.append((ks, rs))
                if re < ke:
                    next_segs.append((re, ke))
        keep_segs = next_segs
    if not keep_segs:
        return None
    kept_dur = sum(ke - ks for ks, ke in keep_segs)
    if kept_dur <= 0:
        return None
    first_start = keep_segs[0][0]
    shift = sum(min(re, first_start) - rs for rs, re in merged_cuts if rs < first_start)
    new_start = max(0, first_start - shift)
    return new_start, new_start + kept_dur


def _ripple_linked_tracks(tl: Timeline, merged_cuts: list[tuple[int, int]]) -> None:
    """Ripple captions, graphics, and audio tracks to stay synced after cut_ranges."""
    for trk in tl.tracks:
        if trk.type == "video":
            continue
        updated: list[dict[str, Any]] = []
        for raw in trk.clips:
            c = dict(raw)
            cs = int(c.get("tl_start_ms", 0))
            ce = int(c.get("tl_end_ms", cs))
            if ce <= cs:
                continue

            if trk.type == "captions":
                mapped = _ripple_interval(cs, ce, merged_cuts)
                if mapped is None:
                    continue
                new_s, new_e = mapped
                words_in = c.get("words") or []
                if words_in:
                    new_words: list[dict[str, Any]] = []
                    for w in words_in:
                        ws = int(w["start_ms"])
                        we = int(w["end_ms"])
                        wm = _ripple_interval(ws, we, merged_cuts)
                        if wm is None:
                            continue
                        nws, nwe = wm
                        # Clamp words inside parent caption bounds
                        nws = max(new_s, min(new_e - 1, nws))
                        nwe = max(nws + 1, min(new_e, nwe))
                        nw = dict(w)
                        nw["start_ms"] = nws
                        nw["end_ms"] = nwe
                        new_words.append(nw)
                    if not new_words and not c.get("text"):
                        continue
                    c["words"] = new_words
                    if new_words:
                        new_s = min(new_s, new_words[0]["start_ms"])
                        new_e = max(new_e, new_words[-1]["end_ms"])
                c["tl_start_ms"] = new_s
                c["tl_end_ms"] = max(new_s + 1, new_e)
                updated.append(c)

            elif trk.type == "graphics":
                mapped = _ripple_interval(cs, ce, merged_cuts)
                if mapped is None:
                    continue
                c["tl_start_ms"], c["tl_end_ms"] = mapped
                updated.append(c)

            elif trk.type == "audio":
                # Keep audio clip src bounds consistent with remaining timeline duration
                keep_segs = [(cs, ce)]
                for rs, re in merged_cuts:
                    next_segs: list[tuple[int, int]] = []
                    for ks, ke in keep_segs:
                        if re <= ks or rs >= ke:
                            next_segs.append((ks, ke))
                        else:
                            if ks < rs:
                                next_segs.append((ks, rs))
                            if re < ke:
                                next_segs.append((re, ke))
                    keep_segs = next_segs
                if not keep_segs:
                    continue
                src_in = int(c.get("src_in_ms", 0))
                seq = 0
                for ks, ke in keep_segs:
                    dur = ke - ks
                    if dur <= 0:
                        continue
                    shift = sum(min(re, ks) - rs for rs, re in merged_cuts if rs < ks)
                    ns = max(0, ks - shift)
                    seg = dict(c)
                    if len(keep_segs) > 1:
                        seq += 1
                        seg["clip_id"] = f"{c['clip_id']}_p{seq}"
                    seg["tl_start_ms"] = ns
                    seg["tl_end_ms"] = ns + dur
                    seg["src_in_ms"] = src_in + (ks - cs)
                    seg["src_out_ms"] = src_in + (ke - cs)
                    updated.append(seg)
        trk.clips = updated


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
    _ripple_linked_tracks(tl, merged)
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
    with _timeline_lock(pdir):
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
                clip_id = str(raw_op.get("clip_id") or _next_id([c["clip_id"] for c in vtrk.clips], "clp"))
                clip_kwargs: dict[str, Any] = {
                    "clip_id": clip_id,
                    "asset_id": asset_id,
                    "tl_start_ms": tl_start,
                    "tl_end_ms": tl_end,
                    "src_in_ms": src_in,
                    "src_out_ms": src_out,
                    "speed": speed,
                }
                if "transform" in raw_op and raw_op["transform"] is not None:
                    clip_kwargs["transform"] = Transform.model_validate(raw_op["transform"])
                if "color_grade" in raw_op and raw_op["color_grade"] is not None:
                    clip_kwargs["color_grade"] = ColorGrade.model_validate(raw_op["color_grade"])
                if "camera_keyframes" in raw_op and raw_op["camera_keyframes"] is not None:
                    clip_kwargs["camera_keyframes"] = list(raw_op["camera_keyframes"])
                if "fade_in_ms" in raw_op:
                    clip_kwargs["fade_in_ms"] = int(raw_op["fade_in_ms"])
                if "fade_out_ms" in raw_op:
                    clip_kwargs["fade_out_ms"] = int(raw_op["fade_out_ms"])
                if "audio_fade_ms" in raw_op:
                    clip_kwargs["audio_fade_ms"] = int(raw_op["audio_fade_ms"])
                if "layer_mode" in raw_op:
                    clip_kwargs["layer_mode"] = str(raw_op["layer_mode"])
                clip = VideoClip(**clip_kwargs)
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
                clip_id = str(raw_op.get("clip_id") or _next_id([c["clip_id"] for c in ctrk.clips], "cap"))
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

            elif op_type == "clear_captions":
                for trk in tl.tracks:
                    if trk.type == "captions":
                        trk.clips = []

            elif op_type == "add_audio_clip":
                asset_id = str(raw_op["asset_id"])
                asset = assets.get(asset_id)
                if asset is None:
                    raise KlippoError("VALIDATION_ERROR", f"Unknown asset_id '{asset_id}'.")
                role = str(raw_op.get("role") or (asset.role if asset.role in ("music", "sfx") else "sfx"))
                atrk = _ensure_audio_track(tl, role=role)
                all_ids = [c["clip_id"] for t in tl.tracks if t.type == "audio" for c in t.clips]
                clip_id = str(raw_op.get("clip_id") or _next_id(all_ids, "aud"))
                src_in = int(raw_op.get("src_in_ms", 0))
                src_out = int(raw_op.get("src_out_ms", asset.duration_ms))
                tl_start = int(raw_op.get("tl_start_ms", raw_op.get("start_ms", 0)))
                tl_end = int(raw_op.get("tl_end_ms", raw_op.get("end_ms", tl_start + max(1, src_out - src_in))))
                aclip = AudioClip(
                    clip_id=clip_id,
                    asset_id=asset_id,
                    tl_start_ms=tl_start,
                    tl_end_ms=tl_end,
                    src_in_ms=src_in,
                    src_out_ms=src_out,
                    gain_db=float(raw_op.get("gain_db", -12.0 if role == "music" else -3.0)),
                    fade_in_ms=int(raw_op.get("fade_in_ms", 0)),
                    fade_out_ms=int(raw_op.get("fade_out_ms", 0)),
                )
                atrk.clips.append(aclip.model_dump(mode="json"))

            elif op_type == "add_graphics_clip":
                behind = bool(raw_op.get("render_behind_subject", False))
                gtrk = _ensure_graphics_track(tl, render_behind_subject=behind)
                all_ids = [c["clip_id"] for t in tl.tracks if t.type == "graphics" for c in t.clips]
                clip_id = str(raw_op.get("clip_id") or _next_id(all_ids, "gfx"))
                tl_start = int(raw_op.get("tl_start_ms", raw_op.get("start_ms", 0)))
                tl_end = int(raw_op.get("tl_end_ms", raw_op.get("end_ms", tl_start + 2000)))
                gclip: dict[str, Any] = {
                    "clip_id": clip_id,
                    "tl_start_ms": tl_start,
                    "tl_end_ms": tl_end,
                    "overlay_path": raw_op.get("overlay_path"),
                    "template_id": raw_op.get("template_id"),
                    "props": dict(raw_op.get("props") or {}),
                    "render_behind_subject": behind,
                }
                if "transform" in raw_op and raw_op["transform"] is not None:
                    gclip["transform"] = Transform.model_validate(raw_op["transform"]).model_dump(mode="json")
                if "fps" in raw_op:
                    gclip["fps"] = int(raw_op["fps"])
                gtrk.clips.append(gclip)

            elif op_type == "add_broll_clip":
                asset_id = str(raw_op["asset_id"])
                asset = assets.get(asset_id)
                if asset is None:
                    raise KlippoError("VALIDATION_ERROR", f"Unknown asset_id '{asset_id}'.")
                gtrk = _ensure_graphics_track(tl, render_behind_subject=False)
                all_ids = [c["clip_id"] for t in tl.tracks if t.type == "graphics" for c in t.clips]
                clip_id = str(raw_op.get("clip_id") or _next_id(all_ids, "brl"))
                tl_start = int(raw_op.get("tl_start_ms", raw_op.get("start_ms", 0)))
                dur_ms = max(1, int(raw_op.get("duration_ms", asset.duration_ms or 2000)))
                tl_end = int(raw_op.get("tl_end_ms", raw_op.get("end_ms", tl_start + dur_ms)))
                bclip: dict[str, Any] = {
                    "clip_id": clip_id,
                    "asset_id": asset_id,
                    "kind": "broll",
                    "tl_start_ms": tl_start,
                    "tl_end_ms": tl_end,
                    "src_in_ms": int(raw_op.get("src_in_ms", 0)),
                    "src_out_ms": int(raw_op.get("src_out_ms", min(asset.duration_ms or dur_ms, dur_ms))),
                    "overlay_path": asset.path if asset.mode == "copy" else None,
                    "render_behind_subject": False,
                }
                if "transform" in raw_op and raw_op["transform"] is not None:
                    bclip["transform"] = Transform.model_validate(raw_op["transform"]).model_dump(mode="json")
                gtrk.clips.append(bclip)

            elif op_type == "remove_clip":
                clip_id = str(raw_op["clip_id"])
                track_type = raw_op.get("track_type")
                found = False
                for trk in tl.tracks:
                    if track_type and trk.type != track_type:
                        continue
                    before = len(trk.clips)
                    trk.clips = [c for c in trk.clips if c.get("clip_id") != clip_id]
                    if len(trk.clips) < before:
                        found = True
                        if trk.type == "video" and raw_op.get("ripple", True):
                            _repack_video_track(trk)
                if not found:
                    raise KlippoError("NOT_FOUND", f"Clip '{clip_id}' not found.")

            elif op_type == "set_color_grade":
                vtrk = _ensure_track(tl, "video")
                grade_data = {
                    k: raw_op[k]
                    for k in ("preset", "brightness", "contrast", "saturation", "grain", "vignette", "lut_path")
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

            elif op_type == "set_camera_move":
                from klippo.camera import SUPPORTED_CAMERA_MOVES

                vtrk = _ensure_track(tl, "video")
                move = str(raw_op.get("move") or "").lower().strip()
                if move not in SUPPORTED_CAMERA_MOVES:
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Unsupported camera move '{move}'. Choose one of: {', '.join(SUPPORTED_CAMERA_MOVES)}.",
                    )
                kf = {k: v for k, v in raw_op.items() if k not in ("op", "type", "clip_id", "replace")}
                kf["move"] = move
                replace = bool(raw_op.get("replace", False))
                target_id = raw_op.get("clip_id")
                targets = (
                    [c for c in vtrk.clips if c["clip_id"] == target_id]
                    if target_id
                    else list(vtrk.clips)
                )
                if not targets:
                    raise KlippoError("NOT_FOUND", f"Clip '{target_id}' not found.")
                for c in targets:
                    existing = [] if replace else list(c.get("camera_keyframes") or [])
                    existing.append(kf)
                    c["camera_keyframes"] = existing

            elif op_type == "set_transition":
                default_cut = str(raw_op.get("default_cut") or tl.style.transitions.get("default_cut") or "hard")
                if default_cut not in ("hard", "crossfade", "whip", "flash"):
                    raise KlippoError(
                        "VALIDATION_ERROR",
                        f"Unsupported transition '{default_cut}'. Choose from hard, crossfade, whip, flash.",
                    )
                crossfade_ms = max(0, int(raw_op.get("crossfade_ms", tl.style.transitions.get("crossfade_ms", 0))))
                tl.style.transitions = {
                    **tl.style.transitions,
                    "default_cut": default_cut,
                    "crossfade_ms": crossfade_ms,
                }

            elif op_type == "set_style":
                style_patch = {
                    k: raw_op[k]
                    for k in (
                        "style_id",
                        "tier",
                        "palette",
                        "fonts",
                        "color_grade",
                        "caption_style",
                        "transitions",
                        "sfx_cues",
                        "seed",
                    )
                    if k in raw_op
                }
                if "style" in raw_op and isinstance(raw_op["style"], dict):
                    style_patch = {**raw_op["style"], **style_patch}
                if style_patch.get("color_grade") and isinstance(style_patch["color_grade"], dict):
                    style_patch["color_grade"] = ColorGrade.model_validate(style_patch["color_grade"])
                merged_style = tl.style.model_dump(mode="python")
                merged_style.update(style_patch)
                tl.style = StyleConfig.model_validate(merged_style)

            elif op_type == "set_canvas":
                if "aspect_ratio" in raw_op:
                    ar = str(raw_op["aspect_ratio"])
                    if ar not in ASPECT_CANVAS:
                        raise KlippoError(
                            "VALIDATION_ERROR",
                            f"Unsupported aspect_ratio '{ar}'. Choose from {sorted(ASPECT_CANVAS)}.",
                        )
                    tl.canvas.width, tl.canvas.height = ASPECT_CANVAS[ar]
                if "width" in raw_op:
                    tl.canvas.width = int(raw_op["width"])
                if "height" in raw_op:
                    tl.canvas.height = int(raw_op["height"])
                if "fps" in raw_op:
                    new_fps = float(raw_op["fps"])
                    if new_fps <= 0:
                        raise KlippoError("VALIDATION_ERROR", "fps must be > 0.")
                    tl.canvas.fps = new_fps
                    tl.canvas.fps_num, tl.canvas.fps_den = _fps_to_rational(new_fps)
                if "background_color" in raw_op:
                    tl.canvas.background_color = str(raw_op["background_color"])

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
    with _timeline_lock(pdir):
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


_BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _validate_branch_name(name: str) -> str:
    clean = str(name or "").strip()
    if not _BRANCH_NAME_RE.match(clean) or ".." in clean:
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Invalid branch name '{name}'.",
            hint="Use 1-64 alphanumeric characters, dots, underscores, or hyphens (no '..').",
        )
    return clean


def _branches_dir(project_dir: Path) -> Path:
    return project_dir / "history" / "branches"


def _branches_index_path(project_dir: Path) -> Path:
    return _branches_dir(project_dir) / "index.json"


def _load_branches_index(project_dir: Path) -> dict[str, Any]:
    idx_path = _branches_index_path(project_dir)
    if idx_path.exists():
        return json.loads(idx_path.read_text(encoding="utf-8"))
    return {"active": "main", "branches": {}}


def _save_branches_index(project_dir: Path, idx: dict[str, Any]) -> None:
    bdir = _branches_dir(project_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(_branches_index_path(project_dir), idx)


def _branch_file(project_dir: Path, name: str) -> Path:
    return ensure_within(project_dir, _branches_dir(project_dir) / f"{name}.json")


def create_branch(
    project_dir: str | Path,
    name: str,
    *,
    description: str = "",
    switch: bool = False,
) -> dict[str, Any]:
    """Snapshot the current timeline as a named branch (like git branch)."""
    clean_name = _validate_branch_name(name)
    pdir = Path(project_dir).expanduser().resolve()
    with _timeline_lock(pdir):
        tl = load_timeline(pdir)
        idx = _load_branches_index(pdir)
        branches: dict[str, Any] = idx.setdefault("branches", {})
        if clean_name in branches:
            raise KlippoError(
                "VALIDATION_ERROR",
                f"Branch '{clean_name}' already exists.",
                hint="Choose a new branch name or switch to it with klippo_branch_switch.",
            )
        # Ensure active branch has a saved snapshot before creating a sibling
        active = str(idx.get("active") or "main")
        if active not in branches:
            _atomic_write_json(_branch_file(pdir, active), tl.model_dump(mode="json"))
            branches[active] = {
                "name": active,
                "description": "Default branch",
                "revision": tl.revision,
                "duration_ms": tl.duration_ms(),
                "style_id": tl.style.style_id,
                "updated_at": _now_iso(),
            }
        else:
            _atomic_write_json(_branch_file(pdir, active), tl.model_dump(mode="json"))
            branches[active]["revision"] = tl.revision
            branches[active]["duration_ms"] = tl.duration_ms()
            branches[active]["style_id"] = tl.style.style_id
            branches[active]["updated_at"] = _now_iso()

        _atomic_write_json(_branch_file(pdir, clean_name), tl.model_dump(mode="json"))
        meta = {
            "name": clean_name,
            "description": str(description or ""),
            "parent": active,
            "revision": tl.revision,
            "duration_ms": tl.duration_ms(),
            "style_id": tl.style.style_id,
            "updated_at": _now_iso(),
        }
        branches[clean_name] = meta
        if switch:
            idx["active"] = clean_name
        _save_branches_index(pdir, idx)
        return {"branch": meta, "active": idx["active"], "branch_count": len(branches)}


def list_branches(project_dir: str | Path) -> dict[str, Any]:
    """List all timeline branches for a project."""
    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    idx = _load_branches_index(pdir)
    active = str(idx.get("active") or "main")
    branches: dict[str, Any] = dict(idx.get("branches") or {})
    if active not in branches:
        branches[active] = {
            "name": active,
            "description": "Default branch",
            "revision": tl.revision,
            "duration_ms": tl.duration_ms(),
            "style_id": tl.style.style_id,
            "updated_at": tl.updated_at,
        }
    items = []
    for bname in sorted(branches.keys()):
        entry = dict(branches[bname])
        entry["is_active"] = bname == active
        items.append(entry)
    return {"active": active, "branches": items, "count": len(items)}


def switch_branch(project_dir: str | Path, name: str) -> dict[str, Any]:
    """Auto-save the active branch, then load another branch as timeline.json."""
    clean_name = _validate_branch_name(name)
    pdir = Path(project_dir).expanduser().resolve()
    with _timeline_lock(pdir):
        idx = _load_branches_index(pdir)
        branches: dict[str, Any] = idx.setdefault("branches", {})
        if clean_name not in branches:
            avail = ", ".join(sorted(branches.keys())) or "none"
            raise KlippoError(
                "NOT_FOUND",
                f"Branch '{clean_name}' not found.",
                hint=f"Available branches: {avail}",
            )
        target_path = _branch_file(pdir, clean_name)
        if not target_path.exists():
            raise KlippoError("NOT_FOUND", f"Branch snapshot missing for '{clean_name}'.")

        current_tl = load_timeline(pdir)
        prev_active = str(idx.get("active") or "main")
        # Save current timeline state onto the outgoing branch before switching
        _atomic_write_json(_branch_file(pdir, prev_active), current_tl.model_dump(mode="json"))
        branches[prev_active] = {
            **dict(branches.get(prev_active) or {"name": prev_active, "description": "Default branch"}),
            "name": prev_active,
            "revision": current_tl.revision,
            "duration_ms": current_tl.duration_ms(),
            "style_id": current_tl.style.style_id,
            "updated_at": _now_iso(),
        }

        target_tl = Timeline.model_validate(json.loads(target_path.read_text(encoding="utf-8")))
        validate_timeline_invariants(target_tl)
        target_tl.revision = current_tl.revision + 1
        target_tl.updated_at = _now_iso()
        _atomic_write_json(_timeline_path(pdir), target_tl.model_dump(mode="json"))
        _save_snapshot(pdir, target_tl, f"Switch branch {prev_active} -> {clean_name}")

        branches[clean_name]["revision"] = target_tl.revision
        branches[clean_name]["duration_ms"] = target_tl.duration_ms()
        branches[clean_name]["style_id"] = target_tl.style.style_id
        branches[clean_name]["updated_at"] = target_tl.updated_at
        idx["active"] = clean_name
        _save_branches_index(pdir, idx)
        return {
            "previous_branch": prev_active,
            "active": clean_name,
            "new_revision": target_tl.revision,
            "duration_ms": target_tl.duration_ms(),
            "style_id": target_tl.style.style_id,
        }


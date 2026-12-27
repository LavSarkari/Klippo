"""Interchange exporters: SRT subtitles, ASS karaoke subtitles, and CMX 3600 EDL."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError
from klippo.models import CaptionClip, VideoClip
from klippo.project import load_timeline
from klippo.render import _write_ass_file


def _fmt_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{milli:03d}"


def _fmt_tc(ms: int, fps: float = 30.0) -> str:
    ms = max(0, int(ms))
    # CMX 3600 NDF EDL counts frames at the nominal integer timebase (e.g. 30 for 29.97, 60 for 59.94).
    if abs(fps - 29.97) < 0.05:
        nominal = 30
    elif abs(fps - 59.94) < 0.05:
        nominal = 60
    elif abs(fps - 23.976) < 0.05:
        nominal = 24
    else:
        nominal = max(1, int(round(fps)))
    total_frames = int(round((ms / 1000.0) * nominal))
    fr = total_frames % nominal
    total_s = total_frames // nominal
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d}:{fr:02d}"


def export_interchange(
    project_dir: str | Path,
    fmt: str,
    output_path: str | None = None,
) -> dict[str, Any]:
    fmt_l = fmt.lower().strip()
    if fmt_l not in ("srt", "ass", "edl"):
        raise KlippoError("VALIDATION_ERROR", f"Unsupported format '{fmt}'. Use 'srt', 'ass', or 'edl'.")

    pdir = Path(project_dir).expanduser().resolve()
    tl = load_timeline(pdir)
    out_dir = pdir / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in tl.name).strip("_") or "export"
    dest = Path(output_path).expanduser().resolve() if output_path else (out_dir / f"{safe}.{fmt_l}")
    dest.parent.mkdir(parents=True, exist_ok=True)

    if fmt_l == "srt":
        ctrk = tl.get_track("captions")
        caps = [CaptionClip.model_validate(c) for c in (ctrk.clips if ctrk else [])]
        blocks: list[str] = []
        for idx, cap in enumerate(caps, start=1):
            blocks.append(
                f"{idx}\n{_fmt_srt_time(cap.tl_start_ms)} --> {_fmt_srt_time(cap.tl_end_ms)}\n{cap.resolved_text()}\n"
            )
        dest.write_text("\n".join(blocks), encoding="utf-8")
    elif fmt_l == "ass":
        ctrk = tl.get_track("captions")
        caps = [CaptionClip.model_validate(c) for c in (ctrk.clips if ctrk else [])]
        font_name = tl.style.fonts.get("body", "Liberation Sans")
        _write_ass_file(dest, tl.canvas.width, tl.canvas.height, caps, font_name)
    elif fmt_l == "edl":
        vtrk = tl.get_track("video")
        clips = [VideoClip.model_validate(c) for c in (vtrk.clips if vtrk else [])]
        assets = tl.asset_map()
        fps = tl.canvas.fps
        lines = [f"TITLE: {tl.name}", "FCM: NON-DROP FRAME", ""]
        for i, c in enumerate(clips, start=1):
            a = assets.get(c.asset_id)
            reel = (c.asset_id[:8]).upper()
            lines.append(
                f"{i:03d}  {reel:<8} V     C        "
                f"{_fmt_tc(c.src_in_ms, fps)} {_fmt_tc(c.src_out_ms, fps)} "
                f"{_fmt_tc(c.tl_start_ms, fps)} {_fmt_tc(c.tl_end_ms, fps)}"
            )
            if a:
                lines.append(f"* FROM CLIP NAME: {Path(a.path).name}")
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {"format": fmt_l, "path": str(dest), "size_bytes": dest.stat().st_size}

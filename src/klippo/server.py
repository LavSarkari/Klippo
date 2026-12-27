"""FastMCP stdio server exposing Klippo vertical-slice tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from klippo.envelope import from_exception, ok_response
from klippo.media import probe_media, system_doctor
from klippo.project import (
    apply_timeline_ops,
    create_project,
    import_media,
    load_timeline,
    redo_history,
    undo_history,
)
from klippo.render import qa_inspect, render_video

mcp = FastMCP("klippo")


@mcp.tool()
def klippo_system_doctor() -> dict[str, Any]:
    """Check Python, OS, RAM, disk, ffmpeg/ffprobe version, filters, and HW encoders."""
    try:
        info = system_doctor()
        ff = info["ffmpeg"]
        status = "ready" if ff["found"] else "ffmpeg missing"
        return ok_response(
            info,
            f"Doctor: {status}, profile={info['recommended_profile']}, ram={info['ram_gb']}GB.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_media_probe(path: str) -> dict[str, Any]:
    """Run ffprobe JSON probe on a media file without importing it."""
    try:
        meta = probe_media(path)
        return ok_response(
            meta,
            f"Probed {meta['width']}x{meta['height']} {meta['duration_ms']}ms audio={meta['has_audio']}.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_project_create(
    project_dir: str,
    name: str,
    aspect_ratio: str = "9:16",
    fps: float = 30.0,
) -> dict[str, Any]:
    """Create a Klippo project directory layout and atomic timeline.json (v1.0)."""
    try:
        tl = create_project(project_dir, name, aspect_ratio=aspect_ratio, fps=fps)
        return ok_response(
            {
                "project_dir": project_dir,
                "project_id": tl.project_id,
                "name": tl.name,
                "canvas": tl.canvas.model_dump(mode="json"),
                "schema_version": tl.schema_version,
            },
            f"Created project '{name}' ({tl.canvas.width}x{tl.canvas.height}@{tl.canvas.fps}fps).",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_media_import(
    project_dir: str,
    source_path: str,
    mode: str = "reference",
    role: str = "primary",
) -> dict[str, Any]:
    """Probe, SHA-256 hash, and register a media asset in timeline.json."""
    try:
        tl, asset = import_media(project_dir, source_path, mode=mode, role=role)
        return ok_response(
            asset,
            f"Imported {asset['asset_id']} ({asset['duration_ms']}ms, mode={mode}).",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_timeline_get(project_dir: str) -> dict[str, Any]:
    """Return the current timeline.json payload for a project."""
    try:
        tl = load_timeline(project_dir)
        return ok_response(
            tl.model_dump(mode="json"),
            f"Timeline '{tl.name}' rev={tl.revision}, duration={tl.duration_ms()}ms.",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_timeline_apply_ops(
    project_dir: str,
    summary: str,
    ops: list[dict[str, Any]],
    expected_revision: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Atomically validate and apply typed timeline ops as one undo revision.

    Supported ops: add_clip, trim_clip, cut_ranges, add_caption_block, set_color_grade.
    """
    try:
        tl, counts = apply_timeline_ops(
            project_dir,
            summary,
            ops,
            expected_revision=expected_revision,
            dry_run=dry_run,
        )
        return ok_response(
            {
                "new_revision": tl.revision,
                "changed_counts": counts,
                "duration_ms": tl.duration_ms(),
                "dry_run": dry_run,
            },
            f"Applied {sum(counts.values())} op(s) ({summary}); duration={tl.duration_ms()}ms.",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_history_undo(project_dir: str, steps: int = 1) -> dict[str, Any]:
    """Restore a prior timeline revision from history/."""
    try:
        tl = undo_history(project_dir, steps=steps)
        return ok_response(
            {"revision": tl.revision, "duration_ms": tl.duration_ms()},
            f"Undid {steps} step(s); now at revision {tl.revision}.",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_history_redo(project_dir: str, steps: int = 1) -> dict[str, Any]:
    """Reapply an undone timeline revision from history/."""
    try:
        tl = redo_history(project_dir, steps=steps)
        return ok_response(
            {"revision": tl.revision, "duration_ms": tl.duration_ms()},
            f"Redid {steps} step(s); now at revision {tl.revision}.",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_render_video(
    project_dir: str,
    output_path: str | None = None,
    profile: str = "final",
    target_lufs: float = -14.0,
) -> dict[str, Any]:
    """Render timeline.json to a playable H.264/AAC yuv420p MP4 with +faststart."""
    try:
        tl = load_timeline(project_dir)
        result = render_video(
            project_dir,
            output_path=output_path,
            profile=profile,
            target_lufs=target_lufs,
        )
        warnings = result.pop("warnings", [])
        return ok_response(
            result,
            f"Rendered {result['width']}x{result['height']} {result['duration_ms']}ms "
            f"({result['size_bytes']} bytes) in {result['render_time_sec']}s.",
            warnings=warnings,
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_qa_inspect(
    project_dir: str,
    timestamps_ms: list[int] | None = None,
) -> dict[str, Any]:
    """Extract up to 4 PNG still frames from the rendered MP4 and run zero-token checks."""
    try:
        result = qa_inspect(project_dir, timestamps_ms=timestamps_ms)
        passed = sum(1 for c in result["checks"] if c["status"] == "pass")
        total = len(result["checks"])
        return ok_response(
            result,
            f"QA inspected {len(result['frames'])} frame(s): {passed}/{total} checks passed.",
            revision=result.get("revision"),
        )
    except Exception as exc:
        return from_exception(exc)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

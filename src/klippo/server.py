"""FastMCP stdio server exposing Klippo vertical-slice tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from klippo.audio import list_audio_catalog, measure_lufs, synthesize_sfx_pack, synthesize_typing_wav
from klippo.beats import (
    BEAT_TYPES,
    BeatPlan,
    SceneBeat,
    default_safe_zone,
    plan_sfx_for_beat,
    suggest_beat_type,
    validate_beat_plan,
)
from klippo.captions import generate_captions_from_transcript
from klippo.depth import depth_available, segment_subject_matte
from klippo.envelope import KlippoError, ensure_within, from_exception, ok_response
from klippo.export import export_interchange
from klippo.graphics import list_templates, motion_available, render_custom_html, render_html_template
from klippo.ingest import analyze_media_for_repurpose, fetch_youtube_media
from klippo.intel import detect_silences, plan_cleanup
from klippo.jobs import cancel_job, get_job_status
from klippo.media import probe_media, system_doctor
from klippo.memory import get_memory, update_memory
from klippo.models import ColorGrade
from klippo.motion import SPRING_PRESETS
from klippo.project import (
    _persist_timeline,
    _timeline_lock,
    apply_timeline_ops,
    create_branch,
    create_project,
    import_media,
    list_branches,
    load_timeline,
    redo_history,
    switch_branch,
    undo_history,
)
from klippo.render import qa_inspect, render_video
from klippo.sources import download_asset, list_sources, search_source
from klippo.style_analyzer import analyze_reference_style
from klippo.styles import get_style, list_styles
from klippo.transcribe import read_transcript, transcribe_asset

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
            next=[
                {"tool": "klippo_media_import", "reason": "Import primary video or audio clip"},
                {"tool": "klippo_style_list", "reason": "Browse the 10 original Klippo styles"},
                {"tool": "klippo_help", "reason": "See recommended editing playbooks"},
            ],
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
        hints = [
            {"tool": "klippo_timeline_apply_ops", "reason": "Place the imported asset on the timeline"},
        ]
        if asset.get("has_audio"):
            hints.append({"tool": "klippo_transcribe_start", "reason": "Transcribe audio for word-level captions & beats"})
            hints.append({"tool": "klippo_intel_detect_silences", "reason": "Find pauses to tighten pacing"})
        return ok_response(
            asset,
            f"Imported {asset['asset_id']} ({asset['duration_ms']}ms, mode={mode}).",
            revision=tl.revision,
            next=hints,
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

    Supported ops: add_clip, trim_clip, cut_ranges (ripples linked tracks),
    add_caption_block, clear_captions, add_audio_clip, add_graphics_clip,
    add_broll_clip, remove_clip, set_color_grade, set_camera_move,
    set_transition, set_style, set_canvas.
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
    render_mode: str = "ffmpeg",
) -> dict[str, Any]:
    """Render timeline.json to a playable H.264/AAC yuv420p MP4 with +faststart.

    render_mode:
      - "ffmpeg" (default): lightweight CPU-only FFmpeg compositing.
      - "unified": V2 Unified HTML/CSS/SVG Scene Graph streamed from Playwright/Chromium
        into FFmpeg image2pipe with spring physics, kinetic captions, and motion blur.
    """
    try:
        tl = load_timeline(project_dir)
        result = render_video(
            project_dir,
            output_path=output_path,
            profile=profile,
            target_lufs=target_lufs,
            render_mode=render_mode,
        )
        warnings = result.pop("warnings", [])
        return ok_response(
            result,
            f"Rendered {result['width']}x{result['height']} {result['duration_ms']}ms "
            f"(mode={render_mode}, {result['size_bytes']} bytes) in {result['render_time_sec']}s.",
            warnings=warnings,
            revision=tl.revision,
            next=[
                {"tool": "klippo_qa_inspect", "reason": "Extract stills and run zero-token QA checks"},
                {"tool": "klippo_studio_open", "reason": "Open the interactive Studio preview UI"},
            ],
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
        next_hints = (
            [{"tool": "klippo_export_interchange", "reason": "Export timeline for Premiere/Resolve/FCP"}]
            if passed == total
            else [
                {"tool": "klippo_timeline_apply_ops", "reason": "Fix failing checks on the timeline"},
                {"tool": "klippo_render_video", "reason": "Re-render after adjustments"},
            ]
        )
        return ok_response(
            result,
            f"QA inspected {len(result['frames'])} frame(s): {passed}/{total} checks passed.",
            revision=result.get("revision"),
            next=next_hints,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_job_status(project_dir: str, job_id: str) -> dict[str, Any]:
    """Read persisted async job manifest status and reconcile exited worker PIDs."""
    try:
        info = get_job_status(project_dir, job_id)
        return ok_response(info, f"Job {job_id}: {info['status']} ({info['stage']}).")
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_job_cancel(project_dir: str, job_id: str) -> dict[str, Any]:
    """Cancel a running async job and clean up its temporary output path."""
    try:
        info = cancel_job(project_dir, job_id)
        return ok_response(info, f"Job {job_id}: {info['status']}.")
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_transcribe_start(
    project_dir: str,
    asset_id: str,
    model_size: str = "auto",
    language: str | None = None,
) -> dict[str, Any]:
    """Transcribe an imported asset locally with faster-whisper word-level timestamps."""
    try:
        result = transcribe_asset(
            project_dir, asset_id, model_size=model_size, language=language
        )
        return ok_response(
            result,
            f"Transcribed {asset_id}: {result['word_count']} words ({result['language']}, model={result['model_size']}).",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_transcribe_read(
    project_dir: str,
    asset_id: str,
    offset_word: int = 0,
    limit_words: int = 300,
    include_timestamps: bool = True,
    format: str = "compact",
) -> dict[str, Any]:
    """Read a paginated, token-budgeted slice of a stored transcript."""
    try:
        result = read_transcript(
            project_dir,
            asset_id,
            offset_word=offset_word,
            limit_words=limit_words,
            include_timestamps=include_timestamps,
            fmt=format,
        )
        return ok_response(
            result,
            f"Returned {result['returned_words']}/{result['total_words']} words for {asset_id}.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_intel_detect_silences(
    project_dir: str,
    asset_id: str,
    min_silence_ms: int = 350,
    speech_pad_ms: int = 120,
    noise_db: float = -32.0,
) -> dict[str, Any]:
    """Detect speech/silence spans via Silero VAD (with FFmpeg silencedetect fallback)."""
    try:
        from pathlib import Path

        tl = load_timeline(project_dir)
        asset = tl.asset_map().get(asset_id)
        if asset is None:
            raise KlippoError("NOT_FOUND", f"Asset '{asset_id}' not found.")
        pdir = Path(project_dir).expanduser().resolve()
        mpath = (
            Path(asset.path)
            if asset.mode == "reference"
            else ensure_within(pdir, pdir / asset.path)
        )
        result = detect_silences(
            mpath,
            asset.duration_ms,
            min_silence_ms=min_silence_ms,
            speech_pad_ms=speech_pad_ms,
            noise_db=noise_db,
        )
        return ok_response(
            result,
            f"Detected {result['removable_silence_ms']}ms silence ({result['engine']}).",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_intel_plan_cleanup(
    project_dir: str,
    asset_id: str,
    remove_silences: bool = True,
    remove_fillers: bool = True,
    detect_retakes: bool = True,
    min_pause_ms: int = 400,
    noise_db: float = -32.0,
) -> dict[str, Any]:
    """Produce a dry-run cut plan for silences, fillers, and repeated takes."""
    try:
        result = plan_cleanup(
            project_dir,
            asset_id,
            remove_silences=remove_silences,
            remove_fillers=remove_fillers,
            detect_retakes=detect_retakes,
            min_pause_ms=min_pause_ms,
            noise_db=noise_db,
        )
        warnings = result.pop("warnings", [])
        return ok_response(
            result,
            f"Cleanup plan: {len(result['removed_ranges'])} cut(s), saves {result['time_saved_ms']}ms ({result['time_saved_pct']}%).",
            warnings=warnings,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_captions_generate(
    project_dir: str,
    asset_id: str,
    preset_id: str = "karaoke_gold",
    max_words: int = 3,
    uppercase: bool = False,
) -> dict[str, Any]:
    """Generate word-level karaoke caption blocks from an asset transcript."""
    try:
        result = generate_captions_from_transcript(
            project_dir,
            asset_id,
            preset_id=preset_id,
            max_words=max_words,
            uppercase=uppercase,
        )
        return ok_response(
            result,
            f"Generated {result['caption_blocks_added']} caption block(s) ({result['words_mapped']} words).",
            revision=result["new_revision"],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_style_list() -> dict[str, Any]:
    """List all 10 original Klippo styles and their Tier 1/2 capabilities."""
    try:
        styles = list_styles()
        return ok_response(
            {
                "styles": styles,
                "templates": list_templates(),
                "motion": motion_available(),
                "depth": depth_available(),
            },
            f"Listed {len(styles)} styles and {len(list_templates())} HTML templates.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_style_apply(
    project_dir: str,
    style_id: str,
    accent_color: str | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    """Apply one of Klippo's 10 original styles to a project as one revision."""
    try:
        from pathlib import Path

        style = get_style(style_id)
        pdir = Path(project_dir).expanduser().resolve()
        with _timeline_lock(pdir):
            tl = load_timeline(pdir)
            tl.style.style_id = style.get("style_id") or style["id"]
            tl.style.tier = int(style["tier"])
            tl.style.palette = dict(style["palette"])
            if accent_color:
                tl.style.palette["accent"] = accent_color
            tl.style.fonts = dict(style["fonts"])
            if style.get("color_grade"):
                tl.style.color_grade = ColorGrade.model_validate(style["color_grade"])
            if "caption_style" in style and isinstance(style["caption_style"], dict):
                tl.style.caption_style = dict(style["caption_style"])
            if "transitions" in style and isinstance(style["transitions"], dict):
                tl.style.transitions = dict(style["transitions"])
            if "sfx_cues" in style and isinstance(style["sfx_cues"], list):
                tl.style.sfx_cues = [dict(c) for c in style["sfx_cues"]]
            if seed is not None:
                tl.style.seed = int(seed)
            tl = _persist_timeline(pdir, tl, f"Apply style {style_id}")
        return ok_response(
            {"style": tl.style.model_dump(mode="json"), "revision": tl.revision},
            f"Applied style '{style_id}' (rev={tl.revision}).",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_style_analyze_reference(
    project_dir: str,
    video_paths: list[str],
    save_as_style_id: str,
) -> dict[str, Any]:
    """Analyze 1-5 local reference clips into an inspectable style_profile.json."""
    try:
        res = analyze_reference_style(project_dir, video_paths, save_as_style_id)
        p = res["profile"]
        return ok_response(
            res,
            f"Analyzed {p['clips_analyzed']} clip(s): {p['cuts_per_minute']} cuts/min, LUFS={p['overall_lufs']}.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_memory_get(scope: str = "global", project_dir: str | None = None) -> dict[str, Any]:
    """Read persistent user taste memory (global) or project brief.json."""
    try:
        return ok_response(
            get_memory(scope=scope, project_dir=project_dir),
            f"Loaded {scope} memory.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_memory_update(
    patch: dict[str, Any],
    scope: str = "global",
    project_dir: str | None = None,
) -> dict[str, Any]:
    """Update persistent user taste memory (global) or project brief.json."""
    try:
        updated = update_memory(patch, scope=scope, project_dir=project_dir)
        return ok_response(updated, f"Updated {scope} memory.")
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_audio_synth_sfx(assets_dir: str) -> dict[str, Any]:
    """Generate Klippo's zero-license-risk starter CC0 SFX pack (whoosh/pop/hit/riser/tick)."""
    try:
        res = synthesize_sfx_pack(assets_dir)
        return ok_response(res, f"Synthesized {res['count']} CC0 SFX assets in {assets_dir}.")
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_audio_measure_lufs(media_path: str) -> dict[str, Any]:
    """Measure integrated LUFS, LRA, and true peak of a media file via FFmpeg ebur128."""
    try:
        res = measure_lufs(media_path)
        return ok_response(
            res,
            f"Measured LUFS={res['integrated_lufs']}, peak={res['true_peak_db']} dBFS.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_graphics_render_template(
    template_id: str,
    out_dir: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_ms: int = 2000,
    props: dict[str, Any] | None = None,
    seed: int = 42,
    transparent: bool = True,
) -> dict[str, Any]:
    """Render a deterministic Tier 2 HTML/CSS/SVG motion-graphics PNG sequence."""
    try:
        res = render_html_template(
            template_id,
            out_dir,
            width=width,
            height=height,
            fps=fps,
            duration_ms=duration_ms,
            props=props,
            seed=seed,
            transparent=transparent,
        )
        return ok_response(
            res,
            f"Rendered {res['frame_count']} frame(s) of '{template_id}' to {res['out_dir']}.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_export_interchange(
    project_dir: str,
    format: str = "srt",
    output_path: str | None = None,
) -> dict[str, Any]:
    """Export timeline captions or cuts to SRT, ASS, or CMX 3600 EDL."""
    try:
        res = export_interchange(project_dir, fmt=format, output_path=output_path)
        return ok_response(res, f"Exported {res['format'].upper()} to {res['path']}.")
    except Exception as exc:
        return from_exception(exc)


@mcp.resource("ui://klippo/studio.html", mime_type="text/html;profile=mcp-app")
def klippo_studio_html() -> str:
    """Self-contained Antigravity MCP App HTML UI for Klippo Studio."""
    from pathlib import Path

    ui_path = Path(__file__).parent / "ui" / "studio.html"
    return ui_path.read_text(encoding="utf-8")


@mcp.tool(
    meta={
        "ui": {"resourceUri": "ui://klippo/studio.html"},
        "com.google.antigravity/ui": {
            "entrypoints": [
                {"type": "aux_pane", "title": "Klippo Studio", "tabKey": "resourceUri"}
            ]
        },
    }
)
def klippo_studio_open(project_dir: str) -> dict[str, Any]:
    """Open the Klippo Studio aux_pane UI (falls back to plain-text summary on CLI/IDE)."""
    try:
        tl = load_timeline(project_dir)
        data = tl.model_dump(mode="json")
        data["duration_ms"] = tl.duration_ms()
        return ok_response(
            data,
            f"Klippo Studio: '{tl.name}' rev={tl.revision}, {tl.duration_ms()}ms, "
            f"{len(tl.assets)} asset(s), {len(tl.tracks)} track(s).",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_sources_list() -> dict[str, Any]:
    """List external asset connectors (Wikimedia Commons, Freesound CC0, Pexels, Pinterest moodboard)."""
    try:
        srcs = list_sources()
        ready = sum(1 for s in srcs if s["configured"])
        return ok_response(
            {"sources": srcs},
            f"{ready}/{len(srcs)} external asset source(s) configured.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_sources_search(
    provider: str,
    query: str,
    kind: str = "image",
    limit: int = 5,
) -> dict[str, Any]:
    """Search a configured external asset provider (wikimedia_commons needs no API key)."""
    try:
        res = search_source(provider, query, kind=kind, limit=limit)
        warnings = [res["warning"]] if res.get("warning") else []
        return ok_response(
            res,
            f"Found {len(res['results'])} result(s) from {provider} for '{query}'.",
            warnings=warnings,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_sources_download(
    project_dir: str,
    url: str,
    filename: str,
    license_name: str,
    attribution: str = "",
    reference_only: bool = False,
) -> dict[str, Any]:
    """Download a licensed HTTPS asset into <project>/media/ and log attribution."""
    try:
        res = download_asset(
            project_dir,
            url,
            filename,
            license_name=license_name,
            attribution=attribution,
            reference_only=reference_only,
        )
        return ok_response(
            res,
            f"Downloaded {res['relative_path']} ({res['size_bytes']} bytes, license={license_name}).",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_audio_catalog(
    assets_dir: str,
    role: str | None = None,
    mood: str | None = None,
) -> dict[str, Any]:
    """List local audio assets from assets/catalog.json, optionally filtered by role/mood."""
    try:
        items = list_audio_catalog(assets_dir, role=role, mood=mood)
        return ok_response(
            {"assets_dir": assets_dir, "count": len(items), "assets": items},
            f"Listed {len(items)} audio asset(s) from catalog.",
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_depth_segment(
    project_dir: str,
    asset_id: str,
    model_path: str | None = None,
    ema_weight: float = 0.65,
) -> dict[str, Any]:
    """Generate a soft-feathered subject alpha matte for behind-head graphics.

    Degrades gracefully with ok=False and an actionable warning when no local
    .tflite/.task segmentation model weights are installed.
    """
    try:
        from pathlib import Path

        pdir = Path(project_dir).expanduser().resolve()
        avail = depth_available(model_path=model_path, project_dir=pdir)
        if not avail.get("ready"):
            reason = avail.get("reason") or "Subject segmentation model is not ready."
            return {
                "ok": False,
                "data": {"ready": False, "depth": avail, "matte_path": None},
                "summary": f"Depth segmentation unavailable: {reason}",
                "warnings": [reason],
                "error": {
                    "code": "DEPENDENCY_MISSING",
                    "message": reason,
                    "recoverable": True,
                    "hint": "Set KLIPPO_SEGMENTER_MODEL or place selfie_segmenter.tflite in ~/.klippo/models/.",
                },
            }

        tl = load_timeline(pdir)
        asset = tl.asset_map().get(asset_id)
        if asset is None:
            raise KlippoError("NOT_FOUND", f"Asset '{asset_id}' not found.")
        mpath = (
            Path(asset.path)
            if asset.mode == "reference"
            else ensure_within(pdir, pdir / asset.path)
        )
        res = segment_subject_matte(
            pdir,
            asset_id,
            mpath,
            model_path=model_path,
            ema_weight=ema_weight,
        )
        return ok_response(
            res,
            f"Segmented subject matte for {asset_id}: {res.get('matte_path')}.",
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_auto_edit(
    project_dir: str,
    source_path: str,
    style_id: str = "klippo-clean-cuts",
    profile: str = "draft",
    aspect_ratio: str = "9:16",
    generate_captions: bool = True,
    cut_silences: bool = True,
    synth_sfx: bool = True,
    render: bool = True,
) -> dict[str, Any]:
    """One-shot recipe: create project, import media, style, cut silences, add camera move/captions/SFX, render, and QA."""
    try:
        from pathlib import Path

        pdir = Path(project_dir).expanduser().resolve()
        src = Path(source_path).expanduser().resolve()
        if not src.exists():
            raise KlippoError("NOT_FOUND", f"Source media not found: {src}")

        warnings: list[str] = []
        steps_done: list[str] = []

        # 1. Create project (or load existing)
        if not (pdir / "timeline.json").exists():
            tl = create_project(str(pdir), src.stem, aspect_ratio=aspect_ratio, fps=30.0)
            steps_done.append("project_create")
        else:
            tl = load_timeline(pdir)
            steps_done.append("project_load")

        # 2. Import primary media
        tl, asset = import_media(str(pdir), str(src), mode="reference", role="primary")
        asset_id = asset["asset_id"]
        steps_done.append("media_import")

        # 3. Apply style (color_grade, caption_style, transitions, sfx_cues)
        style = get_style(style_id)
        with _timeline_lock(pdir):
            tl = load_timeline(pdir)
            tl.style.style_id = style.get("style_id") or style["id"]
            tl.style.tier = int(style["tier"])
            tl.style.palette = dict(style["palette"])
            tl.style.fonts = dict(style["fonts"])
            if style.get("color_grade"):
                tl.style.color_grade = ColorGrade.model_validate(style["color_grade"])
            if isinstance(style.get("caption_style"), dict):
                tl.style.caption_style = dict(style["caption_style"])
            if isinstance(style.get("transitions"), dict):
                tl.style.transitions = dict(style["transitions"])
            if isinstance(style.get("sfx_cues"), list):
                tl.style.sfx_cues = [dict(c) for c in style["sfx_cues"]]
            tl = _persist_timeline(pdir, tl, f"Auto-edit apply style {style_id}")
        steps_done.append("style_apply")

        # 4. Place primary clip + style grade + recommended camera punch-in
        rec_cam = str(style.get("recommended_camera") or "punch_in")
        init_ops: list[dict[str, Any]] = [
            {
                "op": "add_clip",
                "clip_id": "clp_main",
                "asset_id": asset_id,
                "src_in_ms": 0,
                "src_out_ms": asset["duration_ms"],
            },
            {
                "op": "set_camera_move",
                "clip_id": "clp_main",
                "move": rec_cam if rec_cam in ("static", "push_in", "pull_out", "punch_in", "glide", "whip", "shake", "drift") else "punch_in",
                "start_ms": 0,
                "end_ms": min(asset["duration_ms"], 1800),
            },
        ]
        if style.get("color_grade"):
            init_ops.append({"op": "set_color_grade", "clip_id": "clp_main", "grade": style["color_grade"]})
        tl, _ = apply_timeline_ops(str(pdir), "Auto-edit place clip, grade, and camera move", init_ops)
        steps_done.append("place_clip")

        # 5. Optional silence cutting
        if cut_silences and asset.get("has_audio"):
            try:
                sil = detect_silences(src, asset["duration_ms"], min_silence_ms=450)
                cut_ranges = [
                    {"start_ms": sp["start_ms"], "end_ms": sp["end_ms"]}
                    for sp in sil["spans"]
                    if sp["kind"] == "silence" and (sp["end_ms"] - sp["start_ms"]) >= 450
                ]
                if cut_ranges and sil["removable_silence_ms"] < int(asset["duration_ms"] * 0.9):
                    tl, _ = apply_timeline_ops(
                        str(pdir),
                        "Auto-edit cut silences",
                        [{"op": "cut_ranges", "ranges": cut_ranges}],
                    )
                    steps_done.append(f"cut_silences({len(cut_ranges)})")
            except Exception as exc:
                warnings.append(f"Silence detection skipped: {exc}")

        # 6. Optional transcription & word-level captions
        if generate_captions and asset.get("has_audio"):
            try:
                tr = transcribe_asset(str(pdir), asset_id, model_size="auto")
                if tr.get("word_count", 0) > 0:
                    cap_res = generate_captions_from_transcript(
                        str(pdir),
                        asset_id,
                        preset_id=str(style.get("caption_style", {}).get("animation") or "karaoke_gold"),
                        uppercase=bool(style.get("caption_style", {}).get("uppercase", False)),
                    )
                    steps_done.append(f"captions({cap_res.get('caption_blocks_added', 0)})")
                else:
                    warnings.append("Transcription produced 0 words; captions skipped.")
            except Exception as exc:
                warnings.append(f"ASR/captions skipped: {exc}")

        # 7. Optional CC0 SFX pack synthesis + intro cue
        sfx_assets_dir = pdir / "assets"
        if synth_sfx:
            try:
                sfx_res = synthesize_sfx_pack(str(sfx_assets_dir))
                steps_done.append(f"sfx_pack({sfx_res['count']})")
                # Wire first subtle whoosh/pop cue if clip is long enough
                cat = sfx_res.get("assets") or []
                whoosh = next((a for a in cat if a.get("tag") == "whoosh"), cat[0] if cat else None)
                if whoosh and tl.duration_ms() >= 400:
                    w_path = sfx_assets_dir / whoosh["path"]
                    if w_path.exists():
                        tl, sfx_asset = import_media(str(pdir), str(w_path), mode="reference", role="sfx")
                        end_ms = min(tl.duration_ms(), int(sfx_asset["duration_ms"]))
                        if end_ms > 0:
                            tl, _ = apply_timeline_ops(
                                str(pdir),
                                "Auto-edit add intro SFX cue",
                                [
                                    {
                                        "op": "add_audio_clip",
                                        "asset_id": sfx_asset["asset_id"],
                                        "role": "sfx",
                                        "tl_start_ms": 0,
                                        "tl_end_ms": end_ms,
                                        "src_in_ms": 0,
                                        "src_out_ms": end_ms,
                                        "gain_db": -8.0,
                                    }
                                ],
                            )
                            steps_done.append("sfx_cue")
            except Exception as exc:
                warnings.append(f"SFX synthesis skipped: {exc}")

        # 8. Honest depth readiness check (never crashes if model weights are missing)
        if style.get("requires_depth"):
            d_info = depth_available(project_dir=pdir)
            if not d_info.get("ready"):
                warnings.append(
                    d_info.get("reason")
                    or "Style supports behind-subject depth layering, but no local segmentation model is installed."
                )

        # 9. Optional render + QA inspect
        render_info: dict[str, Any] | None = None
        qa_info: dict[str, Any] | None = None
        if render:
            render_info = render_video(str(pdir), profile=profile, target_lufs=float(style.get("target_lufs", -14.0)))
            warnings.extend(render_info.pop("warnings", []))
            steps_done.append(f"render({profile})")
            qa_info = qa_inspect(str(pdir))
            steps_done.append("qa_inspect")

        tl = load_timeline(pdir)
        payload: dict[str, Any] = {
            "project_dir": str(pdir),
            "style_id": style_id,
            "revision": tl.revision,
            "duration_ms": tl.duration_ms(),
            "steps_completed": steps_done,
            "render_path": render_info.get("artifact_path") if render_info else None,
            "render": render_info,
            "qa": qa_info,
        }
        return ok_response(
            payload,
            f"Auto-edit complete ({style_id}, {tl.duration_ms()}ms, steps={len(steps_done)}"
            + (f", rendered={render_info['artifact_path']}" if render_info else "")
            + ").",
            warnings=warnings,
            revision=tl.revision,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_help(topic: str = "overview") -> dict[str, Any]:
    """Return a concise self-guide with workflows, V2 capabilities, and recommended tool chains."""
    try:
        clean_topic = str(topic or "overview").strip().lower()
        workflows = {
            "talking_head": [
                "klippo_project_create",
                "klippo_media_import",
                "klippo_transcribe_start",
                "klippo_intel_detect_silences",
                "klippo_timeline_apply_ops (cut_ranges + set_camera_move)",
                "klippo_captions_generate",
                "klippo_style_apply",
                "klippo_render_video (render_mode='unified' or 'ffmpeg')",
                "klippo_qa_inspect",
            ],
            "explainer": [
                "klippo_project_create (aspect_ratio='1:1' or '9:16')",
                "klippo_media_import (voiceover audio)",
                "klippo_transcribe_start",
                "klippo_beats_plan",
                "klippo_audio_synth_sfx",
                "klippo_render_video (render_mode='unified')",
                "klippo_qa_inspect",
            ],
            "ab_test_branches": [
                "klippo_branch_create (name='hook_a')",
                "klippo_branch_create (name='hook_b', switch=True)",
                "klippo_style_apply / klippo_timeline_apply_ops",
                "klippo_render_video",
                "klippo_branch_list",
                "klippo_branch_switch (name='hook_a')",
            ],
            "youtube_repurpose": [
                "klippo_youtube_fetch (mode='metadata' or 'audio')",
                "klippo_media_analyze (local mp3/mp4 -> transcript + WPM + silence ratio)",
                "summarize / rewrite tone / translate script (+ optional TTS or uploaded voice)",
                "klippo_style_apply (choose any of the 10 Klippo styles)",
                "klippo_scene_render_html (capture_format='jpeg') or klippo_render_video",
                "klippo_qa_inspect",
            ],
        }
        payload: dict[str, Any] = {
            "topic": clean_topic,
            "version": "0.3.0",
            "render_modes": ["ffmpeg", "unified"],
            "beat_types": list(BEAT_TYPES),
            "spring_presets": sorted(SPRING_PRESETS.keys()),
            "caption_presets": ["editorial_pill", "serif_contrast", "kinetic_bold", "minimal_glass"],
            "environments": ["dark_studio", "paper_drafting", "editorial_archival", "zine_halftone"],
            "workflows": workflows if clean_topic == "overview" else {clean_topic: workflows.get(clean_topic, [])},
        }
        return ok_response(
            payload,
            f"Klippo v0.3.0 MCP guide (topic={clean_topic}): 42 tools, YouTube/MP3 repurpose, custom HTML/SVG scenes, 8 beat types, 6 spring presets, timeline branching.",
            next=[
                {"tool": "klippo_system_doctor", "reason": "Verify ffmpeg, RAM, and optional extras"},
                {"tool": "klippo_style_list", "reason": "List all 10 original Klippo styles"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_beats_plan(
    sentences: list[str],
    *,
    style_id: str = "klippo-paper-board",
    aspect_ratio: str = "9:16",
    beat_duration_ms: int = 2200,
    layer: str = "full_scene",
) -> dict[str, Any]:
    """Build and validate a V2 declarative BeatPlan with per-sentence art direction and CC0 SFX cues."""
    try:
        clean_sentences = [str(s).strip() for s in (sentences or []) if str(s).strip()]
        if not clean_sentences:
            raise KlippoError(
                "VALIDATION_ERROR",
                "sentences must contain at least one non-empty line.",
                hint="Pass a list of spoken sentences or transcript phrases.",
            )
        dur = max(600, min(15000, int(beat_duration_ms)))
        valid_layer = layer if layer in ("behind_subject", "over_video", "full_scene") else "full_scene"
        beats: list[SceneBeat] = []
        cursor = 0
        for idx, text in enumerate(clean_sentences):
            btype = suggest_beat_type(text)
            beat = SceneBeat(
                beat_id=f"beat_{idx + 1:02d}",
                type=btype,
                start_ms=cursor,
                end_ms=cursor + dur,
                spoken_text=text,
                layer=valid_layer,  # type: ignore[arg-type]
                props={"headline": text},
            )
            beat.sfx = plan_sfx_for_beat(beat)
            beats.append(beat)
            cursor += dur

        plan = BeatPlan(
            style_id=style_id,
            aspect_ratio=aspect_ratio,
            safe_zone=default_safe_zone(aspect_ratio),
            beats=beats,
        )
        issues = validate_beat_plan(plan)
        return ok_response(
            {
                "plan": plan.model_dump(mode="json"),
                "beat_count": len(beats),
                "total_duration_ms": cursor,
                "validation_issues": issues,
                "valid": len(issues) == 0,
            },
            f"Planned {len(beats)} beat(s) ({cursor}ms, style={style_id}, valid={len(issues) == 0}).",
            warnings=issues,
            next=[
                {"tool": "klippo_audio_synth_sfx", "reason": "Generate the local CC0 SFX pack for beat cues"},
                {"tool": "klippo_render_video", "reason": "Render with render_mode='unified'"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_branch_create(
    project_dir: str,
    name: str,
    description: str = "",
    switch: bool = False,
) -> dict[str, Any]:
    """Snapshot the current timeline as a named branch (for safe A/B cuts and style experiments)."""
    try:
        res = create_branch(project_dir, name, description=description, switch=switch)
        return ok_response(
            res,
            f"Created branch '{res['branch']['name']}' (active={res['active']}, total={res['branch_count']}).",
            revision=res["branch"]["revision"],
            next=[
                {"tool": "klippo_branch_list", "reason": "Compare all branches in this project"},
                {"tool": "klippo_style_apply", "reason": "Experiment with a different style on the branch"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_branch_list(project_dir: str) -> dict[str, Any]:
    """List all named timeline branches in a project with active marker and metadata."""
    try:
        res = list_branches(project_dir)
        return ok_response(
            res,
            f"{res['count']} branch(es); active='{res['active']}'.",
            next=[{"tool": "klippo_branch_switch", "reason": "Switch active timeline to another branch"}],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_branch_switch(project_dir: str, name: str) -> dict[str, Any]:
    """Auto-save the active branch and switch timeline.json to another named branch."""
    try:
        res = switch_branch(project_dir, name)
        return ok_response(
            res,
            f"Switched branch {res['previous_branch']} -> {res['active']} (rev={res['new_revision']}).",
            revision=res["new_revision"],
            next=[
                {"tool": "klippo_render_video", "reason": "Render the active branch to compare outputs"},
                {"tool": "klippo_timeline_get", "reason": "Inspect clips on the newly active branch"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_scene_render_html(
    project_dir: str,
    html_content: str,
    output_name: str = "custom_scene.mp4",
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_ms: int = 2000,
    props: dict[str, Any] | None = None,
    seed: int = 42,
    transparent: bool = False,
    output_mode: str = "mp4",
    capture_format: str = "png",
    jpeg_quality: int = 92,
) -> dict[str, Any]:
    """Render bespoke single-file HTML/CSS/SVG animation directly with KlippoMotion and OFL fonts.

    Gives agents Remotion-like creative freedom with zero Node.js and 100% Apache-2.0.
    The HTML must define ``window.renderFrame(frameIndex, timeSec, props, seed)``.
    External network calls are blocked; output is saved safely under ``<project_dir>/media/``.
    """
    try:
        from pathlib import Path

        pdir = Path(project_dir).expanduser().resolve()
        if not (pdir / "timeline.json").exists():
            raise KlippoError("NOT_FOUND", f"Project not found: {pdir}/timeline.json")
        media_dir = pdir / "media"
        out_path = ensure_within(media_dir, output_name)
        res = render_custom_html(
            html_content,
            out_path,
            width=width,
            height=height,
            fps=fps,
            duration_ms=duration_ms,
            props=props,
            seed=seed,
            transparent=transparent,
            output_mode=output_mode,
            capture_format=capture_format,
            jpeg_quality=jpeg_quality,
        )
        return ok_response(
            res,
            f"Rendered custom HTML scene ({res['output_mode']}, {res['width']}x{res['height']}, "
            f"{res['frame_count']} frames) -> {res['artifact_path']}.",
            next=[
                {"tool": "klippo_media_import", "reason": "Import the rendered MP4 clip into timeline.json"},
                {"tool": "klippo_timeline_apply_ops", "reason": "Place the bespoke scene or PNG overlay on a track"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_audio_synth_typing(
    project_dir: str,
    timestamps_ms: list[int],
    total_duration_ms: int,
    output_name: str = "typing_sfx.wav",
    enter_ms: int | None = None,
    gain: float = 0.65,
    seed: int = 7,
) -> dict[str, Any]:
    """Synthesize a CC0 mechanical keyboard typing WAV with exact frame-locked click timestamps."""
    try:
        from pathlib import Path

        pdir = Path(project_dir).expanduser().resolve()
        if not (pdir / "timeline.json").exists():
            raise KlippoError("NOT_FOUND", f"Project not found: {pdir}/timeline.json")
        out_path = ensure_within(pdir / "media", output_name)
        res = synthesize_typing_wav(
            timestamps_ms,
            total_duration_ms,
            out_path,
            enter_ms=enter_ms,
            gain=gain,
            seed=seed,
        )
        return ok_response(
            res,
            f"Synthesized typing SFX ({res['key_count']} clicks, {res['duration_ms']}ms) -> {res['path']}.",
            next=[{"tool": "klippo_media_import", "reason": "Import the typing WAV onto an audio track"}],
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_youtube_fetch(
    url: str,
    out_dir: str,
    mode: str = "audio",
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """Fetch metadata, audio-only, or video from a YouTube URL via yt-dlp.

    If a cloud/VM IP is blocked by YouTube (HTTP 403 / bot check), returns a recoverable
    UPSTREAM_BLOCKED error asking the user to upload the .mp3/.mp4 or paste the transcript.
    """
    try:
        res = fetch_youtube_media(url, out_dir, mode=mode, timeout_sec=timeout_sec)
        hints = (
            [{"tool": "klippo_youtube_fetch", "reason": "Call with mode='audio' to download the audio stream"}]
            if mode == "metadata"
            else [{"tool": "klippo_media_analyze", "reason": "Transcribe & analyze pacing/WPM for repurposing"}]
        )
        return ok_response(
            res,
            f"YouTube {mode} fetch OK: {res.get('title') or res.get('path')}.",
            next=hints,
        )
    except Exception as exc:
        return from_exception(exc)


@mcp.tool()
def klippo_media_analyze(
    project_dir: str,
    source_path: str,
    model_size: str = "auto",
    language: str | None = None,
    min_silence_ms: int = 450,
    run_transcribe: bool = True,
) -> dict[str, Any]:
    """Import a local MP3/M4A/WAV/MP4 and return transcript, WPM, and silence stats for remixing."""
    try:
        res = analyze_media_for_repurpose(
            project_dir,
            source_path,
            model_size=model_size,
            language=language,
            min_silence_ms=min_silence_ms,
            run_transcribe=run_transcribe,
        )
        warnings = res.pop("warnings", [])
        return ok_response(
            res,
            f"Analyzed {res['asset_id']} ({res['duration_ms']}ms, {res['word_count']} words, {res['wpm']} WPM, pace={res['pace_label']}).",
            warnings=warnings,
            revision=res.get("revision"),
            next=[
                {"tool": "klippo_style_list", "reason": "Pick one of the 10 Klippo styles for republishing"},
                {"tool": "klippo_beats_plan", "reason": "Plan visual beats from the summarized or translated script"},
                {"tool": "klippo_captions_generate", "reason": "Generate word-level captions from the transcript"},
            ],
        )
    except Exception as exc:
        return from_exception(exc)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

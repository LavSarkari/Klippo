---
name: klippo-edit
description: >-
  Use this skill when creating, inspecting, editing, rendering, or QA-checking
  video projects with the Klippo local MCP server and FFmpeg vertical slice.
---

# Klippo Video Editing Workflow

Follow this step-by-step workflow to produce a validated, playable video using Klippo's MCP tools.

> **Plugin packaging note:** During local development, `plugins/klippo/mcp_config.json` uses `uv run --directory <repo_root> klippo-mcp` rather than `${PLUGIN_ROOT}/..` because `agy plugin install` may copy only the plugin subdirectory. For standalone distribution, switch to an installed package entrypoint (e.g., `uvx klippo`) and verify locally with `agy plugin validate --strict`.

## 1. Verify Environment

Call `klippo_system_doctor()` to confirm:
- `ffmpeg` and `ffprobe` are installed and discoverable.
- Required filters (`ass` or `subtitles`, `drawtext`, `loudnorm`) and available H.264 encoders.
- Recommended rendering profile (`recommended_profile`).

## 2. Create or Open Project

- **New project:** Call `klippo_project_create(project_dir, name, aspect_ratio="9:16", fps=30)`.
  - Supported aspect ratios: `"9:16"`, `"1:1"`, `"16:9"`.
- **Existing project:** Call `klippo_timeline_get(project_dir)` to read the current `revision`, `assets`, and `tracks`.

## 3. Probe & Import Media

1. Optionally call `klippo_media_probe(path)` to inspect source duration (`duration_ms`), resolution, frame rate, and audio stream details before importing.
2. Call `klippo_media_import(project_dir, source_path, mode="reference", role="primary")` to hash, probe, and register the asset in `timeline.json`.
   - Record the returned `asset_id` and `duration_ms`.

## 4. Apply Non-Destructive Timeline Edits

Use `klippo_timeline_apply_ops(project_dir, summary, ops)` to batch related edits into a single atomic, undoable revision:

- **`add_clip`**: Place an imported asset range (`src_in_ms`, `src_out_ms`) onto the video track.
- **`trim_clip`**: Adjust an existing clip's source in/out bounds without touching the original file.
- **`cut_ranges`**: Ripple-delete unwanted millisecond ranges across linked tracks.
- **`add_caption_block`**: Add timed caption text/words inside the safe zone.
- **`set_color_grade`**: Apply deterministic color adjustments (e.g., contrast, saturation, brightness).

To revert or reapply an edit batch:
- `klippo_history_undo(project_dir, steps=1)`
- `klippo_history_redo(project_dir, steps=1)`

Always re-read `klippo_timeline_get(project_dir)` if you need to verify the updated clip IDs or duration after applying ops.

## 5. Render Video

Call `klippo_render_video(project_dir, output_path=None, profile="draft", target_lufs=-14.0)`:
- Use `profile="draft"` for fast iteration and visual checks.
- Use `profile="final"` for full-resolution delivery output.
- Inspect the returned `warnings` list (for example, if `drawtext` fallback was used instead of `libass`) and verify `ok` is `true`.

## 6. Inspect Output (Required Before Done)

Call `klippo_qa_inspect(project_dir, timestamps_ms=None)` to:
- Extract up to 4 still frames from the rendered MP4.
- Run automated zero-token checks (output exists, duration > 0, black-frame luminance check).
- Review any returned frame paths or `ImageContent` and report any `warn`/`fail` checks to the user before finalizing.

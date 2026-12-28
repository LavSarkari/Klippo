---
name: klippo-edit
description: >-
  Use this skill when creating, inspecting, editing, rendering, or QA-checking
  video projects with the Klippo local MCP server and FFmpeg/Playwright pipeline.
---

# Klippo Video Editing Workflow

Follow this step-by-step workflow to produce a validated, playable video using Klippo's MCP tools.

> **Plugin packaging note:** `plugins/klippo/mcp_config.json` uses portable `uvx --from git+https://github.com/LavSarkari/Klippo.git klippo-mcp` with no hardcoded machine paths, so it works across Linux, macOS, and Windows wherever `uv` and `ffmpeg` are installed.

## 1. Verify Environment

Call `klippo_system_doctor()` to confirm:
- `ffmpeg` and `ffprobe` are installed and discoverable.
- Required filters (`ass` or `subtitles`, `drawtext`, `loudnorm`) and available H.264 encoders.
- Recommended rendering profile (`recommended_profile`).

Call `klippo_style_list()` to inspect:
- All **10 original Klippo styles** (`klippo-clean-cuts`, `klippo-depth-card`, `klippo-prism-loop`, `klippo-impact-slab`, `klippo-gilded-talk`, `klippo-paper-board`, `klippo-zine-frame`, `klippo-stage-type`, `klippo-velvet-stage`, `klippo-editorial-cutout`).
- Tier 2 HTML motion graphics readiness (`motion.ready` — requires Playwright + Chromium).
- Subject depth segmentation readiness (`depth.ready` — honestly reports `false` unless local `.tflite`/`.task` model weights are present via `KLIPPO_SEGMENTER_MODEL` or `~/.klippo/models/selfie_segmenter.tflite`).

### Optional Voiceover Setup (`edge-tts`)

For natural, human-sounding voiceovers (English, Hindi, Spanish, French, etc.) without paid APIs:
- **Included in `[ingest]` extra:** `uv sync --extra ingest` or `uvx --from "klippo[asr,motion,intel,depth,ingest] @ git+https://github.com/LavSarkari/Klippo.git" klippo-mcp`
- **Quick one-off generation (works in VMs too):**
  ```bash
  uvx edge-tts --voice en-US-AndrewMultilingualNeural --rate="+2%" --text "Your script line" --write-media vo_01.mp3
  ```
- **List voices for any language/accent:** `uvx edge-tts --list-voices` (e.g., `en-US-AndrewMultilingualNeural`, `en-IN-PrabhatNeural`, `hi-IN-SwaraNeural`, `en-GB-RyanNeural`).
- **Reliability tip:** Add a short retry loop (3–4 attempts) around `edge-tts` calls in batch scripts to handle occasional transient network exits, then probe each generated `.mp3` with `klippo_media_probe` before cutting visual scenes to match actual spoken durations.
- **Note:** `edge-tts` requires outbound internet access to Microsoft Edge's TTS endpoint; if offline, ask the user to upload their own `.mp3`/`.wav` voiceover instead.

## 2. Quick One-Shot Recipe (Optional)

For fast end-to-end editing from a single raw clip, call:
`klippo_auto_edit(project_dir, source_path, style_id="klippo-clean-cuts", profile="draft", aspect_ratio="9:16", generate_captions=True, cut_silences=True, synth_sfx=True, render=True)`

It creates/loads the project, imports the source, applies the style (`color_grade`, `caption_style`, `transitions`, `sfx_cues`), places the clip with a camera move, optionally cuts silences, transcribes + generates captions, synthesizes the 7 CC0 SFX pack (`whoosh`, `pop`, `hit`, `riser`, `tick`, `shutter`, `sub_boom`), gracefully skips unavailable ASR/depth with warnings, renders, and runs `klippo_qa_inspect`.

## 3. Manual Project & Media Setup

- **New project:** `klippo_project_create(project_dir, name, aspect_ratio="9:16", fps=30)` (supports `"9:16"`, `"1:1"`, `"16:9"`, and rational NTSC frame rates like `29.97` → `30000/1001`).
- **Existing project:** `klippo_timeline_get(project_dir)` to read current `revision`, `assets`, and `tracks`.
- **Probe & import:** `klippo_media_probe(path)` then `klippo_media_import(project_dir, source_path, mode="reference", role="primary"|"broll"|"music"|"sfx"|"image")`.

## 4. Apply Non-Destructive Timeline Edits

Use `klippo_timeline_apply_ops(project_dir, summary, ops)` to batch edits into a single atomic, lock-protected, undoable revision:

- **`add_clip`**: Place a video asset range onto the main video track (preserves `transform`, `color_grade`, `camera_keyframes`, `fade_in_ms`, `fade_out_ms`, `audio_fade_ms`).
- **`trim_clip`**: Adjust source in/out bounds or playback `speed` without touching the original file.
- **`cut_ranges`**: Ripple-delete unwanted millisecond ranges across **video and linked tracks** (`captions`, `graphics`, `audio`) so timestamps stay synchronized.
- **`add_caption_block`** / **`clear_captions`**: Add or clear timed caption blocks.
- **`add_audio_clip`**: Place music or SFX cues onto role-specific audio tracks.
- **`add_graphics_clip`**: Place a Tier 2 PNG-sequence or image overlay (`render_behind_subject: true` for behind-speaker layering when depth is ready, `false` for foreground).
- **`add_broll_clip`**: Place a B-roll overlay clip on the foreground graphics track.
- **`remove_clip`**: Remove a clip by `clip_id` (optionally rippling video track).
- **`set_color_grade`**: Apply grade preset, brightness, contrast, saturation, grain, vignette, or `lut_path`.
- **`set_camera_move`**: Add camera motion keyframes (`static`, `push_in`, `pull_out`, `punch_in`, `glide`, `whip`, `shake`, `drift`).
- **`set_transition`**: Configure cut transitions (`hard`, `crossfade`, `whip`, `flash` + `crossfade_ms`).
- **`set_style`** / **`set_canvas`**: Patch timeline style config or canvas dimensions/fps.

Undo/redo: `klippo_history_undo(project_dir, steps=1)` and `klippo_history_redo(project_dir, steps=1)`.

## 5. Supporting Tools

- **Style apply:** `klippo_style_apply(project_dir, style_id, accent_color=None, seed=None)`
- **Audio SFX & catalog:** `klippo_audio_synth_sfx(assets_dir)`, `klippo_audio_synth_typing(...)`, `klippo_audio_catalog(assets_dir, role=None, mood=None)`, `klippo_audio_measure_lufs(media_path)`
- **YouTube & audio repurpose:** `klippo_youtube_fetch(url, out_dir, mode="metadata"|"audio"|"video")` (honest `UPSTREAM_BLOCKED` fallback if YouTube returns HTTP 403/bot checks) and `klippo_media_analyze(project_dir, source_path, run_transcribe=True, ...)` (local MP3/M4A/WAV/MP4 analysis, silence detection, WPM/pace stats)
- **Depth segmentation:** `klippo_depth_segment(project_dir, asset_id)` (gracefully returns `ok=false` with actionable warning if no `.tflite`/`.task` model is installed)
- **Tier 2 graphics:** `klippo_graphics_render_template(template_id, out_dir, ...)`
- **Bespoke HTML/CSS/SVG scenes:** `klippo_scene_render_html(project_dir, html_content, output_name, width=1920, height=1080, fps=24, duration_ms=..., output_mode="mp4", capture_format="jpeg", jpeg_quality=92)` — injects `KlippoMotion` springs and bundled OFL fonts (`Inter`, `Anton`, `Instrument Serif`), blocks all external network traffic, and writes strictly under `<project_dir>/media/`. **Use `capture_format="jpeg"` for opaque MP4 scenes (4–6× faster than PNG).**
- **Art-direction beat planner:** `klippo_beats_plan(sentences, style_id=..., aspect_ratio=...)` — maps each spoken sentence to one of 8 visual beat archetypes with safe-zone checks and CC0 SFX cues.
- **Git-style timeline branches:** `klippo_branch_create(project_dir, name, switch=False)`, `klippo_branch_list(project_dir)`, `klippo_branch_switch(project_dir, name)` — safely A/B test multiple hooks/styles; switching auto-saves the outgoing branch.
- **Self-guide:** `klippo_help(topic="overview"|"talking_head"|"explainer"|"ab_test_branches"|"youtube_repurpose")`
- **External assets:** `klippo_sources_list()`, `klippo_sources_search(...)`, `klippo_sources_download(...)`
- **Interchange export:** `klippo_export_interchange(project_dir, format="srt"|"ass"|"edl")`

## 5.5 Production Lessons (Fast, Cinema-Grade Output)

- **Speed & Chromium paint:** Replace heavy live `filter: blur(>20px)` and `backdrop-filter` with CSS `radial-gradient` glows; stream opaque MP4s with `capture_format="jpeg"`.
- **Visual direction:** Favor full-bleed edge-to-edge photography/footage with Ken Burns motion over tiny cards floating in empty white space; use pure-vector SVG marks instead of JPEG logos; avoid jarring white flashes or redundant sweeping playhead bars.
- **Audio-first choreography:** Probe/generate voiceover first and cut visual scenes to actual spoken durations; use `synthesize_typing_wav` with the **exact same** JS character timestamp array for `±0 ms` typing sync; apply sidechain ducking and normalize to `-14 LUFS`.

## 6. Render & Inspect Output (Required Before Done)

1. `klippo_render_video(project_dir, output_path=None, profile="draft"|"final", target_lufs=-14.0, render_mode="ffmpeg"|"unified")`
2. `klippo_qa_inspect(project_dir, timestamps_ms=None)` — checks file existence, duration, black-frame luminance, A/V drift, LUFS, and safe-zone margins, and exports preview stills + contact sheet.
3. Review `warnings`, `next` action hints, and any `warn`/`fail` checks before reporting completion.


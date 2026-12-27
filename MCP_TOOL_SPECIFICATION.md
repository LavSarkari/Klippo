# Klippo — MCP Tool Specification

All Klippo tools follow the **Model Context Protocol** specification, use strict JSON Schema validation (generated from Pydantic v2 models), return structured JSON alongside concise human-readable text (`content` + `structuredContent`), and enforce safe error handling.

**Naming Convention:** `klippo_<domain>_<action>` (snake_case). When bundled inside the Antigravity plugin `klippo`, Antigravity namespaces the server as `klippo_klippo` (or as configured in `mcp_config.json`).

**Payload Limit Note:** Antigravity persists up to **1 MiB** per `CallToolResult` on trajectory steps. Large transcripts, word arrays, or frame series are written to project files and returned as paginated slices or file paths + compact summaries.

---

## 1. Standard Response & Error Envelope

Every tool returns:
```json
{
  "ok": true,
  "data": { },
  "summary": "Human-readable 1-line outcome for CLI and model context.",
  "warnings": [],
  "revision": 12
}
```

On error:
```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Cut range end_ms (14200) exceeds asset duration_ms (12050).",
    "recoverable": true,
    "hint": "Use klippo_media_probe to inspect actual asset duration."
  }
}
```

Standard error codes: `NOT_FOUND`, `VALIDATION_ERROR`, `PATH_DENIED`, `DEPENDENCY_MISSING`, `UNSUPPORTED_HARDWARE`, `JOB_NOT_FOUND`, `JOB_CANCELLED`, `FFMPEG_ERROR`, `RENDER_FAILED`.

---

## 2. Asynchronous Job Lifecycle (For Long Operations)

Because Antigravity's default MCP tool timeout is **180 s**, operations that may exceed ~15 s (`transcribe`, `segment`, `render`, `analyze_reference`) support `async_mode: true` and return:
```json
{
  "job_id": "job_01j...",
  "status": "queued | running | completed | failed | cancelled",
  "progress": 0.42,
  "stage": "encoding_video",
  "poll_after_sec": 3,
  "artifact_path": null
}
```
Job manifests are persisted atomically to `<project>/.cache/jobs/<job_id>.json` (with PID, stage, progress, temp output path, and status) so `stdio` server restarts can reconcile or clean up orphaned FFmpeg processes instead of losing job state. For fast Phase 1 draft renders (<15 s), synchronous execution is the simpler default.

---

## 3. Tool Catalog

### 3.1 System & Diagnostics

#### `klippo_system_doctor`
Checks environment readiness without mutating anything.
- **Params:** `{}`
- **Returns:** `python_version`, `os`, `ram_gb`, `free_disk_gb`, `ffmpeg` (`found`, `version`, `path`, `is_gpl`, `hw_encoders[]`, `security_warning`), `whisper_ready`, `mediapipe_ready`, `chromium_ready`, `recommended_profile` (`low_spec` | `recommended` | `creator_gpu`).

#### `klippo_job_status` / `klippo_job_cancel`
- `klippo_job_status(job_id: string)` → returns job state, progress `0.0..1.0`, stage, logs tail (max 20 lines), output artifact path.
- `klippo_job_cancel(job_id: string)` → terminates child FFmpeg/worker process cleanly and removes partial output files.

---

### 3.2 Project & Memory Management

#### `klippo_project_create`
Creates a project folder (`timeline.json`, `brief.json`, `media/`, `transcripts/`, `history/`, `qa/`, `renders/`, `.cache/`).
- **Params:**
  - `project_dir` (string, required)
  - `name` (string, required)
  - `aspect_ratio` (`"9:16" | "1:1" | "16:9"`, default `"9:16"`)
  - `fps` (number, default `30`)
  - `style_id` (string, optional, e.g. `"klippo-clean-cuts"`)
- **Returns:** Initialized project summary, resolved path, `revision: 0`.

#### `klippo_project_status`
Re-read routine: returns current `revision`, `timeline` summary (track counts, duration, assets, active style), `brief`, pending QA issues, and recent history entries.
- **Params:** `project_dir` (string), `include_clips` (bool, default `false` — keeps token cost low)
- **Returns:** Compact project snapshot.

#### `klippo_memory_get` / `klippo_memory_update`
Reads or updates persistent user preferences (`memory.json`: preferred fonts, accent colors, caption density, music ducking dB, default aspect, safe-zone preset) and project `brief.json`.
- **Params (`update`):** `scope` (`"global" | "project"`), `project_dir` (optional), `patch` (object).

---

### 3.3 Media Ingestion & Probing

#### `klippo_media_import`
Registers a local video, audio, or image file into `<project>/media/` (copy or symlink/reference), runs `ffprobe`, computes SHA-256 hash.
- **Params:**
  - `project_dir` (string)
  - `source_path` (string)
  - `mode` (`"copy" | "reference"`, default `"reference"` to save disk space on 8 GB machines)
  - `role` (`"primary" | "broll" | "music" | "sfx" | "image"`, default `"primary"`)
- **Returns:** `MediaAsset` (`asset_id`, `path`, `sha256`, `duration_ms`, `width`, `height`, `fps`, `is_vfr`, `rotation`, `has_audio`, `sample_rate`, `channels`).

#### `klippo_media_probe`
Runs `ffprobe` on any path without importing it.
- **Params:** `path` (string)
- **Returns:** Same metadata structure as `MediaAsset` (minus `asset_id`).

#### `klippo_media_list`
Lists all imported media assets in a project.
- **Params:** `project_dir` (string)

---

### 3.4 Transcription & Alignment

#### `klippo_transcribe_start`
Extracts 16 kHz mono WAV and transcribes speech locally with word-level timestamps.
- **Params:**
  - `project_dir` (string)
  - `asset_id` (string)
  - `model_size` (`"tiny" | "base" | "small" | "medium" | "large-v3-turbo"`, default auto by RAM)
  - `language` (string, optional ISO-639-1; auto-detect if omitted)
  - `provider` (`"faster_whisper" | "whisperx"`, default `"faster_whisper"`)
  - `async_mode` (bool, default `true`)
- **Returns:** `job_id` or completed `transcript_id`, `word_count`, `duration_ms`, `language`, `transcript_path`.

#### `klippo_transcribe_read`
Returns token-efficient transcript text with word IDs, optional timestamps, and flagged pauses/fillers/retakes.
- **Params:**
  - `project_dir` (string)
  - `asset_id` (string)
  - `offset_word` (int, default `0`)
  - `limit_words` (int, default `300`)
  - `include_timestamps` (bool, default `true`)
  - `format` (`"compact" | "json"`, default `"compact"`)
- **Returns:** Paginated transcript slice with `w_0001`-style stable word IDs so the LLM can issue exact cuts.

---

### 3.5 Video Intelligence & Cut Planning

#### `klippo_intel_detect_silences`
Detects speech vs. silence spans using Silero VAD (fallback: FFmpeg `silencedetect`).
- **Params:**
  - `project_dir` (string), `asset_id` (string)
  - `min_silence_ms` (int, default `350`)
  - `speech_pad_ms` (int, default `120`)
  - `threshold` (float, default `0.5`)
- **Returns:** List of `{start_ms, end_ms, kind: "speech" | "silence"}` spans and total removable ms.

#### `klippo_intel_detect_scenes`
Detects shot cuts using PySceneDetect (fallback: FFmpeg scene filter).
- **Params:** `project_dir` (string), `asset_id` (string), `detector` (`"content" | "adaptive"`, default `"adaptive"`)
- **Returns:** List of `{start_ms, end_ms, score}`, `cuts_per_minute`, `avg_shot_ms`.

#### `klippo_intel_plan_cleanup`
Produces a **dry-run** cut plan combining Silero VAD silences, filler words (`um`, `uh`, `like`, configurable list), and repeated-take candidates. Does **not** mutate `timeline.json` until applied.
- **Params:**
  - `project_dir` (string), `asset_id` (string)
  - `remove_silences` (bool, default `true`)
  - `remove_fillers` (bool, default `true`)
  - `detect_retakes` (bool, default `true`)
  - `min_pause_ms` (int, default `400`)
- **Returns:** `plan_id`, `kept_ranges[]`, `removed_ranges[]` (with reason + transcript snippet), `before_ms`, `after_ms`, `time_saved_pct`.

#### `klippo_intel_segment_subject`
Generates cached cross-platform person/background alpha matte via MediaPipe ONNX for behind-head typography/cards.
- **Params:** `project_dir` (string), `asset_id` (string), `start_ms` (int, optional), `end_ms` (int, optional), `async_mode` (bool, default `true`)
- **Returns:** `job_id` or `matte_id`, `matte_path`, `avg_head_bbox` (used for automated safe-zone QA!).

---

### 3.6 Timeline Manipulation & Undo/Redo

#### `klippo_timeline_get`
Returns the current `timeline.json` (or filtered slice by track/time window).
- **Params:** `project_dir` (string), `track_types` (string[], optional), `start_ms` (int, optional), `end_ms` (int, optional)

#### `klippo_timeline_apply_ops`
Atomically validates and applies a batch of typed timeline operations as **one undo revision**. Rejects the entire batch if any validation invariant fails.
- **Params:**
  - `project_dir` (string)
  - `summary` (string, required — stored in `history/`)
  - `expected_revision` (int, optional optimistic concurrency guard)
  - `dry_run` (bool, default `false`)
  - `ops` (array of typed ops):
    - `add_clip` / `update_clip` / `remove_clip`
    - `split_clip` / `trim_clip` / `set_clip_speed`
    - `cut_ranges` (ripple-delete ms ranges across linked tracks)
    - `cut_words` (ripple-delete by transcript word IDs)
    - `add_track` / `remove_track` / `set_track_mute`
    - `add_caption_block` / `update_caption_style`
    - `add_graphic` / `update_graphic`
    - `add_audio_event` (SFX or music bed)
    - `set_camera_keyframe`
    - `set_color_grade`
- **Returns:** `new_revision`, `changed_counts`, `duration_ms`, `warnings[]`.

#### `klippo_timeline_export_code` / `klippo_timeline_import_code`
Prints or atomically applies a human/agent-readable declarative YAML/JSON timeline spec (parity with OrionEdits' `eli source print/apply`).

#### `klippo_history_list` / `klippo_history_undo` / `klippo_history_redo` / `klippo_history_checkpoint`
- `klippo_history_list(project_dir, limit=20)` → revisions with timestamps & summaries.
- `klippo_history_undo(project_dir, steps=1)` → restores prior revision.
- `klippo_history_redo(project_dir, steps=1)` → reapplies undone revision.
- `klippo_history_checkpoint(project_dir, label)` → pins a named snapshot.

---

### 3.7 Styles, Captions, Audio & Creator-Style Replication

#### `klippo_style_list`
Lists built-in original styles (all 9 reference categories + `klippo-clean-cuts`) and saved user/creator style profiles.
- **Params:** `include_schema` (bool, default `false`)

#### `klippo_style_apply`
Applies a style preset (typography tokens, caption style, color look, transition defaults, camera cadence, Tier 2 template bindings) to the project as one undo revision.
- **Params:**
  - `project_dir` (string)
  - `style_id` (string)
  - `accent_color` (hex string, optional override)
  - `aspect_ratio` (optional override)
  - `allow_tier2` (bool, default `true` — gracefully falls back to Tier 1 if Chromium unavailable)

#### `klippo_captions_generate`
Populates the `captions` track from the project transcript using word-level grouping rules (`max_words_per_line`, `highlight_mode`: `"karaoke" | "pop" | "underline" | "none"`, safe-zone bottom margin).
- **Params:** `project_dir` (string), `preset_id` (string), `max_words` (int, default `3`), `uppercase` (bool, default `false`)

#### `klippo_audio_list_assets`
Lists locally bundled/user-added CC0 or CC-BY SFX/music assets with mood tags, BPM, duration, and **explicit license/attribution string**.
- **Params:** `kind` (`"sfx" | "music" | "all"`), `mood` (string, optional)

#### `klippo_style_analyze_reference`
Analyzes 1–5 **user-supplied local reference videos** to extract quantitative editing grammar (`cuts_per_minute`, `avg_shot_ms`, `speech_density`, `dominant_palette_hex[]`, `contrast_profile`, `overall_lufs`). *(Note: burned-in caption word counts and isolated music-bed dB are excluded until optional OCR / source-separation deps are added.)* Never copies media frames or audio.
- **Params:** `project_dir` (string), `video_paths` (string[]), `save_as_style_id` (string), `async_mode` (bool, default `true`)
- **Returns:** `style_profile_path` and structured `StyleProfile` summary.

---

### 3.8 Rendering & Visual QA

#### `klippo_render_video`
Compiles `timeline.json` and renders draft or final MP4.
- **Params:**
  - `project_dir` (string)
  - `output_path` (string, optional — defaults to `<project>/renders/<name>_<profile>.mp4`)
  - `profile` (`"draft" | "final" | "export_matrix"`, default `"final"`)
  - `aspect_ratios` (string[], optional for `export_matrix`)
  - `encoder` (`"auto" | "libx264" | "h264_nvenc" | "h264_qsv" | "h264_amf" | "h264_videotoolbox"`, default `"auto"`)
  - `target_lufs` (number, default `-14.0`)
  - `async_mode` (bool, default `true`)
- **Returns:** `job_id` or completed artifact metadata (`path`, `size_bytes`, `duration_ms`, `measured_lufs`, `true_peak_db`, `render_time_sec`, `attributions[]`).

#### `klippo_qa_inspect`
Renders selected QA still frames + runs automated zero-token checks (black/frozen frames, text/face occlusion using MediaPipe bbox, safe-zone clipping, contrast ratio, LUFS check). Returns resized JPEG/PNG stills as MCP `ImageContent` so the multimodal agent inspects visually before finishing.
- **Params:**
  - `project_dir` (string)
  - `timestamps_ms` (int[], optional — defaults to smart auto-picks: hook, 1st cut, graphic peaks, end; max 8 frames)
  - `draw_guides` (bool, default `true` — overlays TikTok/Reels/Shorts safe-zone box & face bbox)
  - `use_final_render` (bool, default `false` — renders directly from timeline at draft speed if no final MP4 exists)
- **Returns:** `checks[]` (`status: "pass" | "warn" | "fail"`, `rule`, `timestamp_ms`, `detail`), `images[]` (MCP `ImageContent` 540px wide max).

---

### 3.9 Optional Interchange Export

#### `klippo_export_interchange`
Exports the timeline cut structure and subtitles for external finishing.
- **Params:** `project_dir` (string), `format` (`"srt" | "ass" | "edl_cmx3600" | "otio"`), `output_path` (string, optional)

---

### 3.10 Optional Antigravity MCP App Resource

- **Resource URI:** `ui://klippo/studio.html` (`mimeType: "text/html;profile=mcp-app"`)
- **Tool:** `klippo_studio_open(project_dir: string)`
  - `_meta.ui.resourceUri`: `"ui://klippo/studio.html"`
  - `_meta["com.google.antigravity/ui"].entrypoints`: `[{"type": "aux_pane", "title": "Klippo Studio", "tabKey": "resourceUri"}]`
  - **CLI/IDE fallback:** Returns plain-text project status summary and path to latest QA contact sheet.

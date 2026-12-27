# Klippo — Implementation Roadmap

> **Status (2026-12-27):** Phases 0–4 core features are now implemented and verified locally (`uv run pytest -v`: **46 passed**; `uv run python scripts/smoke_test_mcp.py`: **`SMOKE_TEST_PASSED`**, **33 FastMCP tools**). Shipped: **14 timeline ops** with linked-track rippling & `.timeline.lock`, **10 original styles** (all `color_grade.preset` aligned) sharing **6 aspect-aware Tier 2 HTML/CSS/SVG templates**, **3 bundled SIL OFL 1.1 font families** (`Inter`, `Anton`, `Instrument Serif`), **7 CC0 synthesized SFX**, **3 plugin skills** (`klippo-edit`, `klippo-styles`, `klippo-sources`), `studio.html`, and `klippo_auto_edit`. Remaining external/optional items: `agy` CLI validation (absent on this VM), user-supplied MediaPipe `.tflite`/`.task` model (`depth_available()` honestly reports `ready: false` until provided), live OrionEdits video playback comparison outside the sandbox, and optional WhisperX/OTIO/TTS/community registry.

Each phase produces a **working, testable vertical slice** with clear acceptance criteria.

---

## Phase 0 — Environment & Antigravity Compatibility Spike (3–5 days)

**Goal:** Validate Antigravity plugin/MCP assumptions before writing feature code.
- Create minimal Python `FastMCP` server (`pyproject.toml`, `uv` lockfile) with `klippo_system_doctor`.
- Create `plugins/klippo/plugin.json`, `mcp_config.json`, `hooks.json`, `rules/AGENTS.md`, and 1 sample `SKILL.md`.
- **Verify explicitly:**
  - `agy plugin validate ./plugins/klippo --strict` passes.
  - `${PLUGIN_ROOT}` and `${PLUGIN_DATA}` expansion works inside `mcp_config.json` on Linux **and** Windows.
  - Tool discovery, `timeoutSeconds`, and `ImageContent` multimodal return work in Antigravity App **and** CLI.
  - Confirm `klippo setup-ffmpeg` downloads SHA-256-verified static FFmpeg cleanly into user space.
- **Exit Criteria:** Green smoke test in Antigravity returning hardware profile + 1 test image frame.

---

## Phase 1 — Smallest Viable Editor (SVA / Tier 1 FFmpeg-Only) (2–3 weeks)

**Goal:** End-to-end working short-form editing workflow on **8 GB RAM CPU-only** Windows & Linux machines — zero Chromium, zero segmentation needed yet.
- Implement:
  - Media ingestion & `ffprobe` probing (`klippo_media_import`, `probe`, `list`).
  - `faster-whisper` (`int8`) transcription + paginated transcript reading (`klippo_transcribe_*`).
  - Silero VAD silence detection + filler/retake dry-run planner (`klippo_intel_detect_silences`, `plan_cleanup`).
  - `timeline.json` v1.0 Pydantic schema + atomic writes + `history/` undo/redo (`klippo_timeline_apply_ops`, `klippo_history_*`).
  - ASS/libass karaoke captions (`klippo_captions_generate`).
  - Tier 1 FFmpeg rendering pipeline: cuts, concat, color presets, `sidechaincompress` music ducking, `loudnorm` `-14 LUFS`, draft/final profiles, async job lifecycle (`klippo_render_video`, `job_status`, `job_cancel`).
  - Visual QA still export + automated black/frozen/LUFS checks (`klippo_qa_inspect`).
  - Baseline style: `klippo-clean-cuts`.
  - Bundled original CC0/synthesized starter SFX pack with `assets/catalog.json` license metadata.
- **Exit Criteria:** Give Antigravity a raw 60 s talking-head MP4 → outputs a tight, captioned, music-ducked, `-14 LUFS` 9:16 MP4 with verified QA stills in <3 min on CPU-only hardware.

---

## Phase 2 — Tier 2 Motion Graphics & Cross-Platform Segmentation (3–4 weeks)

**Goal:** Achieve visual parity with OrionEdits' signature layered motion-graphics looks on **both Linux and Windows**.
- Implement:
  - Optional headless Chromium frame capture (`klippo setup-motion`, `playwright install chromium-headless-shell`, `--no-browser-gpu` default on CPU).
  - Minimal HTML/CSS/SVG/Canvas template contract (`window.renderFrame(i, t)`), network-blocked.
  - Cross-platform person segmentation using **MediaPipe** (Apache-2.0) with cached alpha mattes + edge feathering + head bounding box extraction.
  - Automated safe-zone & face-occlusion QA checks using face bbox.
  - Ship original implementations of the first 5 high-impact styles:
    1. `klippo-depth-card` (Layercut ref)
    2. `klippo-impact-slab` (Eclipse ref)
    3. `klippo-gilded-talk` (Aurora ref)
    4. `klippo-paper-board` (Explainer ref)
    5. `klippo-zine-frame` (Retro ref)
- **Exit Criteria:** Behind-head typography renders cleanly on **both Linux and Windows** CPU-only machines; safe-zone QA flags text overlapping speaker face.

---

## Phase 3 — Full Style Parity, Creator Style Profiles & Faceless Story Mode (3–4 weeks)

**Goal:** Complete all 9 original style categories + creator-style analysis + interchange exports.
- Ship remaining 4 original styles:
  6. `klippo-prism-loop` (Spiral ref)
  7. `klippo-stage-type` (Billboard ref)
  8. `klippo-velvet-stage` (Wine ref)
  9. `klippo-editorial-cutout` (Vox Collage ref)
- Implement `klippo_style_analyze_reference` (PySceneDetect + palette K-means + pacing + caption metrics → inspectable `style_profile.json`).
- Implement `memory.json` ("Your taste") + `klippo_timeline_export_code` / `import_code` (YAML/JSON round-trip).
- Add optional **WhisperX** forced alignment adapter (with explicit license warnings for non-EN alignment models).
- Add optional **interchange exporters**: `.srt`, `.ass`, CMX 3600 `.edl`, and OpenTimelineIO (`.otio`).
- Add optional `export_matrix` batch multi-aspect rendering (9:16 + 1:1 + 16:9 from one timeline).
- **Exit Criteria:** All 9 original styles render reproducibly with deterministic seeds; creator-style profile extracted from 3–5 local clips reapplies pacing/palette/captions cleanly.

---

## Phase 4 — Interactive Antigravity MCP App & Community Ecosystem (3+ weeks)

**Goal:** Elevate UX beyond OrionEdits with an open, extensible plugin/template ecosystem.
- Build optional **Antigravity MCP App** (`ui://klippo/studio.html`, `aux_pane` entrypoint): interactive track bar, clickable transcript word cutting, QA still scrubber, Undo/Redo, style switcher.
- Ensure seamless plain-text degradation on Antigravity CLI/IDE.
- Publish open JSON template spec so community contributors can PR new caption presets, motion templates, and OFL font packs.
- Optional pluggable adapters (user-supplied, never required): local TTS (e.g., Piper) for faceless `klippo-editorial-cutout` narration, optional `yt-dlp` helper, optional Streamable HTTP server mode for LAN GPU render boxes.

---

## Cross-Cutting Testing & CI Strategy

- **Unit tests (`pytest`):** Pydantic timeline validation, cut-math invariants, ripple deletes, undo/redo stack, path-traversal rejection, filtergraph builder snapshots.
- **Golden render tests:** Render tiny synthetic 3 s test clips in CI against pinned FFmpeg versions (6.x, 7.x, 8.x), verifying duration, resolution, audio LUFS within ±0.5 dB, and perceptual frame hash stability (seeded determinism).
- **Cross-platform matrix:** GitHub Actions on `ubuntu-latest` and `windows-latest` (plus `macos-latest` best-effort).
- **License CI gate:** Automated check ensuring no GPL-3.0 / CC-BY-NC / source-available package enters core `pyproject.toml`.

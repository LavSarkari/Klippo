# Klippo — Target Specification vs. OrionEdits (`PRODUCT_RESEARCH.md`)

This document is the **north-star comparison** between OrionEdits' publicly advertised capabilities ([PRODUCT_RESEARCH.md](PRODUCT_RESEARCH.md)) and what **Klippo** is building — running **100% locally on the user's machine** via structured MCP tools and `SKILL.md` playbooks, with zero cloud backend or mandatory paid APIs.

**Status Legend:** `DONE` (built & tested) · `P1.5/P2` (current build) · `P3` (Sound/Camera/Motion) · `P4` (Cross-Platform Depth) · `P5` (Styles/Memory/Cloning/UI)

---

## 1. Core Capabilities Target Matrix

| Capability (`PRODUCT_RESEARCH.md`) | OrionEdits (Publicly Advertised) | Klippo Today (Verified Local Build) | Klippo Target (End State) | Local Engine / MCP Tool | Target Phase | Advantage / Difference |
|---|---|---|---|---|---|---|
| **Local MCP server** | Closed binary, macOS/Windows only | `DONE` (`klippo-mcp`, **33 FastMCP tools**, Linux/Win/Mac via `uvx`; `klippo_auto_edit` added) | Native Antigravity plugin + standalone `uvx` stdio | `FastMCP` (`mcp>=1.6,<2`) | `DONE` | Adds **Linux**; zero account login, zero license check, zero telemetry |
| **3 Briefing Modes** | Prompts (235), Chat, Code (`eli source print/apply`) | Chat (`apply_ops`, 14 ops) + `.srt`/`.ass`/`.edl` export + `klippo_auto_edit` | Chat + declarative YAML/JSON timeline export/import + community JSON templates | `klippo_timeline_apply_ops` + `export.py` | `DONE` / `P5` | Open PR-friendly template library instead of closed catalog |
| **Non-destructive timeline + Undo/Redo** | Multi-track, single-step undo | `DONE` (`timeline.json`, rational `fps_num`/`fps_den`, **14 ops**, linked-track rippling in `cut_ranges`, `.timeline.lock`, `history/`) | Rational FPS (`fps_num`/`fps_den`), external `transcripts/<id>.json`, atomic writes | `models.py` + `project.py` | `DONE` | Exact NTSC `30000/1001` timebase; stays under Antigravity's 1 MiB MCP limit |
| **Async job tracking** | Hidden internal runner | `DONE` (`.cache/jobs/<id>.json` + PID reconcile) | Disk-backed job manifests with PID cleanup on restart | `jobs.py` (`klippo_job_status`/`cancel`) | `DONE` | Survives `stdio` restarts cleanly |
| **Media probe & ingest** | MP4/MOV/audio/image | `DONE` (`ffprobe` + SHA-256 + VFR flag + `side_data_list` rotation) | Same + automatic CFR proxy normalization | `media.py` (`klippo_media_import`) | `DONE` | Prevents phone-video A/V drift on jump cuts |
| **Local speech-to-text** | Downloads local speech model once | `DONE` (lazy `[asr]` `faster-whisper` + paginated reader) | `faster-whisper` (`int8` CPU default, `vad_filter=True`, CUDA opt-in) | `transcribe.py` (`klippo_transcribe_start`/`read`) | `DONE` | Optional `[asr]` extra; model size auto-selected by RAM |
| **Auto silence / filler / retake cutting** | Transcript-based one-click cleanup | `DONE` (`[vad]` Silero VAD + FFmpeg `silencedetect` fallback + filler/retake planner) | Dry-run planner returning `kept_ranges`/`removed_ranges` | `intel.py` (`klippo_intel_plan_cleanup`) | `DONE` | Non-destructive dry-run review before applying `cut_ranges` |
| **Word-level animated captions** | 30+ styles, karaoke/pop, serif accent | `DONE` (styled ASS `\kf` karaoke w/ per-style palette/position/accent/animations + `drawtext` fallback) | Word-level `\kf` karaoke & pop ASS presets (Tier 1) + HTML/CSS captions (Tier 2) | `render.py` + `captions.py` | `DONE` | Safe-zone margin built in; `drawtext` fallback if `libass` absent |
| **Music bed, ducking & SFX** | Mood music library, `-12 dB` ducking, beat SFX, `-14 LUFS` | `DONE` (`sidechaincompress` ducking, **7 CC0 synth SFX**, chained `atempo` `0.25..4.0`, `acrossfade`, 2-pass `loudnorm` final, `klippo_audio_catalog`) | Pluggable CC0/open audio catalog (`assets/catalog.json`) + optional audio MCPs (Freesound CC0) | `audio.py` | `DONE` | Zero third-party SFX license risk; explicit per-asset attribution metadata |
| **Camera moves & transitions** | Zoom-out, punch-in, head-lock, shake, whip, glide | `DONE` (all 6 moves via pure FFmpeg `zoompan` + `xfade`/`acrossfade`) | Seeded deterministic FFmpeg camera moves + Tier 2 CSS transforms | `camera.py` + `render.py` (`set_camera_move`) | `DONE` | Reproducible across re-renders via explicit `seed`; zero Chromium needed |
| **Motion graphics** | Plates, notifications, charts, globe, maps, cards | `DONE` (**6 aspect-aware HTML/CSS/SVG Tier 2 templates**, **3 bundled SIL OFL 1.1 font families**, PNG-sequence overlays w/ inferred framerate) | Optional headless Chromium (`window.renderFrame`), **network-blocked** | `graphics.py` (`[motion]` extra) | `DONE` | Zero Remotion commercial license restriction; visually verified on Showcase A/B |
| **Subject cut-out (word behind head)** | **macOS only** (Windows unsupported/unconfirmed) | `READY FOR LOCAL MODEL` (`mediapipe==1.5.0` removed `mp.solutions`; `depth.py` uses `mediapipe.tasks` ImageSegmenter & `depth_available()` honestly reports `ready: false` until local `.tflite`/`.task` model is provided) | Cross-platform segmentation cached matte + head bbox | `depth.py` (`[depth]` extra) | `P4` (opt-in) | Works on **Linux & Windows** once user supplies model (`~/.klippo/models/` or `KLIPPO_SEGMENTER_MODEL`); avoids GPL RVM |
| **Self-checking visual QA** | Stills checked for face occlusion, overlap, safe zones | `DONE` (`qa_inspect()`: `av_duration_drift`, `audio_lufs`, `safe_zone_margins`, black frames, `qa/contact_sheet.png`) | Full automated zero-token checks + resized stills | `render.py` + `depth.py` | `DONE` | Saves LLM vision tokens by catching errors programmatically first |
| **9 Turnkey Editing Styles (Skills)** | 9 slash-command skills | `DONE` (**10 original style defs** sharing 6 templates, all `color_grade.preset` aligned w/ `_COLOR_PRESETS`, **3 skills**: `klippo-edit`, `klippo-styles`, `klippo-sources`) | 10 original style configs + `SKILL.md` playbooks | `styles.py` + `plugins/klippo/skills/` | `DONE` | 100% original visual assets & OFL fonts; community-extensible |
| **Creator-style replication** | Scans ~5 public reels (Cut/Caption/Motion/Look/Sound) | `DONE` (local analyzer → `style_profile.json`) | Local-clip analyzer (cuts/min, shot length, palette K-means, `ebur128` LUFS) | `style_analyzer.py` | `DONE` | Honest metrics only (no fake OCR/stem claims); never copies creator media |
| **Editing memory ("Your taste")** | Remembers preferences across edits | `DONE` (`memory.json` + `brief.json`) | `<data_dir>/memory.json` + project `brief.json` | `memory.py` | `DONE` | Plain JSON, git-versionable, transparent |
| **Preview / Timeline UI** | Optional closed desktop app | `DONE` (`ui://klippo/studio.html`, `aux_pane` + CLI fallback) | Optional Antigravity MCP App with CLI plain-text fallback | `src/klippo/ui/studio.html` (`klippo_studio_open`) | `DONE` | Lives right inside Antigravity App sidebar |

> **Verification Baseline (2026-12-27):** `uv run pytest -v` (`46 passed`), `uv run python scripts/smoke_test_mcp.py` (`SMOKE_TEST_PASSED`, **33 tools**: original 29 + `klippo_sources_download`, `klippo_audio_catalog`, `klippo_depth_segment`, `klippo_auto_edit`). Extras defined in `pyproject.toml`: `[asr]`, `[motion]`, `[depth]`, `[intel]`, `[vad]`, `[all]` (includes `vad`). Note: `agy` CLI is absent on this VM, MediaPipe weights are not bundled, and no live OrionEdits video playback was performed inside the sandbox.

---

## 2. The 9 Reference Styles → Klippo Original Style Targets

| # | OrionEdits Reference | Klippo Original Style ID | Wave | Key Technical Needs |
|---|---|---|---|---|
| 0 | *(baseline)* | `klippo-clean-cuts` | **Wave A (MVP)** | Tier 1 FFmpeg + `[asr]` karaoke ASS + ducking |
| 1 | Layercut | `klippo-depth-card` | **Wave A** | `[motion]` + `[depth]` behind-head word + glass cards + charts |
| 2 | Explainer | `klippo-paper-board` | **Wave A** | `[motion]` cream paper board + tilted cards + hand-drawn SVG (no cut-out needed) |
| 3 | Spiral | `klippo-prism-loop` | Wave B | `[motion]` + `[depth]` ribbon + frosted cards |
| 4 | Eclipse | `klippo-impact-slab` | Wave B | `[motion]` + `[depth]` slamming bold display words |
| 5 | Aurora | `klippo-gilded-talk` | Wave B | `[motion]` + `[depth]` warm gold karaoke + pull quotes |
| 6 | Retro | `klippo-zine-frame` | Wave B | `[motion]` 16 fps posterized cadence + geometric vintage backdrops |
| 7 | Billboard | `klippo-stage-type` | Wave B | `[motion]` + `[depth]` head-locked framing + checklists |
| 8 | Wine | `klippo-velvet-stage` | Wave B | `[motion]` + `[depth]` studio backdrop swap + closing hero word |
| 9 | Vox Collage | `klippo-editorial-cutout` | Wave B | `[motion]` script/topic storyboard + SVG cutouts + map arcs |

---

## 3. Audio & SFX Sourcing Strategy (Open & License-Safe)

Per user feedback, instead of relying only on hard-coded beeps or risky scraped packs, Klippo uses a **pluggable local catalog + optional open audio MCP** model:
1. **`assets/catalog.json` manifest:** Every music bed or SFX entry carries `path`, `role`, `mood`, `duration_ms`, `license` (`CC0-1.0`, `CC-BY-4.0`, or `synthetic`), and `attribution`.
2. **Permissive sources users / agents can pull from (never auto-bundled unless CC0):**
   - **Freesound.org** (filtered strictly to `CC0`) — community-maintained Freesound MCP servers or API (user BYOK).
   - **OpenGameArt / Kenney.nl** (CC0 UI/pop/whoosh packs).
   - **Pure-Python / FFmpeg synthesized fallback** for basic ticks/whooshes/pops when offline with zero assets installed.
3. **Hard exclusions:** Do **not** bundle Pixabay Content License SFX (see HyperFrames issue `#10033`), Meta AudioCraft `CC-BY-NC 4.0` weights, or copyrighted music tracks.

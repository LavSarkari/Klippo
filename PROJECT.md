# Project: Klippo (Open-Source OrionEdits-Level AI Video Editor)

> **License & Clean-Room Rule:** Apache-2.0. 100% original code, templates, OFL/local fonts, CC0/synthesized SFX, and permissive dependencies. **NEVER** copy proprietary code, videos, or assets. **NEVER** add GPL-3.0 RVM, AGPL-3.0 OpenChatCut, Remotion, or Pixabay fallback SFX. Do **NOT** push to GitHub.

## Architecture
Single local Python 3.11+ `FastMCP` (`mcp>=1.6,<2`) server over `stdio` operating on a plain filesystem project directory (`timeline.json` v1.0, `brief.json`, `media/`, `transcripts/`, `history/`, `qa/`, `renders/`, `.cache/`).
- **Tier 1 Renderer (FFmpeg CLI, `shell=False`):** Multi-track compositor (`backdrop` z=0 -> `video` z=10 -> `behind-subject graphics` z=15 -> `masked speaker foreground` z=20 -> `b-roll/foreground graphics` z=30 -> `captions` z=40) + independent `audio` mix (`voice` + ducked `music` + timed `sfx`, `acrossfade` at cuts, chained `atempo`, 2-pass `loudnorm` `-14 LUFS` final / 1-pass draft).
- **Tier 2 Motion Graphics (Playwright / Headless Chromium):** Network-blocked deterministic `window.renderFrame(frameIndex, timeSec, props, seed)` producing transparent PNG sequences (`frame_%05d.png`) composited into Tier 1 via FFmpeg `-framerate` + `setpts` offsets.
- **Cross-Platform Depth Layering:** MediaPipe Tasks API (Apache-2.0) / OpenCV fallback with honest `depth_available()` readiness checks and feathered soft alpha matting.
- **Zero-Token & Visual QA:** `qa_inspect()` checks file/duration/black-frames, A/V drift, LUFS/true-peak, safe-zone/face-bbox overlap, and exports resized `540px` preview stills + contact sheets.

## Feature Inventory
| # | Feature | Milestone | Status | Source |
|---|---------|-----------|--------|--------|
| 1 | Local MCP server (`stdio`) + async `jobs.py` persistence | M3 | IN_PROGRESS | spec §2.1 #1,#4 |
| 2 | Antigravity plugin (`plugin.json`, `mcp_config.json`, `hooks.json`, `AGENTS.md`, skills) | M3 | IN_PROGRESS | spec §2.1 #2 |
| 3 | System diagnostics (`klippo_system_doctor`) & honest `depth_available()` | M1, M3 | IN_PROGRESS | spec §2.1 #3 |
| 4 | Project create/status (correct `fps_num`/`fps_den`) + atomic ops + `.timeline.lock` | M3 | IN_PROGRESS | spec §2.1 #5,#14 |
| 5 | Editing memory (`memory.json` + `brief.json`) | M3 | DONE | spec §2.1 #6 |
| 6 | Media ingest/probe (`side_data_list` rotation) + CFR proxy normalization | M1, M3 | IN_PROGRESS | spec §2.1 #7,#8 |
| 7 | Local ASR (`faster-whisper` `int8`, `vad_filter=True`, paginated read) | M3 | DONE | spec §2.1 #9,#10 |
| 8 | Silence/scene detection & cleanup planner (no `"like"` default false positive) | M3 | IN_PROGRESS | spec §2.1 #11,#12 |
| 9 | Linked-track rippling on `cut_ranges` + complete timeline ops (`add_audio_clip`, `add_graphics_clip`, `add_broll_clip`, `remove_clip`, `clear_captions`, `set_transition`, `set_style`) | M3 | PLANNED | code audit #4 |
| 10 | Cross-platform subject segmentation (`mediapipe.tasks` / honest fallback + soft feather) | M1, M3 | PLANNED | code audit #1 |
| 11 | Multi-track compositor (`audio` ducking, SFX, `acrossfade`, chained `atempo`, 2-pass `loudnorm`, PNG-seq graphics, `setpts`, behind+foreground tracks, matte trim/sync) | M1 | PLANNED | code audit #2 |
| 12 | Word-level animated captions (per-style palette, position, bounce/pop, pill highlight, auto-accent, punctuation chunking) | M1 | PLANNED | code audit #2,#6 |
| 13 | Camera moves & transitions (upscale before `zoompan`, composed keyframe expr, smooth glide easing, whip blur/flash, shake rotation, `xfade`) | M1 | PLANNED | code audit #5 |
| 14 | Color grading & film looks (`ColorGrade.preset`, LUTs, vignette, subtle film grain, `fade_in_ms`/`fade_out_ms`) | M1 | PLANNED | code audit #2 |
| 15 | Upgraded CC0 synthesized SFX (`whoosh`, `pop`, `hit`, `riser`, `tick`, `shutter`, `sub_boom`) + `list_audio_catalog()` | M1, M3 | PLANNED | code audit #9 |
| 16 | Tier 2 HTML/CSS/SVG templates (6 polished, bug-free, aspect-aware templates) + `playwright` in `uv` `.venv` | M2 | PLANNED | code audit #3,#8 |
| 17 | 10 original styles with cohesive art direction, paired typography, `color_grade`, `caption_style`, `sfx_cues`, `transitions` | M2 | PLANNED | orion §1.3, code audit #7 |
| 18 | Creator-style analyzer (honest metrics) | M3 | DONE | spec §2.1 #23 |
| 19 | Multi-profile render + real-media QA (safe zones, LUFS, A/V drift, contact sheets) | M1, M4 | PLANNED | code audit #2 |
| 20 | Interchange export (`.srt`, `.ass`, CMX 3600 `.edl` w/ `29.97` fix) | M3 | IN_PROGRESS | code audit #17 |
| 21 | Enhanced Studio UI (`studio.html`) | M3 | PLANNED | code audit #10 |
| 22 | License-aware media sources (`klippo_sources_list/search/download`) | M3 | IN_PROGRESS | code audit #16 |
| 23 | High-level one-shot `klippo_auto_edit` MCP recipe tool | M3 | PLANNED | orion §1.5, code audit #11 |
| 24 | Real-media E2E test suite + visual contact-sheet inspection | M4 | PLANNED | ORIGINAL_REQUEST |
| 25 | Docs synchronization (resolve 13 cross-doc contradictions) | M5 | PLANNED | spec §2.6 |

## Milestones
| # | Name | Exclusive File Ownership | Dependencies | Status |
|---|------|--------------------------|--------------|--------|
| M1 | Core Compositor, Audio, Captions, Camera & Depth | `src/klippo/render.py`, `src/klippo/camera.py`, `src/klippo/audio.py`, `src/klippo/captions.py`, `src/klippo/models.py`, `src/klippo/depth.py`, `src/klippo/media.py` | none | DONE |
| M2 | Templates, 10 Styles, Graphics Runtime & OFL Fonts | `src/klippo/templates/*`, `src/klippo/styles.py`, `src/klippo/graphics.py`, `src/klippo/fonts/*`, `pyproject.toml`, `uv.lock` | none (parallel w/ M1) | DONE |
| M3 | Project Ops, MCP Tools, Studio UI & Plugin | `src/klippo/project.py`, `src/klippo/server.py`, `src/klippo/ui/studio.html`, `src/klippo/intel.py`, `src/klippo/transcribe.py`, `src/klippo/export.py`, `src/klippo/sources.py`, `plugins/klippo/*`, `scripts/smoke_test_mcp.py` | M1, M2 | DONE |
| M4 | Real-Media E2E Tests & Visual Craft Inspection | `tests/*` (+ `render.py`/`styles.py` preset alignment only) | M3 | DONE |
| M5 | Docs Sync & Final Verification/Audit Gate | Root `*.md` docs (`TARGET_VS_ORIONEDITS.md`, `FEATURE_PARITY_MATRIX.md`, `AUDIT_REPORT.md`, `COMPETITIVE_ANALYSIS.md`, `IMPLEMENTATION_ROADMAP.md`, `TIMELINE_SCHEMA.md`, `RISKS_AND_OPEN_QUESTIONS.md`, `LOCAL_COMPUTE_BUDGET.md`) | M4 | DONE |

## Interface Contracts
### M1 (`models.py`) ↔ M2 (`styles.py`) ↔ M3 (`project.py`, `server.py`)
- `StyleConfig` in `models.py` MUST support optional backward-compatible fields with safe defaults:
  - `color_grade: ColorGrade | None = None`
  - `caption_style: dict[str, Any] = Field(default_factory=dict)` (keys: `animation` in `{"karaoke","pop","slide","pill","outline"}`, `uppercase: bool`, `position` in `{"bottom","center","top"}`, `font_scale: float`, `outline_px: int`, `pill_bg: str | None`, `accent_color: str | None`)
  - `transitions: dict[str, Any] = Field(default_factory=dict)` (keys: `default_cut` in `{"hard","crossfade","whip","flash"}`, `crossfade_ms: int`)
  - `sfx_cues: list[dict[str, Any]] = Field(default_factory=list)`
- `styles.py` keeps returning rich dicts (backward-compatible) containing `id`, `name`, `description`, `default_aspect`, `palette`, `fonts`, `color_grade`, `caption_style`, `transitions`, `sfx_cues`, `templates`, `recommended_camera`, `target_lufs`, `requires_depth`.
- `graphics.py` `render_html_template(...)` outputs `frame_%05d.png` (or WebM if requested) and cleanly degrades if Chromium/Playwright is unavailable.
- `depth.py` `depth_available()` MUST return `ready: True` ONLY when segmentation backend AND required model weights are actually usable (no false positive on `mediapipe 1.5.0`).
- `audio.py` keeps `build_ducked_mix_filter(...)`, `synthesize_starter_sfx(...)`, `measure_lufs(...)`, and exposes `list_audio_catalog(project_dir)`.
- `render.py` `render_timeline(project_dir, profile="draft", ...)` supports:
  - Multiple `graphics` tracks (`z_index < 20` behind subject, `z_index >= 20` foreground)
  - PNG-sequence `overlay_path` containing `%` (`frame_%05d.png`) as well as single image/video overlays, with `setpts` offset matching `tl_start_ms`
  - `audio` tracks (`voice`, `music`, `sfx`) mixed with sidechain ducking
  - `acrossfade` at video cuts (when `transitions.crossfade_ms > 0` or default micro-fade to prevent clicks)
  - Chained `atempo` for any `speed` in `[0.25, 4.0]`
  - 2-pass `loudnorm` on `final`, 1-pass on `draft` (skip if no audio stream)
  - `style.color_grade` + per-clip `color_grade` (`preset`, `brightness`, `contrast`, `saturation`, `lut_path`, `grain`, `vignette`)
  - `qa_inspect()` returning `checks[]` (including safe-zone/face-bbox, LUFS/peak, A/V drift, black frames) + preview still paths + optional contact sheet path.

## Code Layout
- `src/klippo/` — core Python package (Apache-2.0)
- `src/klippo/templates/` — 6 original deterministic HTML/CSS/SVG Tier 2 templates
- `src/klippo/ui/studio.html` — Antigravity MCP App Studio UI
- `plugins/klippo/` — Antigravity plugin (`plugin.json`, `mcp_config.json`, `hooks.json`, `rules/AGENTS.md`, `skills/*`)
- `scripts/smoke_test_mcp.py` — stdio MCP smoke test
- `tests/` — pytest suite (unit + real-media integration)

---

# V2 Studio-Grade Visual & Motion Upgrade (5 Pillars)

> Addresses all 5 pillars from `.agents/teamwork/ORIGINAL_REQUEST.md`:
> 1. Unified Scene Graph (shared frame clock, camera rig, parallax, velocity-driven motion blur, pixel-locked matte)
> 2. Real Art Direction per Sentence (8 declarative `SceneBeat` archetypes + synced CC0 SFX)
> 3. Motion Physics & Polish (closed-form damped springs, `anticipateSnap`, masked `clip-path` reveals, staggered motion)
> 4. HTML/CSS/SVG Kinetic Captions (4 curated presets, per-word spring pop, sliding active pill, mixed Inter Bold + Instrument Serif Italic, strict safe-zone reservation)
> 5. Real Footage / Rich Full-Frame Scenes & Depth (multi-plane animated environments with volumetric lighting, bokeh, procedural tiled film grain to kill 8-bit banding, zero bare gradients)

## V2 Milestones & Exclusive File Ownership
| # | Name | Exclusive File Ownership | Dependencies | Status |
|---|------|--------------------------|--------------|--------|
| M-V2-1 | Motion Physics Engine & Per-Sentence Beat Schema | `src/klippo/motion.py`, `src/klippo/runtime/motion.js`, `src/klippo/beats.py`, `src/klippo/styles.py`, `src/klippo/graphics.py`, `tests/test_v2_motion_and_beats.py` | none | DONE |
| M-V2-2 | Unified Scene Graph, Camera Rig, Kinetic Captions & Multi-Plane Stage | `src/klippo/scene_graph.py`, `src/klippo/scene_runtime.html`, `src/klippo/render.py`, `src/klippo/models.py`, `tests/test_v2_scene_graph.py` | M-V2-1 | DONE |
| M-V2-3 | Upgrade 6 Existing Templates & Fix `paper_board_scene.html` Overlap | `src/klippo/templates/*.html`, `tests/test_v2_templates.py` | M-V2-1 | DONE |
| M-V2-4 | V2 Showcase MP4 Rendering, Contact Sheets & Visual Inspection | `scripts/render_v2_showcases.py` + artifact outputs under `showcases/` | M-V2-2, M-V2-3 | DONE |
| M-V2-5 | Parallel Verification Wave (Reviewer + Challenger + Forensic Auditor) | Read-only audit + isolated temp probes | M-V2-4 | DONE |

## V2 Interface Contracts
### `src/klippo/motion.py` ↔ `src/klippo/runtime/motion.js` (`window.KlippoMotion`)
- `SPRING_PRESETS`: `snappy` (380/26/1.0), `bouncy` (260/14/1.0), `heavy` (180/22/1.4), `gentle` (120/20/1.0), `editorial` (220/28/1.0), `whip` (520/32/0.9)
- Analytic closed-form damped harmonic oscillator for underdamped, critically damped, and overdamped regimes: returns `{ value, velocity }` at exact `timeSec` (zero state accumulation).
- `anticipateSnap(timeSec, { delay, dipDuration, dipAmount, preset })` -> `{ value, velocity, phase }`
- `motionFX(vx, vy, dscale, { blurScale, maxBlurPx, blurThreshold, squashAmount, maxSquash })` -> `{ blurX, blurY, active, scaleX, scaleY }`
- `maskedRise(timeSec, { delay, direction, distancePx, preset, overshootPad })` -> `{ clipPath, transform, progress, velocity }`
- `stagger(index, { baseDelay, step, curve })` -> delay in seconds
- `beatTimings(beatProps)` -> standardized micro-delay schedule

### `src/klippo/beats.py`
- `BEAT_TYPES`: `metric_chart`, `editorial_quote`, `split_compare`, `step_flow`, `code_terminal`, `callout_spotlight`, `headline_poster`, `map_journey`
- Pydantic v2 models: `SafeZone`, `BeatSfxCue`, `SceneBeat`, `BeatPlan`
- `suggest_beat_type(text: str) -> str`
- `plan_sfx_for_beat(beat: SceneBeat) -> list[BeatSfxCue]`
- `validate_beat_plan(plan: BeatPlan | dict) -> list[str]` (returns error list; empty == valid)

### `src/klippo/scene_graph.py` ↔ `src/klippo/scene_runtime.html`
- `evaluate_camera_rig(keyframes, t_sec, fps, width, height) -> dict[str, float]`
- `build_scene_spec(tl, project_dir, *, width, height, fps, beat_plan=None, caption_preset=None) -> dict[str, Any]`
- `render_scene_graph(project_dir, *, output_path=None, profile="final", target_lufs=-14.0, frame_format="jpeg", scene_spec=None) -> dict[str, Any]`
- `render.py`: opt-in `render_mode="ffmpeg" | "unified"` (default `"ffmpeg"` for 100% backwards compatibility).
- Unified stage exposes: `window.initScene(sceneSpec, assetsMeta)` and `window.renderSceneFrame(frameIndex, timeSec, framePayload)`
- Caption presets (in `styles.py` and `scene_runtime.html`): `editorial_pill`, `serif_contrast`, `kinetic_bold`, `minimal_glass`.
- Safe zones:
  - `9:16`: captions `y ∈ [0.76, 0.87]`, main graphics `y <= 0.73`
  - `1:1`: captions `y ∈ [0.80, 0.92]`, main graphics `y ∈ [0.06, 0.76]`
  - `16:9`: captions `y ∈ [0.79, 0.91]`, main graphics `y <= 0.76`

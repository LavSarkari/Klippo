# Klippo — Feature Parity Matrix

This matrix maps every publicly documented OrionEdits capability—including all nine editing styles as **reference categories**—to Klippo's proposed **independent, original** open-source implementation. No proprietary OrionEdits assets, prompts, or code are copied.

**Complexity Legend:** `S` = Small (days) · `M` = Medium (1–2 weeks) · `L` = Large (2–4+ weeks)  
**Parity Legend:** `Full` · `Full+` (exceeds OrionEdits) · `Partial` (trade-offs noted) · `Optional` (plug-in/Tier 2)

---

## 1. Core Platform & Editing Capabilities

| OrionEdits Feature | Klippo Proposed Implementation | Required Dependencies | Complexity | Parity? | Potential Improvements in Klippo |
|---|---|---|---|---|---|
| Local MCP server (background stdio) | Python `FastMCP` server (`klippo-mcp`) bundled in native Antigravity plugin | `mcp` (MIT), Python 3.11+ | S | **Full+** | Native Antigravity `plugin.json`, `hooks.json`, `rules/AGENTS.md`, `timeoutSeconds`, and optional MCP App UI |
| Multi-host compatibility | Primary target: Google Antigravity (App, CLI, IDE); also works in Claude Code, Codex, OpenCode via standard stdio MCP | Standard MCP stdio | S | **Full** | One plugin package works in Antigravity App, CLI, and IDE with graceful text fallback |
| Windows & macOS support | **Linux, Windows 10/11, and macOS** from day one | `uv`, Python, static FFmpeg | M | **Full+** | Adds full Linux support (missing in OrionEdits) and cross-platform packaging without code-signing blocks via `uvx`/pipx |
| Zero cloud video upload / local-first | 100% local media probing, transcription, cutting, rendering, QA | Local filesystem | S | **Full+** | Also zero account login, zero telemetry, zero remote entitlement checks |
| Token-efficient transcript-first workflow | Agent reads compact JSON/Markdown transcript + word timings; inspects only targeted QA stills | `faster-whisper`, FFmpeg | S | **Full** | Structured diff summaries and token-budgeted transcript slicing |
| Media ingest & probing (MP4/MOV/audio/image) | `klippo_media_import` / `klippo_media_probe` using `ffprobe`, SHA-256 content addressing, metadata caching | `ffprobe` (FFmpeg) | S | **Full+** | Detects VFR (variable frame rate), `side_data_list` rotation metadata, color space, and stale FFmpeg CVEs |
| Local speech-to-text transcription | `faster-whisper` (`int8` CPU default, optional CUDA GPU) with lazy model download | `faster-whisper` (MIT), Whisper weights | S | **Full** | Supports model tier selection (`tiny` / `base` / `small` / `large-v3-turbo`) to fit 8 GB RAM |
| Word-level timestamp alignment | Default: `faster-whisper` word timestamps; Optional: WhisperX wav2vec2 forced alignment | `faster-whisper`, optional `whisperx` (BSD-2-Clause) | M | **Full+** | Exposes confidence scores and lets agent/user nudge word timings cleanly |
| Silence, filler & retake removal | Silero VAD silence detection + transcript regex/LLM filler & duplicate-take detector → non-destructive timeline cuts | `silero-vad` (MIT, `[vad]` extra), NumPy | M | **Full+** | Configurable padding/margin, crossfade micro-fades to avoid audio clicks, and dry-run cut preview |
| Transcript-based editing | `cut_ranges` op in `klippo_timeline_apply_ops` (with linked-track rippling) removes ranges without destroying source media | Timeline engine | S | **Full** | Works identically via agent chat or MCP App preview UI |
| Multi-track deterministic timeline | `timeline.json` v1.0 (rational `fps_num`/`fps_den`, `.timeline.lock`, 14 ops) with video, B-roll, behind+foreground graphics, caption, SFX, music tracks | Pydantic v2 (MIT) | M | **Full+** | Validated JSON Schema + CMX 3600 EDL / `.srt` / `.ass` export (optional `.otio` planned) |
| Timeline-as-code (print / apply) | `klippo_timeline_apply_ops` (14 typed ops, atomic dry-run + undo entry); declarative YAML/JSON round-trip planned | Pydantic | S | **Partial→Full+** | Atomic dry-run validation + single undo entry |
| Undo / Redo history | Append-only revision stack in `<project>/history/` storing timeline snapshots | Stdlib (`json`) | S | **Full+** | Exact revision restore (`klippo_history_undo` / `redo`) |
| Editing memory ("Your taste") | `<config>/memory.json` + per-project `brief.json` storing preferred fonts, colors, pacing, caption rules, safe zones | Stdlib JSON | S | **Full+** | Human-readable, git-versionable, explicitly scoped (global vs project) |
| Word-by-word animated captions (30+ styles) | Tier 1: Styled ASS/libass karaoke captions via FFmpeg (`\kf` tags, per-style palette/position/accent/animations); Tier 2: HTML/CSS overlays | FFmpeg (`libass`), optional Chromium | M | **Full+** | Open JSON caption preset catalog; safe-zone collision checking built in |
| Subject cut-out (words/cards behind head) | Cross-platform segmentation via `mediapipe.tasks` ImageSegmenter (`mediapipe==1.5.0` removed `mp.solutions`); `depth_available()` reports `ready: false` until local `.tflite`/`.task` model is supplied (`~/.klippo/models/` or `KLIPPO_SEGMENTER_MODEL`) | `mediapipe` / `opencv-python-headless` (`[depth]` extra) | L | **Ready (opt-in model)** | **Cross-platform Linux & Windows architecture**, no bundled weights, graceful foreground fallback when model absent |
| Camera moves (zoom, punch-in, shake, whip) | FFmpeg `zoompan`/perspective/crop expressions (Tier 1) + `xfade`/`acrossfade` + CSS/Canvas 2D transforms (Tier 2) | FFmpeg, optional Chromium | M | **Full** | Deterministic seeded shake/drift expressions so re-renders are reproducible |
| Motion graphics (cards, charts, maps, globes) | 6 aspect-aware HTML/CSS/SVG Tier 2 templates (`hero_word_behind`, `glass_callout_card`, `chart_bars`, `paper_board_scene`, `poster_zine_scene`, `editorial_cutout_scene`) via headless Chromium (`window.renderFrame`) + PNG-sequence overlays with inferred framerate | Playwright / Chromium (`[motion]` extra) | L | **Full+** | Fully open template SDK using standard web tech LLMs already know well |
| Color grading & film looks | FFmpeg `eq`, `colorbalance`, `lut3d`, `vignette`, `noise`, `gblur` presets (all 10 style `color_grade.preset` keys aligned w/ `_COLOR_PRESETS`) | FFmpeg | S | **Full+** | Custom `.cube` 3D LUT support and style-matched color tokens |
| Audio mixing, music ducking & SFX | FFmpeg `sidechaincompress` ducking (-12 to -16 dB under speech), `amix`, `acrossfade`, 2-pass `loudnorm` (`final`, `-14 LUFS`), chained `atempo` (`0.25..4.0`) | FFmpeg | M | **Full+** | Exact LUFS measurement feedback (`ebur128`) returned to agent for QA |
| Built-in royalty-free SFX / music catalog | 7 CC0 synthesized SFX (`whoosh`, `pop`, `hit`, `riser`, `tick`, `shutter`, `sub_boom`) + `klippo_audio_catalog` + `assets/catalog.json` | Local synthesized audio (CC0/synthetic only) | S | **Partial→Full** | Transparent license attribution generated automatically; zero Pixabay SFX |
| Self-checking visual QA (frame inspection) | `klippo_qa_inspect` renders targeted stills + `qa/contact_sheet.png` + automated checks (`av_duration_drift`, `audio_lufs`, `safe_zone_margins`, black frames) | FFmpeg, Pillow (HPND), optional face bbox | M | **Full+** | Automated programmatic checks *before* spending LLM vision tokens |
| Creator-style replication ("clone style") | Analyzes local user-provided reference videos for quantitative editing grammar (cut cadence, shot duration, palette, `ebur128` LUFS) → saves `style_profile.json` | PySceneDetect (`[intel]`), OpenCV/NumPy | L | **Full+** | Transparent, inspectable `style_profile.json`; honest metrics only (no fake OCR/stem claims) |
| Faceless story-from-topic (VO optional) | Script → storyboard JSON (user approves) → procedural SVG/HTML collage scenes → optional local TTS (e.g., Piper) or user VO | Tier 2 Chromium, optional local TTS | L | **Full+** | No dependency on manual Gemini web browser automation; optional pluggable image/TTS providers |
| Interactive preview UI / editor | Optional **Antigravity MCP App** (`ui://klippo/studio.html`, `aux_pane` HTML viewer) + CLI fallback | Built-in static HTML | L | **Partial (MVP) → Full** | Runs directly inside Antigravity App sidebar without launching a separate desktop app |
| Prompt / template library (235 prompts) | Open community-extensible `templates/` registry (6 templates shipped, shared by 10 original styles) | Git / JSON manifests | M | **Partial (at launch)** | Zero proprietary lock-in; community PRs can grow library over time |
| Cross-aspect export (9:16, 1:1, 16:9) | Single `timeline.json` rendered with aspect-aware layout tokens & smart face-centered crop | FFmpeg, optional MediaPipe | M | **Full+** | Batch multi-aspect export manifest (`export_matrix`) planned |

---

## 2. Reference Matrix: The Nine Editing Styles (Original Klippo Implementations)

Klippo uses OrionEdits' nine publicly documented styles solely as **conceptual aesthetic categories**. All templates, typography stacks (**3 bundled SIL OFL 1.1 font families**: `Inter`, `Anton`, `Instrument Serif`), colors, SVG geometry, and audio cues are **100% original**.

| Ref # | OrionEdits Reference Name | Klippo Original Style ID | Mode / Input | Default Aspect | Core Visual Recipe (Original Design) | Tier Required | Windows & Linux Ready? |
|---|---|---|---|---|---|---|---|
| 1 | Layercut | `klippo-depth-card` | Talking-head | 9:16 / 16:9 | Hero word behind speaker mask, serif-italic caption accent, translucent callout cards, animated bar/line charts, cutaway dashboard beats | Tier 2 + Segmentation | **Yes** (graceful foreground fallback if segmentation disabled) |
| 2 | Spiral | `klippo-prism-loop` | Talking-head | 9:16 | Sweeping gradient vector ribbon behind speaker, frosted metric cards, dark studio contrast | Tier 2 + Segmentation | **Yes** |
| 3 | Eclipse | `klippo-impact-slab` | Talking-head (continuous) | 9:16 | Uncut tight clip, bold cobalt/electric kinetic slab words slamming behind head, punchy word-pop captions | Tier 2 + Segmentation | **Yes** |
| 4 | Aurora | `klippo-gilded-talk` | Talking-head | 9:16 | Warm amber/gold headline behind speaker, karaoke highlight captions, pull-quote cards | Tier 2 + Segmentation | **Yes** |
| 5 | Explainer | `klippo-paper-board` | Clip, VO, or script | 1:1 / 9:16 | Warm parchment canvas, tilted video/image cards, SVG hand-drawn strokes/circles/arrows/highlighters, vertical gliding camera | Tier 2 (no segmentation) | **Yes** |
| 6 | Retro | `klippo-zine-frame` | Clip or VO | 1:1 / 9:16 | Bold vintage poster scenes (1–3 s each), condensed OFL display type, geometric backdrops (stripes/halftone/sunburst), film grain, 16 fps posterized cadence | Tier 2 (optional Tier 1 simplified) | **Yes** |
| 7 | Billboard | `klippo-stage-type` | Uncut talking-head | 9:16 | Whole-phrase slightly sped-up (pitch kept), massive translucent word behind head, crisp foreground subtitle stack + outlined keyword, checklist/chat UI cards, whip cuts | Tier 2 + Segmentation + Face Lock | **Yes** |
| 8 | Wine | `klippo-velvet-stage` | Talking-head | 9:16 | Deep burgundy/custom studio backdrop swap, glass card behind speaker, animated trend curve, radial orb callout, closing impact word, `-14 LUFS` master | Tier 2 + Segmentation | **Yes** |
| 9 | Vox Collage | `klippo-editorial-cutout` | Topic or script (no camera) | 9:16 & 16:9 | Paper-textured editorial collage, torn-edge SVG/PNG cutouts, animated dashed map arcs, ruler charts, press/stamp hit, dawn/dusk color shift | Tier 2 (no segmentation) | **Yes** |

*Note: A **Tier 1 FFmpeg-only** baseline style (`klippo-clean-cuts`) is also included as MVP default so users on 8 GB RAM CPU-only machines without Chromium can produce tight, captioned, ducked, loudness-normalized shorts immediately.*

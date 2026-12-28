# Klippo

**Open-source, local-first AI video editing MCP server for Google Antigravity.**

Klippo turns raw clips, voiceovers, or scripts into finished short-form videos (`9:16`, `1:1`, `16:9`) on your own machine — powered by **Python + FastMCP + FFmpeg** and a **Unified HTML/CSS/SVG Scene Graph** streamed directly from headless Chromium into FFmpeg. No mandatory paid APIs, no cloud uploads, no proprietary lock-in.

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-green.svg)](pyproject.toml)

---

## Highlights (v0.3.0 Production Pipeline)

- **Unified Scene Graph (`render_mode="unified"`):** Single persistent Playwright/Chromium stage with one shared frame clock across a 7-layer parallax Z-stack, velocity-gated SVG `<feGaussianBlur>` directional motion blur, and fast JPEG/PNG streaming directly into FFmpeg `image2pipe`. (Default `render_mode="ffmpeg"` stays available for lightweight CPU-only renders.)
- **YouTube & Audio Repurpose Pipeline (`[ingest]`):** `klippo_youtube_fetch` (honest `UPSTREAM_BLOCKED` fallback on YouTube 403/bot checks) + `klippo_media_analyze` (local MP3/M4A/WAV/MP4 import, silence detection, `faster-whisper` transcription, WPM/pace stats) — designed to work smoothly inside remote Antigravity VMs and from your phone.
- **Per-Sentence Art Direction:** Declarative beat schema (`src/klippo/beats.py`) + 8 native beat renderers in `src/klippo/scene_runtime.html`:
  `metric_chart` · `editorial_quote` · `split_compare` · `step_flow` · `code_terminal` · `callout_spotlight` · `headline_poster` · `map_journey`
- **Deterministic Spring Physics:** Closed-form damped harmonic oscillator across 6 presets (`snappy`, `bouncy`, `heavy`, `gentle`, `editorial`, `whip`) with Python ↔ JS parity (`src/klippo/motion.py` & `src/klippo/runtime/motion.js`), `anticipateSnap`, `maskedRise`, and `stagger`.
- **HTML/CSS/SVG Kinetic Captions:** 4 curated presets (`editorial_pill`, `serif_contrast`, `kinetic_bold`, `minimal_glass`) using bundled SIL OFL-1.1 fonts (`Inter`, `Anton`, `Instrument Serif`), per-word spring pop, sliding active pill highlights, and safe-zone reservation.
- **Multi-Plane Procedural Environments:** `dark_studio`, `paper_drafting`, `editorial_archival`, and `zine_halftone` with volumetric lighting, subtle film grain, and drifting bokeh.
- **Audio & SFX Engine:** Local `faster-whisper` word-level transcription, silence detection & cleanup planning, 7 synthesized CC0 sound effects (`pop`, `whoosh`, `hit`, `riser`, `shutter`, `sub_boom`, `tick`), **mechanical keyboard typing SFX** (`klippo_audio_synth_typing`, `±0 ms` synced to JS timestamps), sidechain music ducking, and `-14 LUFS` loudness normalization.
- **6 Pure-FFmpeg Camera Moves:** `zoom_out`, `punch_in`, `head_lock`, `shake`, `whip`, and `glide`.
- **10 Original Styles & 6 Tier-2 Templates:** Original clean-room styles in `src/klippo/styles.py` plus upgraded templates in `src/klippo/templates/`.
- **Interactive Studio UI:** Built-in MCP App UI resource (`ui://klippo/studio.html` / `src/klippo/ui/studio.html`) with multi-track timeline preview, scrubber, clip inspector, style switcher, and QA checks.
- **Pluggable External Sources:** Optional asset connectors (`src/klippo/sources.py`) including Wikimedia Commons (no key required) and user-configured stock APIs.
- **Revision History & Undo/Redo:** Atomic JSON timeline persistence with full revision snapshots, rollback, and Git-style A/B timeline branches.

---

## Copy-Paste AI Setup Prompt (Phone / Antigravity VM / Desktop)

Paste this prompt into **Google Antigravity** (or any MCP-capable coding agent). It will install Klippo, verify your environment, and then ask what video you want to make.

```text
Set up Klippo (https://github.com/LavSarkari/Klippo) for me and make sure it is ready to edit videos.

1. Check if `ffmpeg`, `ffprobe`, and `uv` are available (install them if missing and permitted).
2. Install Klippo MCP with all recommended extras:
   agy mcp add -e PYTHONUNBUFFERED=1 klippo -- uvx --from "klippo[asr,motion,intel,depth,ingest] @ git+https://github.com/LavSarkari/Klippo.git" klippo-mcp
   (Or clone https://github.com/LavSarkari/Klippo.git and run: agy plugin install ./Klippo/plugins/klippo)
3. Call `klippo_system_doctor()` and `klippo_style_list()` to confirm what is ready (FFmpeg encoders, Playwright/Chromium motion engine, Whisper ASR, yt-dlp/edge-tts, and depth matting status). Report any missing pieces honestly in one short summary.
4. Then ask me what I want to create! Offer these options:
   - Option A: Paste a YouTube link to analyze, extract audio, transcribe, summarize, rewrite the tone, translate to another language (+ optional voiceover), and restyle into a new video. (If YouTube blocks downloads with HTTP 403 in this VM, ask me to upload the .mp3/.mp4 or paste the transcript instead.)
   - Option B: Upload my own talking-head video, voiceover (.mp3/.wav), or script and edit it end-to-end.
   - Option C: A/B test multiple hooks or styles using Klippo timeline branches.
5. Ask which of the 10 Klippo styles (`klippo-clean-cuts`, `klippo-depth-card`, `klippo-prism-loop`, `klippo-impact-slab`, `klippo-gilded-talk`, `klippo-paper-board`, `klippo-zine-frame`, `klippo-stage-type`, `klippo-velvet-stage`, `klippo-editorial-cutout`) and aspect ratio (`9:16`, `1:1`, or `16:9`) I want, then build the edit, run `klippo_qa_inspect`, fix any warnings, and show me the rendered playable video.
```

---

## All 10 Klippo Styles

Every style is an original clean-room visual system bundled with SIL OFL-1.1 typography (`Inter`, `Anton`, `Instrument Serif`), palette tokens, camera pacing, and safe-zone caption rules.

![Klippo 10 Styles Gallery](docs/assets/styles_grid.png)

| Preview | Style ID | Tier | Camera | Palette (BG / Accent) | Fonts | Best For | Example Prompt |
|---|---|---|---|---|---|---|---|
| ![klippo-clean-cuts](docs/assets/styles/klippo-clean-cuts.png) | `klippo-clean-cuts` | Tier 1 | `punch_in` | `#0D0E12` / `#F59E0B` | Inter + Instrument Serif | Tight talking-head pacing & fast reels | *"Edit this clip in `klippo-clean-cuts`, cut silences, 9:16."* |
| ![klippo-depth-card](docs/assets/styles/klippo-depth-card.png) | `klippo-depth-card` | Tier 2 | `glide` | `#0B0D12` / `#CBD5E1` | Anton + Inter + Instrument Serif | Hero words layered behind the subject | *"Use `klippo-depth-card` with subtle glide camera and bold hero callouts."* |
| ![klippo-prism-loop](docs/assets/styles/klippo-prism-loop.png) | `klippo-prism-loop` | Tier 2 | `glide` | `#0E0A18` / `#8B5CF6` | Anton + Inter + Instrument Serif | Violet glass kinetic motion & tech demos | *"Render my AI product launch in `klippo-prism-loop` (16:9)."* |
| ![klippo-impact-slab](docs/assets/styles/klippo-impact-slab.png) | `klippo-impact-slab` | Tier 2 | `shake` | `#070B14` / `#2563EB` | Anton + Inter | Bold punch-in authority & hot takes | *"Turn this rant into a high-energy `klippo-impact-slab` short."* |
| ![klippo-gilded-talk](docs/assets/styles/klippo-gilded-talk.png) | `klippo-gilded-talk` | Tier 2 | `punch_in` | `#120E08` / `#F59E0B` | Instrument Serif + Inter | Warm editorial luxury & founder stories | *"Grade this podcast clip in `klippo-gilded-talk` with serif captions."* |
| ![klippo-paper-board](docs/assets/styles/klippo-paper-board.png) | `klippo-paper-board` | Tier 2 | `glide` | `#F5F0E6` / `#DC4A2D` | Instrument Serif + Inter | Tactile cream noteboard & explainers | *"Make a whiteboard explainer from this voiceover using `klippo-paper-board`."* |
| ![klippo-zine-frame](docs/assets/styles/klippo-zine-frame.png) | `klippo-zine-frame` | Tier 2 | `whip` | `#1F2A44` / `#C83E2B` | Anton + Inter + Instrument Serif | Poster collage, grain & culture essays | *"Style this documentary snippet as `klippo-zine-frame`."* |
| ![klippo-stage-type](docs/assets/styles/klippo-stage-type.png) | `klippo-stage-type` | Tier 2 | `whip` | `#0B0D09` / `#D4FF00` | Anton + Inter | Kinetic acid-lime typography & announcements | *"Create a 30s announcement video in `klippo-stage-type`."* |
| ![klippo-velvet-stage](docs/assets/styles/klippo-velvet-stage.png) | `klippo-velvet-stage` | Tier 2 | `punch_in` | `#1B070E` / `#E11D48` | Instrument Serif + Inter | Moody rose stage lighting & storytelling | *"Edit this storytelling clip in `klippo-velvet-stage`."* |
| ![klippo-editorial-cutout](docs/assets/styles/klippo-editorial-cutout.png) | `klippo-editorial-cutout` | Tier 2 | `glide` | `#DCE8EE` / `#1D4ED8` | Instrument Serif + Inter | Crisp paper-cutout essay & news breakdowns | *"Repurpose this YouTube summary in `klippo-editorial-cutout`."* |

---

## Quick Start (Local Installation)

### Prerequisites
- **Python 3.11+** and **[`uv`](https://docs.astral.sh/uv/)**
- **FFmpeg** & **ffprobe** on your `PATH` (tested with FFmpeg 6.1+, `libx264`, `libass`, `loudnorm`)
- **Google Chrome / Chromium** (or install Playwright's Chromium binary in step 2)

### 1. Clone and install
```bash
git clone https://github.com/LavSarkari/Klippo.git
cd Klippo
uv sync --extra asr --extra motion --extra intel --extra depth --extra ingest
```

If you don't have a system Chrome/Chromium installed, also run:
```bash
uv run playwright install chromium
```

### Optional Dependency Extras
| Extra | Packages | Purpose |
|---|---|---|
| *(base)* | `mcp`, `pydantic`, `pillow` | Core MCP server, FFmpeg editing, camera moves, synthesized SFX, timeline/history |
| `asr` | `faster-whisper` | Local speech-to-text & word-level timestamps |
| `motion` | `playwright` | Unified Scene Graph, HTML/CSS/SVG kinetic captions & templates |
| `intel` | `scenedetect`, `opencv-python-headless` | Scene cut detection |
| `depth` | `mediapipe`, `opencv-python-headless` | Optional subject matting *(requires user-supplied `.tflite` model; see Caveats)* |
| `ingest` | `yt-dlp`, `edge-tts` | YouTube metadata/audio/video fetch + expressive neural TTS voiceover |
| `vad` | `silero-vad` | Optional Silero VAD *(pulls ~3 GB PyTorch; kept separate so `[asr]` stays lightweight)* |
| `all` | *(all core extras above)* | Installs `asr`, `motion`, `intel`, `depth`, and `ingest` |
| `dev` | `pytest` | Test suite |

### 2. Verify your setup
```bash
# Run the full test suite
uv run pytest -v

# Smoke-test the stdio MCP server end-to-end
uv run python scripts/smoke_test_mcp.py

# Optional: render the two V2 showcase reels
uv run python scripts/render_v2_showcases.py
```

### One-Command Install (Google Antigravity)
Full v0.3.0 (Whisper + Playwright motion + scene detect + depth + YouTube/TTS ingest):
```bash
agy mcp add -e PYTHONUNBUFFERED=1 klippo -- uvx --from "klippo[asr,motion,intel,depth,ingest] @ git+https://github.com/LavSarkari/Klippo.git" klippo-mcp
```

Full Antigravity Plugin (MCP + rules + hooks + 3 skills):
```bash
git clone https://github.com/LavSarkari/Klippo.git && agy plugin install ./Klippo/plugins/klippo
```

### 3. Connect manually (alternative)
Add Klippo to your Antigravity MCP config (replace `/ABSOLUTE/PATH/TO/Klippo` with your local clone path):

```json
{
  "mcpServers": {
    "klippo": {
      "command": "uv",
      "args": [
        "--directory",
        "/ABSOLUTE/PATH/TO/Klippo",
        "run",
        "klippo-mcp"
      ],
      "env": {
        "PYTHONUNBUFFERED": "1"
      },
      "timeoutSeconds": 300
    }
  }
}
```

Or use the bundled Antigravity plugin under [`plugins/klippo/`](plugins/klippo/README.md) (includes `mcp_config.json`, `hooks.json`, rules, and `klippo-edit` / `klippo-styles` / `klippo-sources` skills).

---

## MCP Tools (42 Tools + 1 UI Resource)

All successful tool responses return a standard envelope (`ok`, `data`, `summary`, `warnings`, `revision`) plus optional **`next`** action hints guiding agents to the optimal next step.

| Area | Tools |
|---|---|
| **System & Media** | `klippo_system_doctor`, `klippo_media_probe`, `klippo_media_import`, `klippo_project_create`, `klippo_help` |
| **YouTube & Repurpose Ingest** | `klippo_youtube_fetch`, `klippo_media_analyze` |
| **Timeline & History** | `klippo_timeline_get`, `klippo_timeline_apply_ops`, `klippo_history_undo`, `klippo_history_redo` |
| **Branches (A/B Testing)** | `klippo_branch_create`, `klippo_branch_list`, `klippo_branch_switch` |
| **Transcription & Intel** | `klippo_transcribe_start`, `klippo_transcribe_read`, `klippo_intel_detect_silences`, `klippo_intel_plan_cleanup`, `klippo_captions_generate` |
| **Art Direction & Motion** | `klippo_beats_plan`, `klippo_graphics_render_template`, `klippo_scene_render_html`, `klippo_depth_segment` |
| **Styles & Memory** | `klippo_style_list`, `klippo_style_apply`, `klippo_style_analyze_reference`, `klippo_memory_get`, `klippo_memory_update` |
| **Audio & SFX** | `klippo_audio_synth_sfx`, `klippo_audio_synth_typing`, `klippo_audio_catalog`, `klippo_audio_measure_lufs` |
| **Render, QA & Export** | `klippo_render_video` (`render_mode="ffmpeg"\|"unified"`), `klippo_auto_edit`, `klippo_qa_inspect`, `klippo_export_interchange` |
| **Jobs** | `klippo_job_status`, `klippo_job_cancel` |
| **External Sources** | `klippo_sources_list`, `klippo_sources_search`, `klippo_sources_download` |
| **Studio UI** | `klippo_studio_open` + resource `ui://klippo/studio.html` |

---

## Repository Structure

```text
Klippo/
├── docs/assets/
│   ├── styles_grid.png       # 2x5 composite gallery of all 10 Klippo styles
│   └── styles/               # Individual preview cards (<style-id>.png)
├── src/klippo/
│   ├── server.py             # FastMCP server (42 tools + UI resource)
│   ├── cli.py                # CLI entry point (`klippo`)
│   ├── ingest.py             # YouTube fetch (yt-dlp) & local media repurpose analyzer
│   ├── models.py             # Deterministic Pydantic timeline schema
│   ├── project.py            # Atomic project state, ops, undo/redo history & branches
│   ├── media.py              # ffprobe & media import
│   ├── transcribe.py         # faster-whisper transcription
│   ├── intel.py              # Silence detection, cleanup planning, scene detection
│   ├── captions.py           # Word-level caption chunking & emphasis
│   ├── motion.py             # Deterministic spring physics (Python)
│   ├── runtime/motion.js     # Mirror spring runtime (Browser/Chromium)
│   ├── beats.py              # Per-sentence art direction beat schema & SFX cues
│   ├── scene_graph.py        # Unified Scene Graph Chromium → FFmpeg image2pipe
│   ├── scene_runtime.html    # 7-layer parallax stage, 8 beats, kinetic captions
│   ├── graphics.py           # Tier-2 HTML/CSS/SVG template & custom HTML renderer
│   ├── templates/            # 6 upgraded motion-graphics templates
│   ├── fonts/                # Bundled SIL OFL-1.1 fonts (Inter, Anton, Instrument Serif)
│   ├── camera.py             # 6 pure-FFmpeg camera moves
│   ├── audio.py              # 7 CC0 synthesized SFX, mechanical typing SFX & LUFS
│   ├── depth.py              # Optional MediaPipe subject matting hook
│   ├── styles.py             # 10 original Klippo styles
│   ├── style_analyzer.py     # Reference style extraction
│   ├── memory.py             # Global & per-project editing memory
│   ├── sources.py            # Pluggable external asset connectors
│   ├── export.py             # Interchange export
│   ├── render.py             # FFmpeg + optional unified scene graph renderer
│   └── ui/studio.html        # MCP App Studio UI
├── plugins/klippo/           # Google Antigravity plugin (config, hooks, rules, skills)
├── scripts/                  # Smoke test, launch/director-cut & showcase render scripts
└── tests/                    # Automated test suite
```

---

## Documentation

- [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) — Module boundaries & rendering pipeline
- [MCP_TOOL_SPECIFICATION.md](MCP_TOOL_SPECIFICATION.md) — Tool schemas & contracts
- [TIMELINE_SCHEMA.md](TIMELINE_SCHEMA.md) — Deterministic JSON timeline specification
- [PRODUCT_RESEARCH.md](PRODUCT_RESEARCH.md) — Market & capability research
- [TARGET_VS_ORIONEDITS.md](TARGET_VS_ORIONEDITS.md) — Parity tracking vs. publicly documented capabilities
- [COMPETITIVE_ANALYSIS.md](COMPETITIVE_ANALYSIS.md) — Open-source alternatives comparison
- [FEATURE_PARITY_MATRIX.md](FEATURE_PARITY_MATRIX.md) — Feature-by-feature matrix
- [TECHNOLOGY_EVALUATION.md](TECHNOLOGY_EVALUATION.md) — Stack tradeoffs & benchmarks
- [LICENSE_AUDIT.md](LICENSE_AUDIT.md) — Dependency & model-weight license audit
- [LOCAL_COMPUTE_BUDGET.md](LOCAL_COMPUTE_BUDGET.md) — Hardware & memory targets (8 GB min / 16 GB rec)
- [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) — Phased plan
- [RISKS_AND_OPEN_QUESTIONS.md](RISKS_AND_OPEN_QUESTIONS.md) — Open risks & unknowns
- [AUDIT_REPORT.md](AUDIT_REPORT.md) — Independent research/license audit findings
- [PROJECT.md](PROJECT.md) — Current implementation status & milestone log

---

## Honest Caveats

- **YouTube downloads in cloud VMs:** `klippo_youtube_fetch` works cleanly with `yt-dlp` on residential IPs, but YouTube frequently returns `HTTP Error 403: Forbidden` or bot-check challenges to datacenter/VM IPs. Klippo **never** bypasses CAPTCHAs or bot checks — it returns `UPSTREAM_BLOCKED` and suggests uploading the `.mp3`/`.mp4` or pasting the transcript into `klippo_media_analyze`.
- **Subject segmentation model weights** (`selfie_segmenter.tflite`) are not bundled. `klippo_depth_segment` reports `ready: false` until you place a compatible model in `~/.klippo/models/` or set `KLIPPO_SEGMENTER_MODEL`.
- **Procedural vs. real footage:** The bundled showcase script (`scripts/render_v2_showcases.py`) renders procedural multi-plane environments; `scene_graph.py` supports real talking-head footage via its FFmpeg decoder hooks when you supply source clips.
- **External stock connectors:** Wikimedia Commons works without an API key; other stock connectors in `sources.py` require your own API keys.
- **Antigravity plugin validation:** Run `agy plugin validate --strict` locally on a machine with the `agy` CLI installed.

---

## License

Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE).
Bundled fonts (`Inter`, `Anton`, `Instrument Serif`) are licensed under **SIL OFL 1.1** — see [`src/klippo/fonts/NOTICE.md`](src/klippo/fonts/NOTICE.md).
Klippo is an independent clean-room implementation; it contains no proprietary code, templates, or media from third-party commercial editors, and excludes GPL/AGPL runtimes (no Remotion, no RVM, no OpenChatCut).

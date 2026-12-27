# Klippo — Competitive Analysis of Open-Source Projects

This document surveys existing open-source tools, MCP servers, rendering frameworks, transcription pipelines, and intelligence libraries relevant to building **Klippo**. Every entry distinguishes verified facts from unknowns (marked `Unverified — check repo`).

---

## 1. Summary Landscape Table

| Project | Repository URL | License | Primary Language | Category | Commercial-Use Safe? | Integration Difficulty |
|---|---|---|---|---|---|---|
| **FFmpeg** | https://github.com/FFmpeg/FFmpeg | LGPL-2.1+ (core) / GPL-2.0+ (with `libx264`/`libx265`) | C | Video/audio engine | Yes (see `LICENSE_AUDIT.md` on GPL build separation) | Low (CLI subprocess) |
| **Kurgu** | https://github.com/leodavincs/kurgu | **MIT** | Python | Agent-controlled local video editor + MCP | Yes (preserve MIT notice) | Medium (architecture reference) |
| **HyperFrames** | https://github.com/heygen-com/hyperframes | Apache-2.0 (root; **no asset packs**) | TypeScript / HTML / JS | Agent-native HTML→MP4 motion graphics | Yes (code only; see Pixabay SFX note in `LICENSE_AUDIT.md`) | Medium (CLI / pattern reference) |
| **Remotion** | https://github.com/remotion-dev/remotion | **Source-available / Custom Commercial** (Free only for individuals & orgs ≤3 people or non-profits) | TypeScript / React | Programmatic React video | **Restricted** (requires paid Company License for >3-person for-profit orgs) | Medium |
| **Kinocut** | https://github.com/KyaniteLabs/kinocut | Apache-2.0 | Python | Guardrailed video editing MCP (18 default tools) | Yes | Low (pattern reference) |
| **OpenReel Video** | https://github.com/Augani/openreel-video | MIT | TypeScript / React / WebGPU | Browser/desktop editor + MCP | Yes | High (heavy frontend stack) |
| **OpenChatCut** | https://github.com/0xsline/OpenChatCut | **AGPL-3.0** | TypeScript / React | Conversational AI editor + Remotion + MCP | **No** (strong copyleft + Remotion trap) | High |
| **auto-editor** | https://github.com/WyattBlue/auto-editor | Unlicense (public domain) | Nim (CLI binary) | Silence/motion cutting + NLE export | Yes | Low (CLI or reimplement logic) |
| **faster-whisper** | https://github.com/SYSTRAN/faster-whisper | MIT | Python / C++ (CTranslate2) | Local ASR (Whisper reimplementation) | Yes (check Whisper weights license) | Low |
| **WhisperX** | https://github.com/m-bain/whisperX | BSD-2-Clause | Python | ASR + forced alignment + diarization | Conditional (default non-EN wav2vec2 & `pyannote` have separate terms) | Medium |
| **whisper.cpp** | https://github.com/ggml-org/whisper.cpp | MIT | C/C++ | Low-overhead ASR | Yes | Low (CLI subprocess) |
| **Silero VAD** | https://github.com/snakers4/silero-vad | MIT (code + weights) | Python / ONNX | Voice Activity Detection | Yes | Low |
| **PySceneDetect** | https://github.com/Breakthrough/PySceneDetect | BSD-3-Clause | Python / OpenCV | Scene/shot cut detection | Yes | Low |
| **OpenTimelineIO** | https://github.com/AcademySoftwareFoundation/OpenTimelineIO | Apache-2.0 | C++ / Python | Editorial timeline interchange API | Yes | Medium |
| **MediaPipe** | https://github.com/google-ai-edge/mediapipe | Apache-2.0 | C++ / Python | Person segmentation / face tracking | Yes (verify individual model cards) | Low–Medium |
| **Robust Video Matting (RVM)** | https://github.com/PeterL1n/RobustVideoMatting | **GPL-3.0** + non-commercial training data note (`VideoMatte240K`) | Python / PyTorch / ONNX | Video alpha matting | **No** for permissive/commercial bundling | Medium |
| **Motion Canvas** | https://github.com/motion-canvas/motion-canvas | MIT (verify latest repo) | TypeScript | Programmatic vector animation | Yes (if MIT confirmed) | Medium–High |
| **MLT / Shotcut** | https://github.com/mltframework/shotcut | MLT: LGPL-2.1 · Shotcut: GPL-3.0 | C++ / Qt | Traditional NLE / engine | MLT: Yes (LGPL); Shotcut: Copyleft | High |
| **libass** | https://github.com/libass/libass | ISC (bundled via FFmpeg) | C | ASS/SSA subtitle rendering | Yes | Low (via FFmpeg `subtitles` filter) |

---

## 2. Deep-Dive Profiles

### 2.1 Agent-Controlled Video Editors & MCP Servers

#### Kurgu (`leodavincs/kurgu`)
- **URL:** https://github.com/leodavincs/kurgu
- **Language:** Python (requires Python 3.12 via `uv`, optional Node/Chrome only for HTML code-video units).
- **License:** **MIT** (`Copyright (c) 2026 leodavincs`) — verified; preserve MIT notice if reusing patterns or code.
- **Activity:** Active in late 2026 (CI tested against FFmpeg 6.1, 7.1, 8.1; one-line installers using `uv` + static FFmpeg). Relatively small community footprint (~16 stars, 4 forks at time of search).
- **Architecture:**
  - Single source of truth: `project.json` (canvas size, fps, ordered `layers` array: `video`, `image`, `text`, `color`, `audio`).
  - Local web UI (`server.py` on `127.0.0.1:8765`) writes human edits to `project.json` and logs them in `changes.md`; UI selection/playhead stored in `.kurgu/state.json` so the agent resolves "this text" and "here".
  - `render.py` composes frames in NumPy and pipes to FFmpeg; supports `html-frames` adaptor (headless Chrome with network blocked) for per-unit re-renders.
  - Exposes MCP tools (`open_editor`, `get_state`, `get_project`, `edit_project`, `render_frame`, `render`, `get_changes`, `get_brief`, `update_brief`, `get_notes`, `update_note`, `add_note`, `list_fonts`, `list_media`, `import_file`, `transcribe`, `make_captions`).
  - Optional `faster-whisper` (or `mlx-whisper` on Apple Silicon) for captions.
- **Key Lessons for Klippo:**
  - Using `uv` / `uvx` + SHA-256 verified FFmpeg download helper (`doctor --json`) is an excellent cross-platform distribution pattern.
  - Never allow a project JSON file to declare arbitrary shell commands — only named adaptors and trusted roots.
  - Atomic validated batch edits (`edit_project` with a summary string) + `render_frame` returning an image directly to the LLM are ideal MCP ergonomics.

#### Kinocut (`KyaniteLabs/kinocut`)
- **URL:** https://github.com/KyaniteLabs/kinocut
- **License:** Apache-2.0 (commercially usable).
- **Language:** Python.
- **Features:** Guardrailed local video editing MCP server over FFmpeg with HyperFrames integration, repurposing tools, Python client, and CLI.
- **Takeaway:** Validates the **Python + FFmpeg + guardrailed MCP tools** pattern as safer and more token-efficient than exposing a raw `execute_ffmpeg` shell wrapper (like `kush36agrawal/video_editor_mcp`).

#### OpenReel Video (`Augani/openreel-video`)
- **URL:** https://github.com/Augani/openreel-video
- **License:** MIT (commercially usable).
- **Language:** TypeScript / React / WebCodecs / WebGPU (~6.8k stars as of Dec 20, 2026).
- **Features:** Full browser-based multi-track editor with keyframe animations, color grading, audio effects, reversible AI edits, and MCP support on desktop builds.
- **Limitation for Klippo:** Heavy WebGPU/WebCodecs stack is great as a standalone GUI editor, overkill as the minimal core of an Antigravity MCP server, though a great candidate for future timeline interoperability.

#### OpenChatCut (`0xsline/OpenChatCut`)
- **URL:** https://github.com/0xsline/OpenChatCut
- **License:** **AGPL-3.0** (`GNU AFFERO GENERAL PUBLIC LICENSE v3`) — verified; do **not** copy code into Apache-2.0 Klippo. Also bundles **Remotion**, which introduces commercial licensing restrictions for >3-person companies.
- **Features:** Local-first conversational AI video editor with multi-track timeline, Agent Skills, MCP integration, and Remotion rendering.

#### Other Notable MCP Servers (Brief)
- **DaVinci Resolve MCP** / **Adobe Premiere Pro MCP** (`leancoderkavy/premiere-pro-mcp`, MIT): Bridge to proprietary desktop NLEs; violates Klippo's standalone, zero-proprietary-app goal.
- **Raw FFmpeg MCPs** (`misbahsy/video-audio-mcp`, `kush36agrawal/video_editor_mcp`): Good prototypes, poor ergonomics and high security/prompt-injection risk without structured timeline state and command allowlisting.
- **QuiK-Clip** (referenced on LobeHub, Dec 2026): Demonstrates strong async MCP lifecycle patterns (`cancel_job`, `poll_after_sec`, stage-stamp resume) and CMX 3600 EDL export.

---

### 2.2 Programmatic Video & Motion Graphics Frameworks

#### HyperFrames (`heygen-com/hyperframes`)
- **URL:** https://github.com/heygen-com/hyperframes (website: https://hyperframes.heygen.com/)
- **License:** Apache-2.0 (released April 2026; 114.8k GitHub stars cited as of Dec 27, 2026).
- **Language:** TypeScript / HTML / CSS / JS monorepo.
- **Architecture:** Defines a video composition as standard HTML/CSS/JS with data attributes for timing/tracks. Supports GSAP, CSS animations, Lottie, Three.js, Anime.js, WAAPI, or custom frame adapters. Renders deterministically by seeking each frame in headless Chromium (`chrome-headless-shell`) and encoding via FFmpeg. Supports parallel Chrome workers (`--workers auto`).
- **Why It Matters for Klippo:** LLMs are vastly better at generating clean HTML/CSS/SVG motion graphics than raw FFmpeg `drawtext`/expression spaghetti or niche DSLs. Adopting a **HyperFrames-compatible (or clean minimal equivalent) HTML frame-capture contract** gives Klippo Apache-2.0 freedom with zero Remotion licensing risk.
- **Hardware Caution:** Headless Chromium requires extra RAM/CPU; therefore, Klippo keeps FFmpeg-only rendering as Tier 1 and headless Chromium as **optional Tier 2** for rich motion-graphics styles. Note `--no-browser-gpu` flag importance on CPU-only machines to prevent GPU probe hangs.

#### Remotion (`remotion-dev/remotion`)
- **URL:** https://github.com/remotion-dev/remotion
- **License:** Custom Remotion License (v5.0): Free for individuals, non-profits, and for-profit organizations with ≤3 people. **Requires paid Company License** (with telemetry/usage reporting via `@remotion/licensing`) for larger commercial entities.
- **Verdict for Klippo:** **Do NOT make Remotion a core dependency.** Making Klippo depend on Remotion would disqualify it from being a truly unrestricted, commercially usable open-source project. Mention it only as an optional external adapter/exporter if a user explicitly wants it.

#### Motion Canvas (`motion-canvas/motion-canvas`)
- **URL:** https://github.com/motion-canvas/motion-canvas
- **License:** MIT (verify latest version before integration).
- **Verdict:** Excellent for procedural vector/diagram animations (like our Explainer style), though HTML/CSS/SVG via headless Chromium is more broadly fluent for LLMs and covers both UI cards and SVG line-drawing animations in one runtime.

---

### 2.3 Video Processing, Audio & AI Intelligence Building Blocks

- **FFmpeg / ffprobe** (`https://github.com/FFmpeg/FFmpeg`): Ubiquitous, battle-tested C engine for probing, cutting, scaling, compositing, color grading, audio ducking, loudness normalization (`loudnorm`), ASS/SRT subtitle burning, and H.264/HEVC/AV1 encoding.
- **faster-whisper** (`https://github.com/SYSTRAN/faster-whisper`, MIT): CTranslate2-based Whisper inference — up to 4× faster than `openai/whisper` with lower memory footprint and 8-bit (`int8`) CPU quantization for 8 GB RAM laptops.
- **WhisperX** (`https://github.com/m-bain/whisperX`, BSD-2-Clause): Adds batched inference, wav2vec2 forced alignment for sharper word-level timestamps, and optional `pyannote` speaker diarization. Important nuance: **only the English alignment model is MIT**; some non-English alignment models and `pyannote` carry separate/gated licenses (see `LICENSE_AUDIT.md`).
- **Silero VAD** (`https://github.com/snakers4/silero-vad`, MIT code + weights): Tiny, fast, offline voice activity detector ideal for silence detection and tightening speech cuts on CPU-only machines.
- **auto-editor** (`https://github.com/WyattBlue/auto-editor`, Unlicense / public domain, Nim): Fast CLI for silence/motion cutting and exporting timelines to DaVinci Resolve, Final Cut Pro, Shotcut, Kdenlive, and CMX 3600 EDL. Good inspiration (or optional external tool) for dead-air removal and NLE interchange export.
- **PySceneDetect** (`https://github.com/Breakthrough/PySceneDetect`, BSD-3-Clause): Python/OpenCV shot-boundary detector essential for **creator-style analysis** (measuring cuts/minute and average shot duration) and B-roll splitting.
- **OpenTimelineIO** (`https://github.com/AcademySoftwareFoundation/OpenTimelineIO`, Apache-2.0): Industry-standard timeline interchange API/schema. Rather than replacing Klippo's simpler short-form JSON schema, Klippo can offer an optional OTIO export adapter for users finishing edits in DaVinci Resolve/Premiere.
- **MediaPipe** (`https://github.com/google-ai-edge/mediapipe`, Apache-2.0): Fast cross-platform selfie/person segmentation running on CPU on both Linux and Windows — enables Klippo's **cross-platform word-behind-head effect** where OrionEdits currently requires macOS.
- **Vertigo** (`https://github.com/SysAdminDoc/Vertigo`, MIT): Excellent local-first reference for platform safe-zone validation, resumable job manifests, stale-FFmpeg version preflight checks, and clean partial-output cleanup.

---

## 3. Strategic Positioning for Klippo

Klippo fills a clear gap left by existing tools:
- **vs. OrionEdits:** Open-source (Apache-2.0 / MIT), no account or license server, Linux + Windows + macOS parity (including cross-platform subject segmentation), no vendor lock-in.
- **vs. Raw FFmpeg MCPs:** Stateful declarative timeline (`timeline.json`), deterministic rendering, atomic undo/redo, visual QA stills, and Antigravity-native plugin/skills.
- **vs. Remotion-based editors:** Zero source-available/company-license traps; optional HTML/CSS/SVG motion graphics via Apache-2.0 Chromium frame capture.
- **vs. Full Desktop NLEs (Shotcut/OpenReel):** Minimal, local-first, low-RAM core optimized for **agentic short-form editing inside Google Antigravity** — with optional MCP App preview UI inside the Antigravity App.

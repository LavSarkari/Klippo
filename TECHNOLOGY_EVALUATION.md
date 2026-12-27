# Klippo — Technology Evaluation

This document evaluates candidate technologies for every subsystem in Klippo against six criteria: **Performance**, **Licensing**, **Complexity**, **Maintenance**, **8 GB / 16 GB RAM CPU-only viability**, and **Cross-platform packaging (Windows 10/11 & Linux)**.

---

## 1. MCP Server Runtime: Python vs. TypeScript

| Dimension | Python 3.11+ (`mcp` / `FastMCP`) | TypeScript / Node.js 22 (`@modelcontextprotocol/sdk`) |
|---|---|---|
| Ecosystem fit for AI/media | **Best:** Direct access to `faster-whisper`, `whisperx`, `silero-vad`, `pyscenedetect`, `mediapipe`, `onnxruntime`, `numpy`, `pillow`, `pydantic` with zero IPC serialization | Weak for local ML/audio: requires spawning Python sidecars anyway for Whisper/VAD/OpenCV/segmentation |
| Packaging & install | Excellent via `uv` / `uvx` (manages isolated Python 3.12 without admin rights on Windows/Linux) | Excellent via `npx` / bundled Node (note Antigravity bundles Node when `"command": "node"`) |
| Memory footprint | ~60–120 MB idle before loading ML models | ~40–80 MB idle (plus child Python worker memory if ML used) |
| Type safety & schema | Pydantic v2 generates strict JSON Schemas directly for MCP tool inputs and `timeline.json` | Zod generates strict JSON Schemas; great for HTML/MCP App UI |
| Maintenance burden | **Single language** for core server + ML + probing + FFmpeg orchestration | Dual-language repo if Python handles ML |

**Recommendation:** **Python 3.11+ (`FastMCP`)** for the core MCP server and all media/AI pipelines. Use minimal vanilla HTML/CSS/JS (or a small optional TypeScript build) *only* for Tier 2 motion-graphics templates and the optional Antigravity MCP App viewer.

---

## 2. Video Rendering Engine: FFmpeg vs. Remotion vs. HyperFrames-Style Chromium vs. MLT

| Option | Strengths | Weaknesses | License | 8 GB RAM CPU Viability |
|---|---|---|---|---|
| **FFmpeg (direct CLI filtergraphs)** | Fastest, lowest RAM, rock-solid codec/audio/LUT/ASS support, hardware encoders (`nvenc`/`qsv`/`amf`/`videotoolbox`) | Complex motion graphics (glassmorphism, animated SVG charts, 3D perspective) are brittle in raw filtergraphs | LGPL-2.1+ core / GPL-2.0+ with `x264`/`x265` | **Excellent** |
| **Headless Chromium frame capture (HyperFrames pattern)** | LLMs excel at HTML/CSS/SVG/GSAP; pixel-accurate glass cards, charts, typography, torn-paper collages | Higher RAM (300–900 MB per worker); slower frame capture on CPU (requires `--no-browser-gpu` on headless CPU) | Apache-2.0 (HyperFrames pattern / Playwright) | **Moderate** (single worker recommended on 8 GB RAM) |
| **Remotion** | Mature React video ecosystem, studio preview, great docs | **Company License required** for for-profit orgs >3 people; adds heavy React/bundler toolchain | Source-available / Commercial | Moderate |
| **MLT Framework** | Multi-track C++ engine behind Shotcut/Kdenlive | Poor ergonomics for modern web-grade motion graphics; heavier C++ binding setup on Windows | LGPL-2.1 | Good |
| **NumPy / Pillow frame loop (Kurgu style)** | Simple Python code, zero browser needed | Slow for 1080p30 full-frame compositing and complex CSS animations | BSD / HPND | Moderate–Slow |

**Recommendation:** **Hybrid Dual-Tier Rendering**:
- **Tier 1 (Default / MVP):** **FFmpeg-only** pipeline for cutting, concat, transitions, reframing, color grading, ASS/libass karaoke captions, simple overlays, audio ducking, and final MP4 encoding.
- **Tier 2 (Optional Motion Graphics):** **Deterministic HTML/CSS/SVG frame capture** via headless Chromium (`chrome-headless-shell` / Playwright) exposing a simple `window.renderFrame(frameIndex, timeSec)` contract, outputting transparent PNG/WebM sequence composited onto video via FFmpeg. **Avoid Remotion** to stay genuinely open-source and commercially unrestricted.

---

## 3. Timeline Representation

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **Custom JSON (`timeline.json`) + Pydantic v2** | Minimal, LLM-friendly, diffable, schema-validated, supports short-form primitives (word-linked captions, behind-head layer flag, beat-locked SFX) | Not natively opened by Premiere/Resolve without an exporter | **Recommended (Primary)** |
| **OpenTimelineIO (`.otio`)** | ASWF industry standard, adapters for Resolve/FCP/Premiere | Verbose for short-form word-level captions, CSS motion scenes, and audio ducking rules | **Optional Export Adapter** (Phase 3) |
| **CMX 3600 EDL** | Universal cut-list interchange | Video/audio cuts only; no styling, motion graphics, or captions | **Optional Export Adapter** (Phase 3) |

---

## 4. Speech Recognition (ASR) & Word-Level Alignment

| Engine | Speed (CPU) | RAM Usage (8 GB target) | Word Timestamps | License | Verdict |
|---|---|---|---|---|---|
| **`faster-whisper` (`small`/`base`/`int8`)** | Fast (up to 4× OpenAI Whisper) | `base int8`: ~300–500 MB; `small int8`: ~0.8–1.2 GB | Built-in attention-based | MIT (engine) | **Recommended (Default)** |
| **`faster-whisper` (`large-v3-turbo`)** | Slow on CPU, very fast on CUDA GPU | ~2–4 GB VRAM or RAM | Built-in | MIT (engine) | **Optional GPU tier** |
| **`whisper.cpp` (GGML quantized)** | Very fast CPU, tiny binary | Very low (~200–600 MB) | Built-in token timestamps | MIT | **Good fallback option** |
| **WhisperX + wav2vec2 alignment** | Moderate (adds alignment pass) | Higher (~1.5–3+ GB, PyTorch dep) | **Sharpest** forced-aligned word timings | BSD-2-Clause (check non-EN wav2vec2 model licenses!) | **Optional High-Precision Tier** |
| **Cloud ASR (optional BYOK)** | Instant, zero local CPU | Zero local | Provider-dependent | Commercial API | **Opt-in only, never required** |

**Recommendation:** Default to **`faster-whisper`** with `int8` quantization (`base` or `small` model depending on detected RAM), with lazy first-run model download. Offer **WhisperX** and **BYOK cloud ASR** as optional adapters behind a clean `TranscriptionProvider` interface.

---

## 5. Silence Detection & Scene Detection

- **Silence / Speech Detection:**
  - Primary: **Silero VAD** (MIT code + weights, tiny ONNX model ~2 MB, runs ~100× faster than realtime on CPU, distinguishes speech from background noise/music far better than dB threshold alone).
  - Zero-ML fallback: FFmpeg `silencedetect` filter (built-in, instantaneous).
- **Scene Detection (for Creator-Style Analysis & B-Roll Splitting):**
  - Primary: **PySceneDetect** (BSD-3-Clause, `ContentDetector` + `AdaptiveDetector`).
  - Zero-extra-dep fallback: FFmpeg `select='gt(scene,0.3)'` filter.

---

## 6. Subject Segmentation (Word-Behind-Head Effect)

| Model / Library | Platforms | CPU Speed | Edge Quality | License | Verdict |
|---|---|---|---|---|---|
| **MediaPipe Selfie / Multiclass Segmentation** | Linux, Windows, macOS | Fast on CPU | Good (harder hair edges; improved with bilateral/feather refinement) | Apache-2.0 | **Recommended (Default cross-platform)** |
| **Robust Video Matting (RVM)** | Linux, Windows, macOS | Moderate on CPU, fast on GPU | Excellent hair/temporal stability | **GPL-3.0 + non-commercial `VideoMatte240K`** | **Do NOT bundle** (optional user-supplied plugin only if legal) |
| **Background-free / foreground fallback** | All | Instant | Graphics render cleanly in front of speaker | None | **Safe fallback** for low-spec hardware |

*This directly solves OrionEdits' documented limitation where behind-head cut-out only works reliably on macOS.*

---

## 7. Audio Mixing, Ducking & Mastering

- **Engine:** **FFmpeg** filtergraphs (`acompressor`, `highpass`/`lowpass`, `sidechaincompress` for dynamic music ducking under speech, `amix`, `atempo` for pitch-preserved speed adjustments, `loudnorm` two-pass targeting `-14 LUFS`, `ebur128` for QA verification).
- **Zero extra DSP dependencies required** for MVP. Optional future enhancement: DeepFilterNet / RNNoise for heavy room-noise reduction.

---

## 8. Frame Extraction & Visual QA

- **Frame Extraction:** FFmpeg single-frame seek (`-ss` before `-i` for fast keyframe-assisted preview, or accurate seek after `-i` for exact cut-point verification).
- **Automated Checks (Zero LLM tokens):** Pillow + NumPy checks for blank/black frames, frozen frames, safe-zone bounding box intersection, contrast ratio of caption text vs background patch, and FFmpeg `ebur128` LUFS / true-peak check.
- **Vision LLM Checks:** Return 3–8 resized JPEG/PNG QA contact sheets or stills (e.g., 540×960) via MCP `ImageContent` so the multimodal model inspects framing, face occlusion, and typography without burning context tokens on full 1080p frames.

---

## 9. Project Persistence & Revision History

- **MVP Choice:** **Plain filesystem directory** per project (`timeline.json`, `media/`, `transcripts/`, `renders/`, `qa/`, `history/`, `memory.json`).
  - Zero database server, zero schema migration lock-in, trivially inspectable and git-friendly.
  - Atomic writes via temp-file + `os.replace()` to prevent corrupt timelines on crash.
  - Append-only JSON snapshots/patches in `history/` (`rev_0001.json`, `rev_0002.json`...) with a `HEAD` pointer for deterministic `undo`/`redo`.
- **When to reconsider:** Only if a user needs cross-project full-text search across thousands of media assets (future optional SQLite index — out of scope for MVP).

---

## 10. Preview Interface

- **Primary (Zero-App):** Headless QA stills returned directly in chat via MCP + final MP4 file path.
- **Enhanced (Antigravity App):** Optional **Antigravity MCP App** (`ui://klippo/studio.html`, `com.google.antigravity/ui` `aux_pane` entrypoint) providing an interactive compact timeline scrubber, transcript word selector, style switcher, and frame preview inside the Antigravity sidebar. Gracefully degrades to plain-text responses on Antigravity CLI/IDE.
- **Future Optional:** Standalone local web preview (`127.0.0.1`) mirroring Kurgu's model for users outside Antigravity App.

---

## 11. Cross-Platform Packaging

- **Primary Distribution:** `uv` / `uvx` Python package (`pyproject.toml` with optional extras: `klippo[base]`, `klippo[whisper]`, `klippo[segmentation]`, `klippo[motion]`, `klippo[all]`).
- **FFmpeg Bootstrap:** `klippo doctor --json` checks PATH, Python version, hardware encoders, available RAM, disk space, and FFmpeg version (warning on stale builds with known advisories). `klippo setup-ffmpeg` optionally downloads a SHA-256-verified static build directly to user space (no admin rights; keeps GPL FFmpeg binaries out of Klippo's repo/wheel!).
- **Antigravity Packaging:** Native Antigravity plugin folder (`plugin.json`, `mcp_config.json`, `hooks.json`, `rules/AGENTS.md`, `skills/klippo-*/SKILL.md`) installable via `agy plugin install`.

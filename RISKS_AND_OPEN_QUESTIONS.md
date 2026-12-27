# Klippo — Risks and Open Questions

## 1. Technical & Architectural Risks

| ID | Risk | Severity | Likelihood | Mitigation |
|---|---|---|---|---|
| **R1** | **MediaPipe hair/edge quality vs. RVM:** Cross-platform Apache-2.0 MediaPipe segmentation produces harder edges around hair/fingers than GPL-3.0 RVM. | Medium | High | Apply temporal mask smoothing + feathered alpha refinement; allow graceful foreground fallback when confidence/model is absent. *(Note: `mediapipe==1.5.0` removed legacy `mp.solutions`; `depth.py` uses `mediapipe.tasks` ImageSegmenter and `depth_available()` honestly reports `ready: false` until a local `.tflite`/`.task` model is provided in `~/.klippo/models/` or `KLIPPO_SEGMENTER_MODEL`.)* |
| **R2** | **8 GB RAM OOM with Chromium + Whisper + FFmpeg:** Running multiple heavy runtimes simultaneously can crash 8 GB RAM laptops. | High | Medium | Run stages sequentially with explicit teardown (`gc.collect()`, subprocess exit); cap Tier 2 Chromium to 1 worker with `--no-browser-gpu` on ≤8 GB RAM; default to `faster-whisper` `base`/`small` `int8`; keep Tier 1 FFmpeg-only usable everywhere. |
| **R3** | **FFmpeg version fragmentation & security advisories:** Users have wildly varying FFmpeg builds (some old, some missing `libass` or `loudnorm`). | Medium | High | `klippo doctor --json` verifies FFmpeg ≥6.1, required filters, and flags stale versions; `klippo setup-ffmpeg` provides optional SHA-256-verified static build in user space. |
| **R4** | **VFR (Variable Frame Rate) phone footage causing A/V desync:** Phone clips often drift audio vs captions during cuts. | High | High | Detect VFR during `klippo_media_probe` and offer automatic CFR proxy normalization (`fps=30`, `-vsync cfr`) into `.cache/` before cutting/transcription. |
| **R5** | **Antigravity MCP tool timeout (180 s default):** Transcription or 1080p renders exceeding 180 s fail if synchronous. | High | High | Default long tools to `async_mode: true` (`job_id` + `klippo_job_status` + `poll_after_sec`) and set `timeoutSeconds: 300` in `mcp_config.json`. |
| **R6** | **Determinism breaks in Chromium motion templates:** CSS transitions tied to wall-clock time or unseeded randomness cause flicker/non-reproducible frames. | Medium | Medium | Enforce strict `window.renderFrame(frameIndex, timeSec)` seek contract; forbid `setTimeout`/`requestAnimationFrame` in template validator; pass explicit `seed` from `timeline.json`. |
| **R7** | **SmartScreen / Defender warnings on Windows:** Un-signed executables or downloaded binaries trigger warnings. | Medium | Medium | Distribute primarily via `uv`/`uvx` Python source package rather than unsigned `.exe` wrappers; document `winget install Gyan.FFmpeg` alongside `setup-ffmpeg`. |
| **R8** | **Antigravity plugin schema/variable differences across versions:** `${PLUGIN_ROOT}` / `${PLUGIN_DATA}` or `hooks.json` behavior may differ between Antigravity App, CLI, and IDE. | Medium | Medium | Validate explicitly in **Phase 0 spike** using `agy plugin validate --strict` on Linux and Windows before locking packaging scripts. |

---

## 2. Legal, Licensing & Ethical Risks

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| **L1** | **Accidental GPL contamination from bundling FFmpeg (`libx264`/`libx265`)** | High | Never bundle GPL FFmpeg binaries inside Klippo's Apache-2.0 wheel/repo; fetch on user's machine or use system FFmpeg. |
| **L2** | **Non-commercial model-weight traps (WhisperX non-EN aligners, RVM, AudioCraft, ProPainter)** | High | Audit every model card before adding to defaults; keep `faster-whisper` + `Silero VAD` (MIT) as core; isolate optional adapters with explicit license prompts. |
| **L3** | **Creator-style cloning copyright / platform ToS** | Medium | Require user-supplied local reference clips by default; keep `yt-dlp` optional and disabled by default; extract only *quantitative editing statistics*, never frames, voices, or scripts. |
| **L4** | **Lookalike/trade-dress risk with OrionEdits** | Low–Medium | Use original style IDs (`klippo-depth-card`, etc.), original OFL fonts, original SVG graphics, and original/CC0 audio. Never copy OrionEdits prompts, names, or example assets. |
| **L5** | **Malicious untrusted `timeline.json` / prompt injection via transcripts** | Medium | No raw `execute_ffmpeg` tool; strict Pydantic allowlists; path traversal checks; network-blocked headless Chromium; treat transcript text as untrusted data. |

---

## 3. Explicit Open Questions (To Resolve During Review / Phase 0)

1. **External Repo Licenses (Resolved 2026-12-27):**
   - `leodavincs/kurgu` is verified **MIT** (`Copyright (c) 2026 leodavincs`).
   - `0xsline/OpenChatCut` is verified **AGPL-3.0** — do **not** copy code into Apache-2.0 Klippo.
2. **OrionEdits Unknowns:**
   - Exact content of `https://orionedits.com/mcp/` (could not be fetched via browse tool; irrelevant to clean-room implementation, noted for completeness).
3. **Antigravity Surface Behavior:**
   - Does `uvx` launch smoothly from Antigravity App on Windows 10/11 when `uv` is installed via `winget` (PATH propagation across GUI app restarts)?
   - Should the Phase 4 MCP App UI (`aux_pane`) bundle pre-built static HTML in the plugin repo to avoid requiring Node.js for end users? (Recommended: **yes**, single self-contained HTML file `< 10 MiB`.)
4. **Caption Precision Default:**
   - Is `faster-whisper`'s native attention-based word timestamp accuracy sufficient for karaoke/behind-head sync on fast-talking reels, or should we benchmark a lightweight MIT/Apache forced aligner (like `ctc-forced-aligner`) against WhisperX?
5. **Starter Audio Assets (Resolved 2026-12-27):**
   - Klippo ships **7 CC0 synthesized procedural SFX** (`whoosh`, `pop`, `hit`, `riser`, `tick`, `shutter`, `sub_boom`) generated deterministically via `audio.py` and indexed by `klippo_audio_catalog` (zero attribution risk, tiny repo size; CC0 music beds remain user-supplied).
6. **Optional Local TTS for Faceless Mode (`klippo-editorial-cutout`):**
   - Which local TTS engine offers the best permissive license + voice quality + low RAM footprint on Windows/Linux CPU (e.g., evaluate Piper vs. Kokoro weights before Phase 3)?
7. **Klippo Repository License Confirmation (Resolved 2026-12-27):**
   - **Apache-2.0** confirmed — root `LICENSE` file is Apache-2.0.

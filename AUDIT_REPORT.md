# Klippo — Skeptical Technical & License Audit Report

**Audit Date:** 2026-12-27  
**Scope:** Critical review of the 10 Markdown architecture/research docs in `/home/antigravity/LavSarkari/Klippo/` (`SYSTEM_ARCHITECTURE.md`, `LICENSE_AUDIT.md`, `TECHNOLOGY_EVALUATION.md`, `MCP_TOOL_SPECIFICATION.md`, `TIMELINE_SCHEMA.md`, `COMPETITIVE_ANALYSIS.md`, `RISKS_AND_OPEN_QUESTIONS.md`, `IMPLEMENTATION_ROADMAP.md`, plus referenced ecosystem assumptions).  
**Environment Note:** `agy` CLI is **NOT installed** on this VM. All Google Antigravity plugin/host behaviors (`agy plugin validate --strict`, `${PLUGIN_ROOT}` / `${PLUGIN_DATA}` expansion, root `hooks.json` staging, `timeoutSeconds: 300`, `aux_pane` MCP Apps) are **unverified here** and must be flagged **verify locally with `agy`**.

> **Post-Implementation Status (2026-12-27, Milestones M1–M4):** The original audit below is preserved as historical context. Key engineering findings have since been resolved in the local build: **33 FastMCP tools** (verified by `scripts/smoke_test_mcp.py`), **14 timeline ops** with linked-track rippling in `cut_ranges` and `.timeline.lock` advisory locking, rational `fps_num`/`fps_den`, disk-backed `.cache/jobs/`, external `transcripts/<id>.json`, **3 bundled SIL OFL 1.1 font families** (`Inter`, `Anton`, `Instrument Serif`), **7 CC0 synthesized SFX**, **6 aspect-aware Tier 2 templates** shared by **10 aligned styles**, honest `mediapipe.tasks` ImageSegmenter readiness (`depth_available()` returns `ready: false` until a local `.tflite`/`.task` model is supplied via `~/.klippo/models/` or `KLIPPO_SEGMENTER_MODEL`), `qa_inspect()` with `av_duration_drift`, `audio_lufs`, `safe_zone_margins`, and `qa/contact_sheet.png`, and Apache-2.0 root `LICENSE`. Verification baseline: `uv run pytest -v` (`46 passed`), `uv run python scripts/smoke_test_mcp.py` (`SMOKE_TEST_PASSED`, 33 tools). Still unverified on this VM: `agy` CLI plugin checks, MediaPipe weights (not bundled), and live OrionEdits video playback inside the sandbox.

---

## 1. Executive Verdict

The core architectural thesis — **local-first Python (`FastMCP`) + atomic JSON timeline + FFmpeg Tier 1 + strict no-Remotion/no-RVM stance** — is **sound and worth keeping**.

However, the current docs suffer from **significant scope bloat, two major license misclassifications, several brittle runtime assumptions, and a broken plugin packaging path**. Before building beyond the vertical slice, Klippo should trim the MVP tool surface, fix the license ledger, harden timeline timebase math and async job persistence, and stop relying on unverified Antigravity host magic.

---

## 2. Live License Audit Verification (Verified via GitHub API & Web Search)

All 10 target dependencies/references were checked directly on 2026-12-27 using `gh api repos/<owner>/<repo>/license` (plus `LICENSE` file headers where flagged) and web search against `ffmpeg.org/legal.html`.

| Component | Doc Claim | Actual Verified License | Status / Action Required |
|---|---|---|---|
| `leodavincs/kurgu` | `UNVERIFIED` (`LICENSE_AUDIT.md:42`, `COMPETITIVE_ANALYSIS.md:12,40`, `RISKS_AND_OPEN_QUESTIONS.md:33`) | **MIT** (`Copyright (c) 2026 leodavincs`, [LICENSE](https://github.com/leodavincs/kurgu/blob/main/LICENSE)) | **Update docs.** Safe architectural/code reference with MIT notice preservation. |
| `0xsline/OpenChatCut` | "README cites MIT; root `LICENSE` unverified" (`LICENSE_AUDIT.md:43`, `COMPETITIVE_ANALYSIS.md:17,69`) | **AGPL-3.0** (`GNU AFFERO GENERAL PUBLIC LICENSE v3`, [LICENSE](https://github.com/0xsline/OpenChatCut/blob/main/LICENSE)) | **CRITICAL CORRECTION.** Strong network copyleft + Remotion commercial dependency. Do **NOT** copy code into Apache-2.0 Klippo. |
| `heygen-com/hyperframes` | Apache-2.0, "audit transitively" (`LICENSE_AUDIT.md:33`) | **Apache-2.0** root ([LICENSE](https://github.com/heygen-com/hyperframes/blob/main/LICENSE)) — **with asset traps** | **Confirmed + new risk:** GitHub issue #10033 (Dec 12, 2026) documents that its bundled fallback SFX library is under the **Pixabay Content License** (NOT CC0/CC-BY as its `sfx.md` claims). `CREDITS.md` also lists assets with "Origin to be confirmed with the author" and vendored GSAP (`GSAP-NOTICE.txt`). Never vendor HyperFrames' asset/SFX packs. |
| `KyaniteLabs/kinocut` | Apache-2.0 (`LICENSE_AUDIT.md:9`, `COMPETITIVE_ANALYSIS.md:15`) | **Apache-2.0** ([LICENSE](https://github.com/KyaniteLabs/kinocut/blob/master/LICENSE)) | **Confirmed.** Safe reference. Note Kinocut keeps only **18 default MCP tools** (hiding ~192 behind `KINOCUT_TOOLS=all`) — Klippo should copy that discipline. |
| `SYSTRAN/faster-whisper` | MIT (`LICENSE_AUDIT.md:24`) | **MIT** ([LICENSE](https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE)) | **Confirmed.** Code is MIT; verify Hugging Face model cards if swapping checkpoints. |
| `snakers4/silero-vad` | MIT code + weights (`LICENSE_AUDIT.md:27`) | **MIT** ([LICENSE](https://github.com/snakers4/silero-vad/blob/master/LICENSE)) | **Confirmed.** Safe core dependency. |
| `Breakthrough/PySceneDetect` | BSD-3-Clause (`LICENSE_AUDIT.md:28`) | **BSD-3-Clause** ([LICENSE](https://github.com/Breakthrough/PySceneDetect/blob/main/LICENSE)) | **Confirmed.** Safe optional dependency. |
| `google-ai-edge/mediapipe` | Apache-2.0, "verify `.tflite` model cards" (`LICENSE_AUDIT.md:30`) | **Apache-2.0** root ([LICENSE](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE)) — **open model-card issues** | **Confirmed + nuance:** Open issues #6434, #6438, #6446 (Dec 2026) show native binary packages lack complete third-party notice inventories and Google has not formally confirmed `.task` bundle redistribution/training provenance for closed-source commercial apps. Keep as lazy runtime download; never bundle `.task` weights in Klippo wheels. |
| `m-bain/whisperX` | BSD-2-Clause; non-EN aligner trap (`LICENSE_AUDIT.md:37`) | **BSD-2-Clause** ([LICENSE](https://github.com/m-bain/whisperX/blob/main/LICENSE)) | **Confirmed.** Issue #962 verifies `fr`, `de`, `es`, `it` default alignment models (`VOXPOPULI_ASR_BASE_10K_*`) are **CC-BY-NC 4.0**; only English (`WAV2VEC2_ASR_BASE_960H`) is MIT. Do not bundle by default. |
| `FFmpeg` (LGPL vs GPL) | LGPL-2.1+ core; GPL with `libx264`/`libx265` (`LICENSE_AUDIT.md:22-23`) | **LGPL-2.1+ / GPL-2.0+** ([ffmpeg.org/legal.html](https://www.ffmpeg.org/legal.html)) | **Confirmed.** Enabling `--enable-gpl` (e.g., `libx264`, `libx265`) makes that FFmpeg build GPL. Standard `apt`/`winget`/`BtbN` builds are GPL. Calling FFmpeg as an external CLI subprocess keeps Apache-2.0 Python code unencumbered, provided Klippo never statically links or embeds GPL binaries in its wheel/installer. H.264/HEVC codec patent disclaimers remain relevant for commercial distributors. |

*(Not re-fetched via API: `remotion-dev/remotion`, `PeterL1n/RobustVideoMatting`, `openai/whisper`, `OpenNMT/CTranslate2`, `microsoft/onnxruntime`, `microsoft/playwright` — docs' existing warnings on Remotion's commercial license and RVM's GPL-3.0 + non-commercial dataset remain appropriate rejections.)*

---

## 3. Brittle Assumptions, Bugs & Hidden Complexity

### High Severity

1. **Broken `mcp_config.json` path assumption (`SYSTEM_ARCHITECTURE.md:116`)**
   - Docs propose: `"args": ["--from", "${PLUGIN_ROOT}/..", "klippo-mcp"]`.
   - **Failure mode:** If `agy plugin install ./plugins/klippo` copies only the `plugins/klippo/` subtree into an Antigravity plugins cache, `${PLUGIN_ROOT}/..` will **not** contain `pyproject.toml` or `src/klippo/`.
   - **Fix:** Publish to PyPI (`uvx klippo-mcp`) or point `--from` at a pinned git URL, and **verify locally with `agy`**.

2. **In-memory async job state loss on `stdio` restart (`MCP_TOOL_SPECIFICATION.md:41-53`)**
   - Docs mandate `async_mode: true` (`job_id` + `klippo_job_status` + `klippo_job_cancel`) to dodge Antigravity's 180 s default timeout, but specify **no persistence format**.
   - **Failure mode:** Any `stdio` server restart (plugin reload, crash, new chat) wipes in-memory job registries, stranding orphaned FFmpeg subprocesses and returning `JOB_NOT_FOUND`.
   - **Fix:** Persist job state atomically to `<project>/.cache/jobs/<job_id>.json` (PID, stage, progress, temp output path, status) and reap stale PIDs on server startup. For the Phase 1 vertical slice, synchronous draft renders (<15 s) are far simpler and less fragile.

3. **Timeline rounding drift & lack of NTSC fractional FPS (`TIMELINE_SCHEMA.md:9,31,214`)**
   - Using integer `ms` is better than raw floats, **but** `fps: 30` cannot represent real camera rates (`29.97` = `30000/1001`, `23.976` = `24000/1001`, `59.94` = `60000/1001`), and invariant #3 permits `±2 ms` per clip on speed edits. Across 50–100 jump cuts, per-clip rounding accumulates **1–3 frames of A/V desync**.
   - **Fix:** Store rational frame rate (`fps_num`, `fps_den`) in `canvas` and compute concatenated cut offsets cumulatively in frame/sample ticks during FFmpeg compilation.

4. **Embedded `words[]` inside `timeline.json` risks hitting 1 MiB MCP limit (`TIMELINE_SCHEMA.md:162`, `MCP_TOOL_SPECIFICATION.md:7`)**
   - Putting every transcript word object directly inside `timeline.json` means a 15–30 min talking-head source (3,000–6,000 words) will blow past Antigravity's 1 MiB `CallToolResult` persistence cap when `klippo_timeline_get` is called.
   - **Fix:** Keep full word arrays in `transcripts/<asset_id>.json` and store compact caption blocks or word-ID range references in `timeline.json`, or strictly require pagination on `klippo_timeline_get`.

5. **Windows PATH propagation for `uvx` (`SYSTEM_ARCHITECTURE.md:115`, `RISKS_AND_OPEN_QUESTIONS.md:38`)**
   - GUI hosts on Windows frequently do not pick up freshly added `winget`/PowerShell `PATH` entries without a full restart or logout, causing `"command": "uvx"` to fail with `ENOENT`.
   - **Fix:** Document restarting Antigravity after installing `uv`, and support absolute path override in `klippo doctor --json` diagnostics.

### Medium Severity

6. **FFmpeg `libass` / `drawtext` availability & Windows path escaping (`SYSTEM_ARCHITECTURE.md:69-70`)**
   - Minimal Linux or LGPL Windows FFmpeg builds often omit `--enable-libass` or `--enable-libfreetype`.
   - On Windows, passing an absolute path with drive letter (`C:\...`) directly into FFmpeg's `subtitles=` or `ass=` filter breaks filtergraph parsing due to `:` and `\` escaping.
   - **Fix:** Check filters explicitly in `klippo_system_doctor()`, pass `cwd=<dir>` with a relative filename to `subtitles=`/`ass=`, and provide a clear `drawtext` fallback (with warning) when `libass` is missing.

7. **Creator-style analysis promises impossible metrics without extra ML deps (`MCP_TOOL_SPECIFICATION.md:236-239`)**
   - `klippo_style_analyze_reference` promises `caption_word_count_est` and `audio_bed_db_est` from PySceneDetect + K-means. Neither can detect burned-in text (needs OCR) or separate background music from speech (needs source separation like Demucs).
   - **Fix:** Either drop those two fields and scope the tool honestly to cuts/min, shot duration, palette, and overall LUFS — or list the required ML dependencies and runtime costs.

8. **Whisper attention timestamp drift (`TECHNOLOGY_EVALUATION.md:51`)**
   - `faster-whisper` native attention word timestamps commonly drift 100–400 ms on fast speech, music beds, or after silences, and hallucinate repeated tokens in quiet gaps unless VAD-filtered (`vad_filter=True`). Don't market vanilla `faster-whisper` as frame-accurate karaoke sync.

9. **MediaPipe hair/edge quality & OpenCV bloat (`RISKS_AND_OPEN_QUESTIONS.md:7`)**
   - Joint bilateral + temporal smoothing requires `opencv-python-headless` (~60–100 MB) and heavy per-frame CPU compute on 8 GB laptops, yet still produces edge chatter around curly hair, glasses, and rapid hand motion. Set realistic expectations: treat behind-head text as best-effort / experimental on CPU-only Tier 2.

10. **Network-blocked Chromium breaks CDN fonts (`SYSTEM_ARCHITECTURE.md:184`)**
    - Blocking external network requests in headless Chromium is right for security, **but** any HTML template referencing Google Fonts CDN silently falls back to system fonts (different metrics/line wraps between Linux and Windows). All Tier 2 OFL fonts must be bundled locally or fetched once to user data dir and referenced via local paths.

11. **Hooks are NOT a security boundary (`SYSTEM_ARCHITECTURE.md:130-132`)**
    - `PreToolUse` / `PostToolUse` in `hooks.json` only run inside Antigravity plugin hosts (and must be verified locally with `agy`). Standalone MCP clients bypass them completely. Enforce all path sandboxing and audit logging inside the Python server itself.

12. **Optional `expected_revision` invites lost updates (`MCP_TOOL_SPECIFICATION.md:187`)**
    - Once both the agent and an `aux_pane` UI can write `timeline.json`, optional optimistic locking lets stale edits clobber newer ones. Require a lockfile (`.timeline.lock`) around atomic writes and encourage `expected_revision` checks.

### Unverified Locally (Flagged)

- **`verify locally with `agy``:**
  - `agy plugin validate ./plugins/klippo --strict`
  - `${PLUGIN_ROOT}` and `${PLUGIN_DATA}` expansion in `mcp_config.json` on Linux & Windows
  - Root `hooks.json` loading/execution in native Antigravity plugins
  - `timeoutSeconds: 300` override behavior vs. 180 s default
  - `ImageContent` multimodal rendering & `ui://klippo/studio.html` (`aux_pane`) MCP App support

---

## 4. Over-Engineering & Spec Bloat

- **13 subsystems, 11 skills, 9 styles, and ~30+ MCP tools** specified before a single 5-second vertical slice rendered. Every extra tool increases LLM tool-selection errors and context overhead.
- **Unnecessary early abstractions:** `export_matrix`, OTIO/EDL export, Streamable HTTP LAN render box, `yt-dlp` ingest, faceless narration TTS, and `aux_pane` studio UI should stay strictly **post-MVP**.
- **Two-pass `loudnorm` for drafts:** Doubles audio decode time unnecessarily; use single-pass or skip for `draft`, two-pass only for `final`.

---

## 5. Prioritized Recommendations

### KEEP
- **Python 3.11+ (`FastMCP`) + `uv`/`uvx`** single-language core (`TECHNOLOGY_EVALUATION.md:17`).
- **Apache-2.0** license for Klippo + strict rejection of **Remotion** (commercial restriction) and **RVM** (GPL-3.0 + non-commercial data).
- **External CLI FFmpeg** (`subprocess.run(list_args, shell=False)`) — never expose raw `execute_ffmpeg` and never bundle GPL FFmpeg binaries inside Klippo wheels.
- **Dual-tier rendering** (Tier 1 FFmpeg-only default; Tier 2 headless Chromium opt-in).
- **Plain filesystem project directory** + atomic temp-write/`os.replace` + `history/` snapshots.
- **In-server path sandboxing** (`Path.resolve()` containment checks).

### SIMPLIFY
- **Trim default MCP tool surface to ~8–12 core tools** for MVP (model after Kinocut's 18-default pattern); hide advanced/experimental tools behind an opt-in config flag.
- **Start with 1 baseline style** (`klippo-clean-cuts`) and 1 skill (`klippo-edit/SKILL.md`); prove end-to-end editing before authoring 9 styles / 11 skills.
- **Keep Phase 1 draft renders synchronous**; add disk-backed async jobs only when long `transcribe`/`final` renders actually need them.
- **Skip two-pass `loudnorm` in `draft` profile**; reserve two-pass for `final`.

### CHANGE
- **Correct `LICENSE_AUDIT.md` & `COMPETITIVE_ANALYSIS.md`:**
  - `leodavincs/kurgu`: `UNVERIFIED` → **MIT**.
  - `0xsline/OpenChatCut`: "MIT / unverified" → **AGPL-3.0**.
  - `heygen-com/hyperframes`: note **Pixabay Content License** fallback SFX trap (issue #10033) & GSAP/unconfirmed asset provenance.
  - `google-ai-edge/mediapipe`: note open `.task` model notice/provenance issues (#6434, #6438, #6446).
- **Fix `mcp_config.json` source resolution:** replace brittle `${PLUGIN_ROOT}/..` with PyPI/git ref or verified plugin packaging, and **verify locally with `agy`**.
- **Add rational FPS (`fps_num`, `fps_den`)** to `TIMELINE_SCHEMA.md` and perform cumulative frame/tick math at render compile time to eliminate jump-cut drift.
- **Persist async job manifests to disk** (`.cache/jobs/<job_id>.json` with PID tracking & startup orphan cleanup).
- **Move `words[]` out of `timeline.json`** into `transcripts/<asset_id>.json` (keep compact blocks/ID ranges in `timeline.json`).
- **Use relative filenames + `cwd`** for FFmpeg `subtitles`/`ass` filters (cross-platform Windows path safety) and check `libass`/`drawtext`/`loudnorm` explicitly in `doctor`.
- **Bundle/cache local OFL `.ttf`/`.woff2` fonts** for network-blocked Chromium Tier 2 templates.
- **Scope `klippo_style_analyze_reference`** honestly (remove OCR/stem-separation metrics unless those deps are actually added).

### DROP (From MVP)
- **Bundling any GPL FFmpeg binary, MediaPipe `.task` weights, or HyperFrames asset/SFX packs** inside Klippo's repository/wheel.
- **Relying on `hooks.json` for security enforcement** (keep optional audit logging only).
- **Phase 1–2 dependencies on WhisperX non-EN aligners, `yt-dlp`, Streamable HTTP, `export_matrix`, OTIO/EDL, and `aux_pane` Studio UI** (defer to Phase 3–4 once core editing is proven).

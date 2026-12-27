# Klippo — System Architecture

## 1. Architectural Principles & Smallest Viable Architecture (SVA)

Klippo is designed around a **Smallest Viable Architecture (SVA)**: a single, local-first **Python 3.11+ MCP server** packaged as a native **Google Antigravity plugin**, operating on plain files inside a project folder and driving **FFmpeg** (always available) plus optional **headless Chromium** (for rich motion graphics).

Explicitly excluded from MVP:
- No microservices, message queues, Docker requirement, or background daemons.
- No database server (PostgreSQL/SQLite) — plain atomic JSON files handle projects, transcripts, history, and memory cleanly.
- No mandatory cloud APIs, accounts, subscriptions, or license checks.
- No Remotion, GPL-3.0 matting weights, or proprietary binaries bundled in the repository.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Host["Google Antigravity (App / CLI / IDE)"]
        Agent["Multimodal AI Agent<br/>(Planner & Creative Director)"]
        Plugin["Klippo Plugin Bundle<br/>plugin.json · mcp_config.json · hooks.json<br/>rules/AGENTS.md · skills/klippo-*/SKILL.md"]
        McpApp["Optional MCP App UI<br/>(aux_pane: ui://klippo/studio.html)"]
    end

    subgraph Server["Klippo MCP Server (Single Local Python Process · stdio)"]
        M1["1. MCP Orchestration Layer<br/>(FastMCP · Async Jobs · Timeouts)"]
        M2["2. Media Ingestion & Probing<br/>(ffprobe · SHA-256 · Preflight)"]
        M3["3. Transcription Engine<br/>(faster-whisper · Optional WhisperX)"]
        M4["4. Video Intelligence Engine<br/>(Silero VAD · PySceneDetect · MediaPipe)"]
        M5["5. Editing Decision Engine<br/>(Silence/Filler/Retake Cut Planner)"]
        M6["6. Timeline & Project Engine<br/>(timeline.json · Pydantic v2 · Patcher)"]
        M7["7. Motion Graphics Engine<br/>(HTML/CSS/SVG · Chromium Tier 2)"]
        M8["8. Audio Processing Engine<br/>(Ducking · SFX · loudnorm -14 LUFS)"]
        M9["9. Rendering Pipeline<br/>(FFmpeg Tier 1 + Alpha Composite)"]
        M10["10. Visual QA Engine<br/>(Auto Checks + Still Frame Export)"]
        M11["11. Style & Template System<br/>(9 Original Styles + Creator Profiles)"]
        M12["12. Memory & Revision History<br/>(history/ Undo-Redo · memory.json)"]
    end

    subgraph Disk["Local Filesystem (<project>/)"]
        Files["timeline.json · brief.json · media/<br/>transcripts/ · history/ · qa/ · renders/"]
    end

    Agent <-->|"stdio JSON-RPC 2.0"| M1
    Plugin -.-> Agent
    McpApp -.->|"Antigravity App only"| M1
    M1 --> M2 & M3 & M4 & M5 & M6 & M7 & M8 & M9 & M10 & M11 & M12
    M6 <--> Files
    M12 <--> Files
    M9 --> Files
    M10 --> Files
```

---

## 3. The 13 Modular Subsystems & Interfaces

Each module lives as a clean Python package under `src/klippo/<module>/` with typed Pydantic I/O contracts. Modules **never** invoke shell strings from untrusted project JSON; all subprocess calls use `subprocess.run(list_of_args, shell=False)`.

| # | Module | Primary Responsibility | Key Internal Interface |
|---|---|---|---|
| 1 | **MCP Orchestration** (`server/`) | Exposes typed MCP tools, handles `stdio` lifecycle, maps long jobs (`render`, `transcribe`, `segment`) to async job IDs with `poll`/`cancel`, returns text + `ImageContent` | `register_tools(mcp: FastMCP, ctx: AppContext)` |
| 2 | **Media Ingestion & Probing** (`media/`) | Copies or references media safely, runs `ffprobe` JSON probe, computes SHA-256 hash, detects VFR/rotation/HDR/audio channels, validates FFmpeg version | `probe(path) -> MediaAsset` · `import_asset(project, path, mode)` |
| 3 | **Transcription Engine** (`transcribe/`) | Extracts 16 kHz mono WAV via FFmpeg, runs `faster-whisper` (`int8` CPU / CUDA GPU), outputs word-level timestamps + confidence; optional WhisperX adapter | `TranscriptionProvider.transcribe(audio_path, model, lang) -> Transcript` |
| 4 | **Video Intelligence** (`intel/`) | Runs Silero VAD speech regions, PySceneDetect shot boundaries, MediaPipe face bbox + optional person segmentation matte cache, palette extraction | `detect_speech(audio) -> list[Span]` · `detect_scenes(video) -> list[SceneCut]` · `segment_subject(video, ranges) -> MaskAsset` |
| 5 | **Editing Decision Engine** (`decisions/`) | Combines transcript + VAD + retakes heuristic (repeated n-grams/fuzzy prefix similarity) into proposed non-destructive cut lists & pacing plans | `plan_cleanup(transcript, vad, opts) -> CutPlan` |
| 6 | **Timeline & Project Engine** (`timeline/`) | Single source of truth (`timeline.json`), strict Pydantic v2 validation, atomic temp-write + `os.replace`, JSON Patch application, duration/overlap invariants, optional OTIO/EDL export | `load(dir) -> Timeline` · `apply_ops(tl, ops) -> Timeline` |
| 7 | **Motion Graphics Engine** (`graphics/`) | **Tier 2 optional:** Generates self-contained HTML/CSS/SVG/Canvas scene bundle implementing `window.renderFrame(i, t)`, captures alpha PNG/WebM frames via headless Chromium (`--no-browser-gpu` when CPU-only) | `render_scene(scene, out_dir, width, height, fps) -> OverlaySequence` |
| 8 | **Audio Processing Engine** (`audio/`) | Builds FFmpeg filtergraphs for voice cleanup (`highpass`, `acompressor`), mood music bed, `sidechaincompress` ducking (-12 to -16 dB), beat-locked SFX placement, `atempo` pitch-safe speedup, `loudnorm` (-14 LUFS), `ebur128` measurement | `build_audio_graph(timeline) -> FilterSpec` · `measure_lufs(path) -> LoudnessReport` |
| 9 | **Rendering Pipeline** (`render/`) | Compiles `timeline.json` into a deterministic FFmpeg execution plan (Tier 1 direct filtergraph; Tier 2 composites cached Chromium overlays + optional segmentation alpha mattes). Auto-selects HW encoder (`nvenc`/`qsv`/`amf`/`videotoolbox`) or `libx264` CPU fallback. Supports `draft` (540p) and `final` (1080p) modes | `render_video(project, profile, on_progress) -> RenderArtifact` |
| 10 | **Visual QA Engine** (`qa/`) | Extracts stills at key timestamps (hook, cuts, graphic entries, end). Runs zero-token checks (black/frozen frames, text/face bbox overlap, safe-zone clipping, WCAG contrast, LUFS peak). Generates resized contact sheet/stills for multimodal LLM review | `inspect_timeline(project, timestamps) -> QAReport` |
| 11 | **Style & Template System** (`styles/`) | Stores 9 original style definitions (`style.json` + OFL font tokens + optional Tier 2 HTML templates) and creator-style profiles extracted from reference clips | `list_styles()` · `apply_style(tl, style_id, overrides)` · `analyze_reference(paths) -> StyleProfile` |
| 12 | **Memory & Revision History** (`history/`) | Append-only revision history (`history/rev_NNNN.json` + `HEAD`) for single-step `undo`/`redo`/named checkpoints. Persistent `memory.json` (global user taste) and `brief.json` (project intent) | `commit(project, summary, tl)` · `undo(project)` · `redo(project)` · `get_memory()` |
| 13 | **Antigravity Plugin & Install** (`plugin/` + `cli/`) | Bundles `plugin.json`, `mcp_config.json`, `hooks.json`, `rules/AGENTS.md`, skills, optional MCP App UI, plus `klippo doctor --json` and `klippo setup-ffmpeg` / `setup-motion` | `agy plugin install` · `klippo doctor` · `klippo setup-*` |

---

## 4. Google Antigravity Native Integration

Based on official Google Antigravity documentation (`https://antigravity.google/docs/mcp/`, `/docs/plugins/`, `/docs/skills/`, `/docs/hooks/`, `/docs/mcp-apps/`):

### 4.1 Plugin Directory Layout

```text
plugins/klippo/
├── plugin.json                    # Required plugin manifest
├── mcp_config.json                # Registers local stdio MCP server
├── hooks.json                     # Placed at plugin ROOT (required for native plugins)
├── rules/
│   └── AGENTS.md                  # Always-on editing invariants (token discipline, QA before export)
└── skills/
    ├── klippo-edit/SKILL.md       # General editing workflow skill
    ├── klippo-clone-style/SKILL.md
    ├── klippo-depth-card/SKILL.md
    ├── klippo-prism-loop/SKILL.md
    ├── klippo-impact-slab/SKILL.md
    ├── klippo-gilded-talk/SKILL.md
    ├── klippo-paper-board/SKILL.md
    ├── klippo-zine-frame/SKILL.md
    ├── klippo-stage-type/SKILL.md
    ├── klippo-velvet-stage/SKILL.md
    └── klippo-editorial-cutout/SKILL.md
```

### 4.2 Transport & `mcp_config.json`

- **Default Transport:** **stdio** (local machine execution — media stays on disk, zero open network ports, automatic lifecycle).
- **Optional Future Transport:** **Streamable HTTP** (`url` / `serverUrl` pointing at `/mcp`; legacy HTTP+SSE is **not** supported by Antigravity) for users running a dedicated GPU render box on a LAN.
- **Timeouts:** Antigravity defaults to **180 s per tool call** and **300 s to connect**. Klippo configures `timeoutSeconds: 300` *and* makes long operations (`transcribe`, `render`, `segment`, `analyze_reference`) **asynchronous job-based** so they return quickly with a `job_id` and never hit tool-call timeouts.

```json
{
  "mcpServers": {
    "klippo": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/LavSarkari/Klippo.git",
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
*(Note: `${PLUGIN_ROOT}/..` is avoided because `agy plugin install` may copy only the `plugins/klippo/` subdirectory. Verify live plugin loading locally with `agy plugin validate --strict`.)*

### 4.3 Hooks (`hooks.json` at plugin root)

- `SessionStart` / optional `PreToolUse` / `PostToolUse`:
  - **Important:** Hooks are UX/audit helpers only — **not a security boundary** (standalone MCP clients bypass them). All path sandboxing and validation are enforced inside the Python MCP server itself.
  - Record tool audit trail in `<project>/.klippo/audit.log` without blocking interactive editing.

### 4.4 Rules (`rules/AGENTS.md`)

- Always inspect `klippo_project_status` / `timeline.json` before follow-up edits (never edit from stale context).
- Prefer text transcripts and QA contact sheets over asking for raw video frames.
- Run `klippo_qa_inspect` before reporting a final render as complete.
- Never overwrite raw source footage in `media/` — all edits are non-destructive timeline operations.

### 4.5 Optional MCP App UI (`aux_pane`)

For **Antigravity App** users (gracefully omitted on Antigravity CLI/IDE where plain-text tool output is used):
- Single-file HTML bundle `ui://klippo/studio.html` (`< 10 MiB` host limit, default-deny CSP, no persistent browser storage — persists eagerly via `tools/call`).
- Declared with `_meta["com.google.antigravity/ui"].entrypoints: [{ "type": "aux_pane", "title": "Klippo Studio", "tabKey": "resourceUri" }]`.
- Displays compact track overview, transcript with clickable word-cut toggle, rendered QA thumbnail scrubber, and Undo/Redo buttons.

### 4.6 Installation & Update Experience

1. **Prerequisites:** Python 3.11+ (managed automatically by `uv`) and FFmpeg (`klippo setup-ffmpeg` downloads SHA-256-verified static build if missing).
2. **One-command install into Antigravity:**
   ```bash
   agy plugin install https://github.com/LavSarkari/Klippo
   ```
   *(Or for local clone: `agy plugin install ./plugins/klippo` — and validate with `agy plugin validate ./plugins/klippo --strict`.)*
3. **Standalone stdio fallback (CLI/IDE/other hosts):**
   ```bash
   agy mcp add klippo -- uvx klippo-mcp
   ```
4. **Update:** `agy plugin install` / `uv tool upgrade klippo` + restart MCP server via `Plugins > Installed > Klippo > Restart` (or `/mcp` in CLI).
5. **Diagnostics:** Run `klippo doctor --json` to verify Python, FFmpeg version & encoders, RAM, disk space, optional Whisper/MediaPipe/Chromium readiness.

---

## 5. Hardware Profiles & Resource Management

| Profile | Target Machine | ASR Model | Rendering Tier | Segmentation | Chromium Workers | Encoder |
|---|---|---|---|---|---|---|
| **Low-Spec (Minimum)** | Win 10/11 or Linux, **8 GB RAM**, CPU-only | `faster-whisper` `base` (`int8`) | Tier 1 (FFmpeg-only) or Tier 2 sequential | Optional low-res (256×256) or disabled (foreground fallback) | 1 worker (`--no-browser-gpu`) | `libx264` (`veryfast`, CRF 22) |
| **Recommended** | Win 10/11 or Linux, **16 GB RAM**, CPU or entry GPU | `faster-whisper` `small` (`int8`) | Tier 1 + Tier 2 HTML motion | MediaPipe Selfie/Multiclass enabled | 1–2 workers | HW auto (`nvenc`/`qsv`/`amf`) or `libx264` |
| **Creator GPU** | 16–32+ GB RAM, NVIDIA CUDA GPU | `faster-whisper` `large-v3-turbo` (`float16`) | Tier 1 + Tier 2 + cached mattes | MediaPipe GPU / high-refinement | 2–3 workers | `h264_nvenc` / `hevc_nvenc` |

**Memory Discipline Rules:**
- Never keep Whisper, MediaPipe, and Chromium loaded simultaneously on ≤8 GB RAM systems: unload each stage explicitly (`gc.collect()`, subprocess worker teardown) before starting the next stage.
- Stream FFmpeg encoding from disk/pipes rather than buffering full uncompressed 1080p frame arrays in RAM.
- Write all intermediate outputs into `<project>/.cache/` with automatic cleanup on failure (no orphaned partial MP4s).

---

## 6. Security & Safety Boundaries

- **No arbitrary command execution:** Never expose a raw `execute_ffmpeg` tool. All FFmpeg arguments are constructed programmatically from validated Pydantic schemas.
- **Path sandboxing:** Restrict writes strictly to the active project directory and explicit export destination (verified via `Path.resolve()` against traversal `..`).
- **Network-blocked Chromium:** Headless Chromium renders local HTML templates with external network requests aborted by default, preventing malicious template assets or tracking beacons.
- **Untrusted project safety:** Opening a shared `timeline.json` can never execute shell commands, load arbitrary Python modules, or trust external filesystem roots.

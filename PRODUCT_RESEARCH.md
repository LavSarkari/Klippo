# Klippo — Product Research: OrionEdits (Publicly Observable Capabilities)

> **Scope & Compliance Notice:** This document analyzes **only publicly accessible pages and documentation** for OrionEdits (`orionedits.com`). No private APIs were accessed, no authentication was bypassed, no proprietary binaries were downloaded or decompiled, and no proprietary code or assets were copied. Every claim is tagged as either **Documented** (explicitly stated in OrionEdits' public pages) or **Inferred / Assumption** (reasonable architectural hypothesis based on public clues, not confirmed).

---

## 1. Sources Studied

| Source | URL | Status |
|---|---|---|
| Product landing page | https://orionedits.com/ | Verified via browse |
| Main documentation / install | https://orionedits.com/docs/ | Verified via browse |
| Tutorial 1: Desktop editor | https://orionedits.com/docs/tutorial/editor/ | Verified via browse |
| Tutorial 2: MCP in AI apps | https://orionedits.com/docs/tutorial/mcp/ | Verified via browse |
| Antigravity landing page | https://orionedits.com/antigravity-video-editor/ | Verified via browse |
| Creator style cloning page | https://orionedits.com/clone-editing-style/ | Verified via browse |
| Style: Layercut | https://orionedits.com/layercut/ | Verified via browse |
| Style: Vox Collage | https://orionedits.com/vox-collage/ | Verified via browse |
| Style: Retro | https://orionedits.com/retro/ | Verified via browse |
| Style: Explainer | https://orionedits.com/explainer/ | Verified via browse |
| Style: Billboard | https://orionedits.com/billboard/ | Verified via browse |
| Style: Wine | https://orionedits.com/wine/ | Verified via browse |
| Style: Spiral | https://orionedits.com/spiral/ | Verified via search snippet |
| Style: Eclipse | https://orionedits.com/eclipse/ | Verified via search snippet |
| Style: Aurora | https://orionedits.com/aurora/ | Verified via search snippet |
| Install prompt endpoint | https://orionedits.com/mcp/ | **Not accessible via browse tool** (see Unknowns) |

*Note: All public pages were fetched on December 27, 2026.*

---

## 2. Executive Summary of OrionEdits

OrionEdits positions itself as a **local-first AI video editing MCP and optional desktop editor** that turns raw talking-head clips (or, for Vox Collage, a topic/script) into finished short-form videos (Reels, YouTube Shorts, TikTok) directly inside an existing AI coding/agent host: **Claude Code, Claude Desktop, OpenAI Codex, OpenCode, and Google Antigravity**.

Key product pillars (**Documented**):
1. **Zero AI credits sold:** The user's existing AI host/plan handles reasoning and creative decisions; OrionEdits executes heavy media work locally on the user's computer.
2. **Token efficiency:** Instead of having the LLM watch video frames or write brittle FFmpeg commands by trial and error, the agent reads a text transcript, issues structured tool calls, and inspects only a few rendered QA still frames.
3. **Five-layer editing model:** Every short combines five layers — **Cut**, **Type**, **Motion**, **Sound**, and **Camera** — each handled by a dedicated conceptual "specialist" sharing one timeline and one brief.
4. **Nine turnkey style recipes ("skills"):** Pre-built visual recipes invoked as slash commands (e.g., `/orionedits-layercut`) or plain language.
5. **Creator-style cloning:** Studies ~5 public reels from a creator to extract pacing, caption style, motion motifs, color look, and audio bed habits, then applies those patterns to the user's own footage.
6. **Three interaction modes:** Published **Prompts** library (235 remixable prompts advertised), natural-language **Chat**, and **Code** (printing/applying the timeline as a TSX-like declarative source file).
7. **Commercial pricing:** One-time Lifetime license (\$99 list; tiered launch pricing starting at \$29, regional launch pricing noted for India/Pakistan/Nepal/Bangladesh), or \$29/mo / \$99/yr subscriptions, authenticated via Google OAuth. No refunds on Lifetime.

---

## 3. Detailed Capability Analysis

### 3.1 MCP Tool Architecture

- **Documented:**
  - Runs as a local background MCP process started by the AI host when needed; no separate desktop app window is required.
  - Supports **Claude Code**, **Claude Desktop**, **Codex (ChatGPT desktop/CLI/IDE)**, **OpenCode**, and **Google Antigravity** (IDE and `agy` CLI).
  - Does **not** work in cloud/web agent sessions (`claude.ai/code`, Codex cloud, chatgpt.com) because media resides on the local filesystem.
  - Installer registers the MCP server automatically across detected AI hosts (for Antigravity, uninstall docs explicitly reference `agy mcp remove orionedits`).
  - Manual macOS/Windows commands show binary launchers (`orionedits-mcp` / `orionedits-mcp.cmd`) and a `--setup-mcp` flag on the main executable.
  - Auth uses a `sign_in` MCP tool that opens the browser to verify Google account ownership of an OrionEdits license.
  - Requires a **multimodal** model in the host app because visual QA returns rendered still images to the model.
- **Inferred / Assumption (Not Confirmed):**
  - The local MCP almost certainly uses **stdio transport**, given the launch pattern `claude mcp add orionedits -s user -- "<path>/orionedits-mcp"` and background-per-session lifecycle.
  - Exact internal MCP tool names and schemas beyond `sign_in` are **not publicly documented** because `https://orionedits.com/mcp/` could not be retrieved.

### 3.2 Editing Workflow & Three Ways to Brief

- **Documented:**
  - Standard workflow: (1) create project & import raw clip, (2) transcribe speech locally ("Reading your words"), (3) cut pauses, filler words, and retakes (keeping the best take), (4) optionally confirm key decisions with the user (e.g., whether to cut pauses first, which giant words to put behind the head, or approve a storyboard table before asset generation), (5) build motion graphics, captions, camera moves, SFX, and ducked music, (6) inspect QA still frames for face occlusion, text overlap, and safe-zone compliance, (7) export MP4 (default output folder: `Movies/OrionEdits` on macOS, `Videos\OrionEdits` on Windows).
  - **Mode 1 — Prompts ("Remix"):** 235 published motion-graphics prompts with preview videos that can be inserted on, at, or after a clip.
  - **Mode 2 — Chat ("Describe"):** Conversational editing; attaches selected timeline clip to next message; supports iterative tweaks in the same chat because project state persists.
  - **Mode 3 — Code:** Landing page illustrates CLI-like timeline-as-code round-tripping:
    ```text
    $ eli source print > timeline.tsx
    <Track name="Captions">
      <Caption at={2.4} style="bold" />
    </Track>
    $ eli source apply --file timeline.tsx
    changed 3, added 1, removed 0
    ```
    Applied atomically as a single undo step after validation.
- **Inferred / Assumption:**
  - The `eli` command shown on the landing page suggests an internal CLI/engine (possibly named "Eli" or an earlier working name) that compiles declarative JSX/TSX-like timeline representations into project mutations. This is an **assumption** based solely on the landing page snippet.

### 3.3 Timeline Management, Undo/Redo, and Editing Memory

- **Documented:**
  - Real multi-track timeline visible in the optional desktop app with tracks such as `Captions`, `Graphics`, `Video`, and `Music`.
  - Editing tools in the desktop UI: split, trim, duplicate, delete, markers, zoom, and export (`Cmd+E` / `Ctrl+E`).
  - Transcript-based editing: click a word to seek; Shift-click/drag words and press Delete to cut video; one-click buttons to remove all pauses, fillers, or retakes.
  - **Undo/Redo:** "Every change is one undo step you can take back" (`Cmd+Z` / `Ctrl+Z`, or ask the agent to "undo that"). Code applies are batched as one undo step.
  - **Editing Memory ("Your taste"):** "Saves your taste and follows it on every edit." Persistent creator styles can also be reused across videos in one line.
- **Inferred / Assumption:**
  - Project persistence likely uses a local structured file (JSON/SQLite) with an event/command stack or snapshot stack for single-step undo/redo. Format is **unknown**.

### 3.4 Video Processing & Subject Cut-out

- **Documented:**
  - Imports MP4, MOV, audio, and image files.
  - Output formats: `9:16` (1080×1920, default for Reels/Shorts/TikTok), `1:1` (default for Explainer and Retro), and `16:9` (1920×1080, supported by Layercut and Vox Collage).
  - Frame rates observed in docs: `30 fps` (Wine), `16 fps` stylized film cadence (Retro).
  - **Person/background cut-out (matting/segmentation):** Separates the speaker from the background so giant words, glass cards, charts, or studio backdrops sit *behind* the speaker's head.
  - **CRITICAL Platform Limitation (Documented):** Across Layercut, Billboard, and Wine FAQ pages, OrionEdits explicitly states that the **subject cut-out currently requires macOS** (likely Apple Vision/CoreML person segmentation — **inferred**). On Windows, Layercut still renders cuts, captions, plates, scenes, camera moves, and sound, but places graphics *in front* of the speaker instead of behind. Faceless/card-based styles (Explainer, Retro default, Vox Collage) work on both macOS and Windows.
  - **Camera motion:** Opening zoom-out, punch-ins on key words, head-locked camera framing (Billboard), shakes on cuts/impact words, push/zoom/whip transitions (Retro), rack focus/zoom-through/glitch transitions (Wine), and vertical/smooth board glides (Explainer).
  - **Color grading / looks:** Effects panel with blur, grain, vignette, soft glow, and color looks (B&W, vintage, warm), plus style-specific grades (e.g., wine-velvet grade with light wrap and rim).

### 3.5 Motion Graphics & Typography

- **Documented:**
  - **Typography:** Giant word-behind-head typography, serif italic accents (e.g., Layercut), thin sliding words + outlined hero words (Billboard), chunky vintage condensed poster type with 3D shadow (Retro), editorial serif (`The Seasons` if active in Adobe Fonts, fallback to `Gloock` in Vox Collage), `Helvetica Neue` on macOS with `Inter` fallback on Windows (Billboard).
  - **Captions:** Word-by-word karaoke/pop captions, 30+ styles advertised (e.g., Classic, Cyan Slide, Italic Red, gold karaoke, peach active-word highlight), kept off the speaker's face and inside safe zones.
  - **Motion graphics primitives:** Glass plates, notifications, typing search bar, animated charts/trend lines, radar, rotating globe, glowing waves, dashboards, step lists, checklists with animated strike/tick, chat/reply cards, phone mockups with speaker avatar, rolling counters, flying calendar pages, vintage map arcs/pins/trains, hand-drawn circles/underlines/arrows/highlighters, pie charts, newspaper stamp slams.
- **Inferred / Assumption:**
  - The rich CSS/glassmorphism/SVG/3D-perspective aesthetic (`glass plates`, `frosted cards`, `turning globe`, `typing search bar`, `Inter`/`Gloock` webfonts) strongly suggests an **HTML/CSS/SVG/Canvas headless-browser or React/WebGL rendering engine** paired with FFmpeg encoding — similar in concept to Remotion or HyperFrames. However, OrionEdits' actual rendering engine is **not publicly disclosed**.

### 3.6 Audio Processing

- **Documented:**
  - Local speech-to-text transcription ("downloads its speech model once").
  - Pause, filler-word, and retake detection from the transcript.
  - Pitch-preserved slight speed-up for whole phrases (Billboard).
  - Music library filtered by mood (Chill, Engaging, Inspirational, Hard, Calm Acoustic).
  - Automatic **music ducking** under speech (e.g., example reports music placed "12 dB under the voice").
  - Sound effects (whooshes, pops, hits) synced to visual pop-ins, scene transitions, and beats.
  - Loudness normalization target explicitly stated on Wine page: **`-14 LUFS`** (standard social/streaming target).

### 3.7 Frame Inspection / Self-Checking Visual QA

- **Documented:**
  - Across main page, Tutorial 2, Layercut, Billboard, Wine, Retro, Explainer, and Vox Collage docs, OrionEdits repeatedly emphasizes that the agent **renders and inspects still frames** before completing an export.
  - Specific QA checks documented:
    - Text/graphics covering the speaker's face.
    - Text colliding with other text ("text on text").
    - Elements outside platform safe areas.
    - Hair halo artifacts after background cut-out (Wine).
    - Cut-off words or occluded collage pieces before export (Vox Collage pauses to let the user approve stills).

### 3.8 The Nine Publicly Documented Editing Styles

| # | Style | Slash Command | Input | Default Aspect / Length | Visual Identity (Documented) | Windows Cut-out Parity? |
|---|---|---|---|---|---|---|
| 1 | **Layercut** | `/orionedits-layercut` | Talking-head clip | 9:16 or 16:9 · 15–30 s | Word behind head, serif italic caption accent, glass plates/notifications/typing search bar, charts/radar/globe behind speaker, dashboard/3D scenes between lines. Silver (default), gold, blue. | Partial (graphics move in front without cut-out) |
| 2 | **Spiral** | `/orionedits-spiral` | Talking-head clip | 9:16 · ~10 s | Violet glass ribbon behind speaker, frosted cards behind head, glass scenes between lines. Marketing/personal brand focus. | Partial (inferred; uses behind-head cut-out) |
| 3 | **Eclipse** | `/orionedits-eclipse` | Talking-head clip | 9:16 · ~10 s | Continuous uncut clip; giant cobalt blue words slam behind head; word-by-word pop captions. Podcasts/hooks/hot takes. | Partial (inferred; uses behind-head cut-out) |
| 4 | **Aurora** | `/orionedits-aurora` | Talking-head clip | 9:16 · short-form | Warm gold word behind head on every thought, gold karaoke captions, pull quotes, cutaway scenes. Teaching/interviews. | Partial (inferred; uses behind-head cut-out) |
| 5 | **Explainer** | `/orionedits-explainer` | Clip, VO, or script | 1:1 (default) or 9:16 · any length | Cream paper board, tilted footage cards, big word-by-word type with coral italic accents, hand-drawn circles/underlines/arrows/highlighters, gliding camera. Multi-voice side-by-side cards. | **Yes** (faceless default needs no cut-out) |
| 6 | **Retro** | `/orionedits-retro` | Clip or VO | 1:1 (default) or 9:16 · 1–3 s/scene | 1980s poster collage, chunky vintage headlines with 3D shadow, stripes/checks/sunbursts/paper backdrops, deep retro palette (no neon/purple), moving grain, 16 fps cadence. Optional speaker mode. | **Yes** (faceless default needs no cut-out) |
| 7 | **Billboard** | `/orionedits-billboard` | Raw uncut clip | 9:16 · ~10 s | Uncut whole phrases slightly sped up (pitch kept), neon lemon giant word behind head (or gold/red/blue gradient), thin sliding words + outlined hero word in front, head-locked camera, checklists, chat/reply cards, phone mockup, whip cuts. Podcast or real estate modes. | Partial (cut-out tested on Mac; Inter font fallback on Windows) |
| 8 | **Wine** | `/orionedits-wine` | Talking-head clip | 9:16 · ~9 s (or full clip) | Wine-red studio background replacement, frosted glass phone card behind head, red/gold trend line, gold orb fanning glass cards, heavy closing word, peach/gold karaoke captions & pills, rack focus/zoom-through/glitch, `-14 LUFS`. | Partial (cut-out not confirmed on Windows) |
| 9 | **Vox Collage** | `/orionedits-vox-collage` | Topic or script (no camera) | 9:16 & 16:9 · 30–45 s (8–12 scenes) | 1960s magazine cut-outs with torn white borders on paper, powder-blue sky, single blue accent word, rising world skylines, dashed-arc maps/pins/trains, ruler charts, newspaper stamp slam, dusk/dawn twist. Sources extra cut-outs via user's free Gemini account. | **Yes** (no cut-out needed) |

### 3.9 Creator-Style Replication ("Clone Your Influencer")

- **Documented:**
  - User supplies a creator's public Instagram/YouTube profile or ~5 recent reels.
  - OrionEdits analyzes five dimensions:
    1. **Cut:** cuts per minute, average shot duration, pause removal behavior.
    2. **Caption:** words per group, casing, highlight/box styling.
    3. **Motion:** visual motifs (e.g., code windows, labels, cut-out images).
    4. **Look:** contrast, palette, accent color.
    5. **Sound:** music bed presence/continuity.
  - Explicitly states it copies *editing grammar*, never the creator's footage, voice, or face.
  - Saves the learned style profile for one-line reuse on future edits.
- **Inferred / Assumption:**
  - Public reel fetching likely relies on a downloader tool or browser automation (e.g., `yt-dlp`), followed by shot detection, transcription, and multimodal frame sampling. Exact ingestion mechanism is **unknown**.

### 3.10 Installation, Distribution, and Licensing Constraints

- **Documented:**
  - Installer commands: `curl -fsSL https://orionedits.com/install-mcp.sh | bash` (macOS) and `irm https://orionedits.com/install-mcp.ps1 | iex` (Windows).
  - Bundle size: **~320 MB** downloaded into user directory (no admin rights required).
  - macOS 12+ (Apple Silicon or Intel); Windows 10/11 (64-bit). **No Linux support advertised.**
  - Windows installer is not yet code-signed, triggering Smart App Control warnings.
  - Closed-source commercial license requiring Google account login and paid Lifetime/subscription entitlement.

---

## 4. Documented Weaknesses & Opportunities for Klippo

These publicly documented limitations create clear differentiation opportunities for **Klippo**:

1. **No Linux support:** OrionEdits supports macOS and Windows only. Klippo will treat **Linux and Windows 10/11** as first-class targets (plus macOS compatibility).
2. **Behind-head cut-out broken/unconfirmed on Windows:** OrionEdits admits subject cut-out works reliably only on macOS. Klippo will use **cross-platform local segmentation** (`MediaPipe` / ONNX models with Apache-2.0 licensing) on CPU and optional GPU on both Linux and Windows.
3. **Closed-source + account gate + non-refundable pricing:** Klippo is genuinely open-source, requires no account/login, no remote entitlement checks, and no telemetry.
4. **No native scriptable/extensible style schema:** Klippo will ship open, versioned JSON/template style definitions so the community can share styles freely.
5. **Vox Collage relies on manual/browser Gemini image generation:** Klippo will support procedural SVG/canvas cut-outs out-of-the-box with optional pluggable image providers (local or user-configured API), never forcing browser automation against a third-party web app.
6. **No built-in speech synthesis for faceless scripts:** OrionEdits notes Vox Collage cannot voice scripts natively. Klippo can optionally support local open-source TTS adapters (e.g., Piper, Kokoro — license verified before bundling).

---

## 5. Unknowns (Explicitly Not Invented)

- Exact MCP tool names, parameter schemas, and resource definitions returned by OrionEdits' server (since `https://orionedits.com/mcp/` was inaccessible to our browse tool and no binary was inspected).
- Internal programming language, rendering backend, and project file format used by OrionEdits (only the `eli` CLI snippet is public).
- Exact ASR model name and weights bundled in OrionEdits' 320 MB download.
- How OrionEdits fetches Instagram/YouTube reels for "Clone your influencer" (rate limits, TOS compliance, fallback when scraping fails).
- Exact mechanism for saving/loading "Your taste" editing memory across chats.
- Complete list of all 30+ caption styles and 235 published motion-graphics prompts.

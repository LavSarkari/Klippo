# Klippo — Local Compute Budget & Structured Execution Contract

Klippo consumes the **user's own CPU/GPU/RAM** rather than a cloud server. This document defines the guardrails that keep local execution predictable, fast, and safe across **8 GB RAM laptops** through **GPU workstations**.

---

## 1. Core Rule: Sequential Stage Execution

Heavy runtimes are **never** held in RAM simultaneously:

```text
Stage 1: Probe & Audio Extract (FFmpeg CLI)          → exits immediately
Stage 2: Transcribe (faster-whisper int8)            → persists JSON → unloads model + gc.collect()
Stage 3: VAD / Silence Plan (Silero ONNX / FFmpeg)   → persists spans → unloads
Stage 4: Subject Segmentation (MediaPipe, opt-in)    → writes matte MKV → unloads
Stage 5: Motion Graphics (Chromium, opt-in, 1 wk)    → writes PNG/WebM → closes browser
Stage 6: Final Render & Audio Master (FFmpeg CLI)    → streams to disk → exits
Stage 7: Visual QA (FFmpeg stills + Pillow checks)   → returns small 540px stills
```

Every stage reads/writes plain project files (`timeline.json`, `transcripts/<asset_id>.json`, `.cache/mattes/`, `.cache/jobs/`) so crashes or `stdio` restarts resume cleanly without recomputing completed stages.

---

## 2. Hardware Profiles (`klippo_system_doctor`)

| Profile | Detection Threshold | Whisper Model | Chromium Workers | Segmentation | Video Encoder | Loudnorm Mode |
|---|---|---|---|---|---|---|
| **`low_spec`** | `< 12 GB RAM` or CPU-only | `base` (`int8`) | `1` (`--no-browser-gpu`) | Disabled or 256×256 opt-in | `libx264` (`veryfast` draft / `medium` final) | Skip/1-pass draft, 2-pass final |
| **`recommended`** | `≥ 12 GB RAM` CPU / iGPU | `small` (`int8`) | `1–2` (`--no-browser-gpu` if no GPU) | MediaPipe CPU | HW auto (`qsv`/`amf`/`vaapi`) or `libx264` | 1-pass draft, 2-pass final |
| **`creator_gpu`** | `≥ 16 GB RAM` + CUDA/NVENC | `large-v3-turbo` (`float16` if CUDA, else `small`) | `2–3` | MediaPipe enabled | `h264_nvenc` / `libx264` | 1-pass draft, 2-pass final |

---

## 3. Graceful Degradation Rules (Never Crash on Missing Extras)

| Missing Optional Component | Fallback Behavior | User-Visible Warning |
|---|---|---|
| `[asr]` (`faster-whisper` not installed) | Manual captions & `cut_ranges` remain fully usable | Clear `DEPENDENCY_MISSING` hint: `uv pip install klippo[asr]` |
| `[vad]` (`silero-vad` not installed) | Automatic FFmpeg `silencedetect` filter | `Silero VAD unavailable; using FFmpeg silencedetect fallback.` |
| `[intel]` (`scenedetect` not installed) | FFmpeg scene filter fallback | `PySceneDetect unavailable; using FFmpeg scene fallback.` |
| `[motion]` (`playwright` / Chromium missing) | Tier 1 FFmpeg-only rendering | `Tier 2 motion unavailable; rendering Tier 1 FFmpeg layout.` |
| `[depth]` (`mediapipe` or local `.tflite`/`.task` model missing) | Graphics composite in front of speaker (`mediapipe==1.5.0` removed legacy `mp.solutions`; `depth.py` uses `mediapipe.tasks` ImageSegmenter and `depth_available()` reports `ready: false` until a local model is provided in `~/.klippo/models/` or `KLIPPO_SEGMENTER_MODEL`) | `Segmentation unavailable; placing hero graphics in foreground.` |
| FFmpeg lacks `libass` | Safe `drawtext` caption burn-in | `libass unavailable; falling back to drawtext captions.` |
| No audio stream on source clip | Skips `loudnorm` cleanly | None (normal) |

*All optional extras are bundled under `klippo[all]` (`asr`, `motion`, `depth`, `intel`, `vad`).*

---

## 4. Token Budget Discipline (For the User's AI Agent Plan)

- **Transcripts:** Paginated (`offset_word`, `limit_words=300`) compact text with stable word IDs (`w_0001`), never dumping full raw JSON into chat.
- **Timeline reads:** `include_clips=False` summary mode available so huge timelines don't eat context or exceed Antigravity's **1 MiB** `CallToolResult` cap.
- **Visual QA:** Maximum **4–6 resized stills (`540 px` wide)** plus `qa/contact_sheet.png` returned per inspection; zero-token programmatic checks (`av_duration_drift`, `audio_lufs`, `safe_zone_margins`, black frames) run first.
- **No raw video sent to the LLM.**

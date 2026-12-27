# Klippo — Open-Source License Audit

> **Legal Disclaimer:** This is a technical engineering audit, not formal legal advice. Before commercial redistribution, have qualified legal counsel verify final dependency trees, bundled weights, and font notices.

---

## 1. Recommended License for Klippo

**Recommended:** **Apache-2.0** (matching Google Antigravity ecosystem norms, `HyperFrames`, `Kinocut`, `OpenTimelineIO`, and `MediaPipe`). It is permissive, explicitly grants patent rights, allows commercial use and modification, and requires preservation of copyright/NOTICE files.

---

## 2. Dependency & Model-Weight License Audit

| Component | Source / URL | License | Commercial Use? | Safe to Bundle? | Obligations / Restrictions / Warnings |
|---|---|---|---|---|---|
| **Klippo Core (proposed)** | `LavSarkari/Klippo` | Apache-2.0 | Yes | Yes | Retain `LICENSE` and `NOTICE`. |
| **MCP Python SDK (`mcp`)** | https://github.com/modelcontextprotocol/python-sdk | MIT | Yes | Yes | Preserve copyright notice. |
| **Pydantic v2** | https://github.com/pydantic/pydantic | MIT | Yes | Yes | Preserve copyright notice. |
| **NumPy** | https://github.com/numpy/numpy | BSD-3-Clause | Yes | Yes | Preserve notice; no endorsement using authors' names. |
| **Pillow** | https://github.com/python-pillow/Pillow | HPND (MIT-CMU-like) | Yes | Yes | Preserve notice. |
| **FFmpeg (core)** | https://github.com/FFmpeg/FFmpeg | LGPL-2.1+ | Yes | **Careful** | Dynamic linking / separate subprocess invocation required if distributing LGPL build. Verify build flags (`--enable-gpl` absent). |
| **FFmpeg (`libx264` / `libx265` GPL builds)** | https://www.gyan.dev/ffmpeg/builds/ · BtbN/FFmpeg-Builds | **GPL-2.0+ / GPL-3.0** | Yes (under GPL terms) | **Do NOT bundle directly** in Apache-2.0 wheel | **Critical:** Statically linking/bundling GPL FFmpeg triggers GPL obligations (source offer, GPL compatibility). **Mitigation:** Fetch FFmpeg on the user's machine via `klippo setup-ffmpeg` or use system FFmpeg (`winget`/`apt`/`brew`), exactly like `kurgu`. Document patent considerations for H.264/HEVC encoding. |
| **faster-whisper** | https://github.com/SYSTRAN/faster-whisper | MIT | Yes | Yes (code) | Preserve MIT notice. Weights downloaded lazily at runtime. |
| **OpenAI Whisper weights** | https://github.com/openai/whisper | MIT | Yes | Lazy download | Verify specific fine-tuned Hugging Face model cards if swapping checkpoints (not all community checkpoints are MIT). |
| **CTranslate2** | https://github.com/OpenNMT/CTranslate2 | MIT | Yes | Yes | Verify CUDA runtime redistribution terms if bundling GPU libs; prefer user-installed CUDA/CPU wheel. |
| **Silero VAD (code + weights)** | https://github.com/snakers4/silero-vad | MIT | Yes | Yes | Both code and pretrained weights are MIT-licensed with no keys/telemetry. |
| **PySceneDetect** | https://github.com/Breakthrough/PySceneDetect | BSD-3-Clause | Yes | Yes | Preserve copyright notice. |
| **OpenCV (`opencv-python-headless`)** | https://github.com/opencv/opencv-python | Apache-2.0 (OpenCV) / verify bundled Qt/FFmpeg codecs | Yes | Yes (headless) | Prefer `opencv-python-headless` to avoid Qt/GUI GPL/LGPL footprint. |
| **MediaPipe** | https://github.com/google-ai-edge/mediapipe | Apache-2.0 (root) | Yes (code) | Lazy download only | Open issues `#6434`, `#6438`, `#6446` note incomplete third-party notices in native packages and unconfirmed `.task` bundle redistribution/training provenance. Keep as lazy runtime download; never bundle `.task` weights in Klippo wheels. |
| **ONNX Runtime** | https://github.com/microsoft/onnxruntime | MIT | Yes | Yes | Preserve MIT notice. |
| **Playwright / Chromium** | https://github.com/microsoft/playwright | Apache-2.0 (Playwright) · BSD-3 (Chromium) | Yes | Lazy download | Do not bundle Chromium inside the Python package; let users opt in via `klippo setup-motion` (`playwright install chromium-headless-shell`) or detect system Chrome/Edge. |
| **HyperFrames (pattern reference)** | https://github.com/heygen-com/hyperframes | Apache-2.0 (root) | Yes (code) | **Do NOT bundle assets** | GitHub issue #10033 documents bundled fallback SFX under **Pixabay Content License** (not CC0/CC-BY), plus `CREDITS.md` flags assets with unconfirmed origin and vendored GSAP (`GSAP-NOTICE.txt`). Never vendor HyperFrames' asset/SFX packs. |
| **OpenTimelineIO** | https://github.com/AcademySoftwareFoundation/OpenTimelineIO | Apache-2.0 | Yes | Yes (optional) | Preserve Apache-2.0 notice. |
| **auto-editor** | https://github.com/WyattBlue/auto-editor | Unlicense (public domain) | Yes | Optional | Author's separate proprietary website assets are NOT Unlicense. |
| **yt-dlp (optional URL ingest)** | https://github.com/yt-dlp/yt-dlp | Unlicense | Yes | **Optional only** | Users are responsible for platform Terms of Service and copyright when analyzing creator reels. Do not enable by default. |
| **WhisperX** | https://github.com/m-bain/whisperX | BSD-2-Clause | Conditional | **Do NOT bundle by default** | **Model-weight trap:** GitHub issue #962 confirms `fr`, `de`, `es`, `it` default alignment models (`VOXPOPULI_ASR_BASE_10K_*`) are **CC-BY-NC 4.0**; only English (`WAV2VEC2_ASR_BASE_960H`) is MIT. Optional `pyannote` diarization requires Hugging Face token & accepting model terms. |
| **Robust Video Matting (RVM)** | https://github.com/PeterL1n/RobustVideoMatting | **GPL-3.0** + `VideoMatte240K` non-commercial training data | **No** (for unrestricted commercial use) | **REJECTED** | Cannot be safely bundled into an Apache-2.0 commercially usable project. |
| **Remotion** | https://github.com/remotion-dev/remotion | **Source-available / Custom Commercial** | Restricted (free only for individuals/non-profits/≤3-person companies) | **REJECTED** | Not OSI open-source; requires paid Company License + usage telemetry for larger for-profit teams. |
| **ProPainter (ICCV 2023 weights)** | NTU S-Lab License | **Non-commercial** | **No** | **REJECTED** | Explicitly non-commercial weights. |
| **AudioCraft / MusicGen weights** | Meta | Code: MIT · Weights: **CC-BY-NC 4.0** | **No** | **REJECTED** | Pretrained weights are primarily non-commercial research-only. |
| **Kurgu (`leodavincs/kurgu`)** | https://github.com/leodavincs/kurgu | **MIT** (`Copyright (c) 2026 leodavincs`) | Yes | Yes (with MIT notice) | Verified directly via GitHub `LICENSE`. Safe architectural/code reference if MIT notice is preserved. |
| **OpenChatCut (`0xsline/OpenChatCut`)** | https://github.com/0xsline/OpenChatCut | **AGPL-3.0** | Copyleft restricted | **REJECTED — Do NOT copy code** | Root `LICENSE` is GNU AGPL-3.0 (strong network copyleft), plus it depends on Remotion (commercial restriction). |

---

## 3. Fonts & Media Assets Rules

1. **Fonts:** Never bundle proprietary fonts (`Helvetica Neue`, `The Seasons` via Adobe Fonts, etc.). Bundle or auto-download only **SIL Open Font License (OFL 1.1)** fonts (e.g., `Inter`, `Instrument Serif`, `Space Grotesk`, `Bebas Neue`, `Playfair Display`, `Gloock`, `Fira Sans`, `Noto Sans`) and include their `OFL.txt` notices.
2. **Music & Sound Effects:** Never scrape or copy OrionEdits' audio tracks. Any bundled starter SFX/music pack must be **CC0 (public domain)** or **originally synthesized** (e.g., programmatic whooshes/risers/pops generated via Python/FFmpeg/NumPy!). Any CC-BY track must carry explicit attribution metadata in `assets/catalog.json` so Klippo can emit attribution text into the export summary.
3. **Creator-Style Profiles:** `klippo_analyze_reference_style` extracts *quantitative editing parameters* (cut cadence, caption word count, hex palette, font category, LUFS/ducking ratio). It must **never** copy reference video frames, audio tracks, logos, or scripts into output projects.

---

## 4. Redistribution & Compliance Checklist for Release

- [ ] Include `LICENSE` (Apache-2.0) and `NOTICE` crediting permissive dependencies.
- [ ] Generate `THIRD_PARTY_NOTICES.md` automatically from installed Python/Node lockfiles during CI.
- [ ] Keep **FFmpeg**, **Whisper model weights**, and **Chromium** as user-fetched runtime dependencies (via `klippo setup-*` helpers with SHA-256 verification), NOT embedded in Klippo's release artifact.
- [ ] Maintain clear separation: zero GPL-3.0, CC-BY-NC, or source-available packages in `pyproject.toml` core dependencies.
- [ ] Document H.264/HEVC codec patent notice briefly for commercial distributors (standard disclaimer; hardware encoders or royalty-free AV1/VP9 remain user-selectable).
- [ ] Verify exact `LICENSE` text of every optional dependency pinned in lockfiles before tagging `v0.1.0`.

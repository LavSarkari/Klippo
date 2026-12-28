# Klippo Editing Invariants

When editing video projects with the Klippo MCP server, always follow these rules:

1. **Check Environment & Timeline First**
   - Before creating or modifying a project, confirm readiness with `klippo_system_doctor` if FFmpeg availability or encoders are unknown.
   - Before applying edits to an existing project, call `klippo_timeline_get` to inspect the current `revision`, imported `assets`, and track/clip timings.

2. **Non-Destructive Edits Only**
   - Never modify, overwrite, or delete source media files in `media/` or user-supplied paths.
   - Apply all edits through `klippo_timeline_apply_ops` so changes are validated atomically and saved as undoable snapshots in `history/`.
   - Use integer milliseconds (`int`) for all timeline ranges (`tl_start_ms`, `tl_end_ms`, `src_in_ms`, `src_out_ms`).
   - Provide a clear `summary` on every `klippo_timeline_apply_ops` call. Use `klippo_history_undo` / `klippo_history_redo` to revert or reapply revisions safely.

3. **Safe Paths & Security**
   - Keep all project media references, LUTs, and render outputs inside the project directory or explicitly approved paths. Do not construct shell commands manually.

4. **Visual QA Before Reporting Done**
   - After calling `klippo_render_video`, always run `klippo_qa_inspect` to verify the rendered MP4 exists, has non-zero duration, passes black-frame luminance checks, and visually looks correct.
   - Report the rendered file path, duration, resolution, encoder used, and any warnings returned by the tool envelope.

5. **Production Quality, Speed & Audio-First Lessons (Learned from V1–V3 Launches)**
   - **Use fast JPEG streaming for opaque HTML scenes:** When calling `klippo_scene_render_html(..., output_mode="mp4")`, always pass `capture_format="jpeg"` (4–6× faster than lossless PNG encoding in headless Chromium with virtually identical H.264 quality). Reserve `"png"` for transparent overlays (`output_mode="png_sequence"`).
   - **Avoid heavy live CSS blurs:** Never animate or paint large `filter: blur(>20px)` orbs or `backdrop-filter: blur(...)` in software Chromium; use pure CSS `radial-gradient(...)` glow layers and high-opacity surfaces instead to avoid timeouts.
   - **Show full-bleed visuals, not boxed slide decks:** Prefer edge-to-edge photography, footage, or rich full-frame environments with continuous Ken Burns motion and kinetic typography layered directly over the world — avoid tiny rounded white cards floating in empty space.
   - **Use pure-vector SVG logos:** Avoid JPEG logos with `mix-blend-mode: multiply` on bright backgrounds (creates faint box/halo artifacts). Use clean inline SVG marks with gradients and soft `drop-shadow`.
   - **Audio-first editing & exact typing sync:** Generate or probe the voiceover *before* locking visual cut timings, duck music under speech (`sidechaincompress`), and master to `-14 LUFS`. For typed-text scenes, drive **both** `synthesize_typing_wav` and JS `renderFrame` from the exact same deterministic timestamp array (`±0 ms` drift).
   - **Restraint on effects:** Keep UI zooms smooth and curved (no jarring full-screen white-out flashes), never overlay fake sweeping bars onto shots that already contain a playhead, and prevent mid-word wrapping in terminal code displays.


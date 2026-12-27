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

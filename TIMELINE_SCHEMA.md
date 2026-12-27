# Klippo — Deterministic Timeline Schema (`timeline.json` v1.0)

`timeline.json` is the **single source of truth** for every Klippo project. Both the FFmpeg Tier 1 renderer and the optional Chromium Tier 2 motion-graphics engine consume this schema deterministically.

---

## 1. Design Goals & Determinism Rules

1. **Integer milliseconds (`int`) for all timeline times:** Eliminates floating-point drift when cutting, concatenating, and syncing captions/SFX. (When converting to exact frames during render, use rational `fps_num` / `fps_den` ticks — e.g., `30000/1001` — deterministically.)
2. **Relative media paths:** All paths inside `media[]` are relative to the project folder (or SHA-256-verified references) — never raw shell commands.
3. **Seeded randomness:** Every procedural effect (film grain, camera shake, paper jitter) requires an explicit integer `seed` so two renders of the same `timeline.json` produce identical output.
4. **Non-destructive:** Trimming/cutting updates `src_in_ms` / `src_out_ms` / `tl_start_ms` — source files in `media/` are never modified.
5. **Validated by Pydantic v2:** Every mutation passes schema + semantic invariant validation before writing atomically to disk.
6. **Versioned:** Explicit `"schema_version": "1.0"` enables forward migrations without breaking old projects.
7. **Compact payload discipline:** Keep full word-level transcript arrays in `transcripts/<asset_id>.json` for long recordings (storing only compact per-caption-block slices or word IDs inside `timeline.json`) so MCP responses stay well under Antigravity's **1 MiB** `CallToolResult` cap. Use `fps_num` / `fps_den` (e.g., `30000/1001`) at render time to avoid drift on NTSC footage.

---

## 2. Top-Level Structure

```json
{
  "schema_version": "1.0",
  "project_id": "proj_demo_001",
  "name": "Founder Tip Short",
  "created_at": "2026-12-27T18:00:00Z",
  "updated_at": "2026-12-27T18:05:12Z",
  "revision": 4,
  "canvas": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "fps_num": 30000,
    "fps_den": 1000,
    "background_color": "#0D0E12",
    "safe_zone_preset": "reels_shorts_tiktok_v1"
  },
  "style": {
    "style_id": "klippo-depth-card",
    "tier": 2,
    "palette": {
      "primary": "#F4F4F5",
      "accent": "#F59E0B",
      "surface": "rgba(17, 17, 24, 0.72)",
      "background": "#0D0E12"
    },
    "fonts": {
      "display": "Bebas Neue",
      "body": "Inter",
      "italic_accent": "Instrument Serif"
    },
    "seed": 42
  },
  "audio_master": {
    "target_lufs": -14.0,
    "true_peak_db": -1.5,
    "music_ducking": {
      "enabled": true,
      "threshold": 0.03,
      "ratio": 6.0,
      "reduction_db": -13.0,
      "attack_ms": 25,
      "release_ms": 280
    }
  },
  "assets": [
    {
      "asset_id": "ast_01",
      "role": "primary",
      "path": "media/take1.mp4",
      "sha256": "e3b0c44298fc1c149afbf4c8996fb924...",
      "duration_ms": 18420,
      "width": 1080,
      "height": 1920,
      "fps": 30.0,
      "has_audio": true,
      "sample_rate": 48000,
      "matte_path": ".cache/mattes/ast_01_mask.mkv"
    },
    {
      "asset_id": "ast_music_01",
      "role": "music",
      "path": "assets/music/calm_pulse.ogg",
      "sha256": "9f86d081884c7d659a2feaa0c55ad015...",
      "duration_ms": 60000,
      "has_audio": true,
      "license": "CC0-1.0"
    }
  ],
  "tracks": [
    {
      "track_id": "trk_video_main",
      "type": "video",
      "z_index": 10,
      "muted": false,
      "locked": false,
      "clips": [
        {
          "clip_id": "clp_01",
          "asset_id": "ast_01",
          "tl_start_ms": 0,
          "tl_end_ms": 4200,
          "src_in_ms": 850,
          "src_out_ms": 5050,
          "speed": 1.0,
          "preserve_pitch": true,
          "layer_mode": "normal",
          "transform": {
            "x": 0.5,
            "y": 0.5,
            "scale": 1.0,
            "rotation_deg": 0.0,
            "opacity": 1.0
          },
          "camera_keyframes": [
            { "at_ms": 0, "scale": 1.06, "ease": "ease_out_cubic" },
            { "at_ms": 450, "scale": 1.0, "ease": "linear" }
          ],
          "color_grade": {
            "preset": "neutral_punch",
            "brightness": 0.0,
            "contrast": 1.06,
            "saturation": 1.08,
            "lut_path": null
          },
          "fade_in_ms": 0,
          "fade_out_ms": 0,
          "audio_fade_ms": 15
        }
      ]
    },
    {
      "track_id": "trk_graphics_behind",
      "type": "graphics",
      "z_index": 15,
      "render_behind_subject": true,
      "clips": [
        {
          "clip_id": "gfx_01",
          "template_id": "hero_word_behind",
          "tl_start_ms": 200,
          "tl_end_ms": 2100,
          "props": {
            "text": "FOCUS",
            "color": "#F59E0B",
            "opacity": 0.92,
            "y_anchor": 0.24,
            "animation": "slide_up_spring"
          },
          "linked_word_ids": ["w_0003"]
        }
      ]
    },
    {
      "track_id": "trk_captions",
      "type": "captions",
      "z_index": 40,
      "preset_id": "editorial_accent_v1",
      "clips": [
        {
          "clip_id": "cap_01",
          "tl_start_ms": 0,
          "tl_end_ms": 1450,
          "position": { "x": 0.5, "y": 0.72 },
          "words": [
            { "word_id": "w_0001", "text": "Most", "start_ms": 0, "end_ms": 280, "accent": false },
            { "word_id": "w_0002", "text": "creators", "start_ms": 280, "end_ms": 740, "accent": false },
            { "word_id": "w_0003", "text": "lose", "start_ms": 740, "end_ms": 1020, "accent": true },
            { "word_id": "w_0004", "text": "focus", "start_ms": 1020, "end_ms": 1450, "accent": true }
          ]
        }
      ]
    },
    {
      "track_id": "trk_music",
      "type": "audio",
      "role": "music",
      "z_index": 0,
      "muted": false,
      "clips": [
        {
          "clip_id": "aud_01",
          "asset_id": "ast_music_01",
          "tl_start_ms": 0,
          "tl_end_ms": 4200,
          "src_in_ms": 0,
          "src_out_ms": 4200,
          "gain_db": -12.0,
          "fade_in_ms": 250,
          "fade_out_ms": 500
        }
      ]
    }
  ]
}
```

---

## 3. Core Track Types & Layer Compositing Order

Tracks are composited by ascending `z_index` (deterministic):
1. `z_index: 0` — Background / studio backdrop swap (optional, used in `klippo-velvet-stage`).
2. `z_index: 10` — Main `video` track (or background layer when subject cut-out is enabled).
3. `z_index: 15` — `graphics` track with `render_behind_subject: true` (rendered **between** room background and masked speaker!).
4. `z_index: 20` — Masked speaker foreground pass (auto-synthesized by renderer when any overlapping `graphics` clip has `render_behind_subject: true` and asset has a valid `matte_path`; otherwise skipped gracefully).
5. `z_index: 30` — `broll` / `image` / foreground `graphics` tracks (`render_behind_subject: false`).
6. `z_index: 40` — `captions` track (always above B-roll/graphics, safe-zone enforced).
7. `audio` tracks (`role: "voice" | "music" | "sfx"`) — mixed independently into `audio_master`.

---

## 4. Semantic Validation Invariants (Enforced Before Save)

1. `tl_end_ms > tl_start_ms >= 0` for every clip.
2. `src_out_ms > src_in_ms >= 0` and `src_out_ms <= asset.duration_ms` for every media clip.
3. Expected duration parity: `abs((tl_end_ms - tl_start_ms) - ((src_out_ms - src_in_ms) / speed)) <= 2` ms.
4. `asset_id` must exist in `assets[]`.
5. No two clips on the same `video` track may overlap (`clip[i].tl_end_ms <= clip[i+1].tl_start_ms`).
6. `speed` bounded to `[0.25, 4.0]`.
7. `transform.scale` bounded to `[0.05, 8.0]`; `opacity` bounded to `[0.0, 1.0]`.
8. `path` / `lut_path` / `matte_path` must not escape the project root or contain executable commands.
9. `words[]` inside a caption block must be strictly non-decreasing in timestamp order.
10. Every `template_id` referenced in a `graphics` clip must resolve to a registered built-in or user-installed template manifest (never arbitrary inline HTML unless explicitly opted into sandboxed developer mode).

> **Implementation Notes:** Writes acquire an advisory `.timeline.lock` before atomic replacement. `klippo_timeline_apply_ops` supports **14 ops**: `add_clip`, `trim_clip`, `cut_ranges` (with linked-track rippling across audio/graphics/captions), `add_caption_block`, `clear_captions`, `add_audio_clip`, `add_graphics_clip`, `add_broll_clip`, `remove_clip`, `set_color_grade`, `set_camera_move`, `set_transition`, `set_style`, and `set_canvas`. The compositor supports separate behind-subject (`z_index < 20`) and foreground (`z_index >= 20`) graphics tracks with matte trim/sync and PNG-sequence framerate inference.

---

## 5. Interchange Export Mapping

| Klippo Field | SRT / ASS | CMX 3600 EDL | OpenTimelineIO (`.otio`) |
|---|---|---|---|
| `tracks[type="video"].clips` | — | Video Cut Events (`V`) | `Track(Video)` → `Clip` + `TimeRange` |
| `tracks[type="audio"].clips` | — | Audio Events (`A1`/`A2`) | `Track(Audio)` → `Clip` |
| `tracks[type="captions"].clips.words` | `\kf` karaoke / pop events | — | Custom `metadata.klippo.captions` |
| `tracks[type="graphics"]` | — | Comment markers | `Marker` / `Gap` + `metadata.klippo.graphics` |
| `assets[].path` | — | `* FROM CLIP NAME:` | `ExternalReference(target_url)` |

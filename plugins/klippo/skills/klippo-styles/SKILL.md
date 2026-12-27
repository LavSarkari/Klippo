---
name: klippo-styles
description: >-
  Use this skill when styling a Klippo short-form video into one of Klippo's
  10 original visual looks (clean cuts, depth card, prism loop, impact slab,
  gilded talk, paper board, zine frame, stage type, velvet stage, editorial cutout)
  or analyzing a user-supplied local reference video for pacing and palette.
---

# Klippo Original Style Recipes

Call `klippo_style_list()` to inspect available styles, HTML templates, and local Tier 2 readiness (`motion`, `depth`).

## Style Selection Guide

| Style ID | Reference Category | Best For | Key Elements |
|---|---|---|---|
| `klippo-clean-cuts` | Baseline (Tier 1) | Fast low-RAM edits | FFmpeg cuts, `\kf` karaoke ASS, `-14 LUFS` |
| `klippo-depth-card` | Layercut | Tips, business, explainers | `hero_word_behind` + `glass_callout_card` + `chart_bars` |
| `klippo-prism-loop` | Spiral | Marketing, personal brand | Violet accent, frosted glass cards |
| `klippo-impact-slab` | Eclipse | Hooks, hot takes | Bold cobalt slab hero word, tight uncut cadence |
| `klippo-gilded-talk` | Aurora | Interviews, teaching | Warm gold serif display + karaoke captions |
| `klippo-paper-board` | Explainer | Breakdowns (no cut-out needed) | `paper_board_scene` cream board + hand-drawn SVG |
| `klippo-zine-frame` | Retro | Stories, punchy scripts | `poster_zine_scene`, 16 fps quantized cadence |
| `klippo-stage-type` | Billboard | Podcasts, real estate | Neon accent hero word + card checklists |
| `klippo-velvet-stage` | Wine | Coaching, launches | Deep burgundy studio look + chart + closing word |
| `klippo-editorial-cutout` | Vox Collage | Faceless script/topic stories | `editorial_cutout_scene` dashed arc + counter + pin |

## Directing Workflow

1. Apply the style via `klippo_style_apply(project_dir, style_id, accent_color=...)`.
2. Generate starter CC0 SFX if needed via `klippo_audio_synth_sfx(assets_dir)`.
3. Render Tier 2 HTML overlays via `klippo_graphics_render_template(template_id, out_dir, ...)`.
4. Always fall back gracefully to foreground overlays when `depth.ready` is `false`.
5. Run `klippo_render_video` then `klippo_qa_inspect` before finishing.
6. For creator-style matching, run `klippo_style_analyze_reference` on 1–5 local user-supplied clips (never copies creator frames or audio).

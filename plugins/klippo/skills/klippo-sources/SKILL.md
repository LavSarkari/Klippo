---
name: klippo-sources
description: >-
  Use this skill when sourcing external B-roll, images, SFX, music, or
  moodboard inspiration from companion MCP servers, APIs (Wikimedia Commons,
  Freesound CC0, Pexels, Pinterest API v5 moodboards), or local folders before
  importing into Klippo.
---

# Klippo External Asset Sourcing

Klippo separates **sourcing** from **editing**. Any licensed local file can be imported via `klippo_media_import`.

## Built-In Connectors

Call `klippo_sources_list()` to check which connectors are configured on this machine:

- **`wikimedia_commons`** — No API key required (Public Domain / CC0 / CC-BY).
- **`freesound`** — Optional `$FREESOUND_API_KEY`, strictly filtered to **CC0-1.0**.
- **`pexels`** — Optional `$PEXELS_API_KEY`, stock B-roll videos & photos.
- **`pinterest_moodboard`** — Optional `$PINTEREST_ACCESS_TOKEN` (official Pinterest API v5). **Moodboard/style inspiration ONLY** (`reference_only: true`) — never drop copyrighted pins into exported videos.

## Workflow With Companion MCPs / APIs

1. Search using `klippo_sources_search(provider, query, kind, limit)` OR a companion MCP installed in Antigravity (e.g., Freesound MCP, Pexels MCP, local image-gen MCP).
2. Verify the asset license (`CC0`, `PD`, `CC-BY`, `Pexels License`, or user-owned).
3. Download licensed HTTPS assets directly with `klippo_sources_download(project_dir, url, filename, license_name, attribution="", reference_only=False)` — it saves strictly inside `<project>/media/`, enforces a 50 MiB cap, refuses `reference_only` moodboard pins, and logs license/attribution in `assets_attributions.json`.
4. Register it on the timeline via `klippo_media_import(project_dir, source_path, role="broll"|"image"|"sfx"|"music")`.

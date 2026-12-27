# Klippo — Google Antigravity Plugin

Native plugin package exposing the **Klippo** local-first AI video editing MCP server (`klippo-mcp`), cross-platform hooks, rules, and agent skills inside Google Antigravity.

## Contents

- `plugin.json` — Plugin manifest
- `mcp_config.json` — Portable `uvx` launcher pulling `klippo-mcp` from GitHub
- `hooks.json` — Cross-platform hooks (`python3 -c`)
- `rules/` — Editing & quality guardrails for the agent
- `skills/`
  - `klippo-edit/` — End-to-end editing, pacing, captions, camera moves, and QA workflow
  - `klippo-styles/` — Choosing and applying Klippo's 10 original styles and reference analysis
  - `klippo-sources/` — Searching and importing assets via pluggable external connectors

## Installation

### Option A: Portable `uvx` (zero clone)
Copy this `plugins/klippo` directory into your Antigravity plugins folder. Ensure `uv` and `ffmpeg` are on your `PATH`.

> **Tip:** To enable local Whisper transcription (`faster-whisper`) and the V2 Unified Scene Graph (`playwright`), either install locally from a git clone (see the root [README](../../README.md#quick-start-local-installation)) or pass `--with` extras in `mcp_config.json`.

### Option B: Local clone (recommended for V2 motion & ASR)
Clone the repo, run:

```bash
uv sync --extra asr --extra motion --extra intel --extra depth
```

Then update `mcp_config.json` to run from your local checkout:

```json
{
  "mcpServers": {
    "klippo": {
      "command": "uv",
      "args": [
        "--directory",
        "/ABSOLUTE/PATH/TO/Klippo",
        "run",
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

## Validation

If you have the Antigravity CLI installed locally:

```bash
agy plugin validate --strict plugins/klippo
```

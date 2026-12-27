"""Persistent editing memory ('Your taste') and per-project brief storage."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_MEMORY: dict[str, Any] = {
    "schema_version": "1.0",
    "default_style_id": "klippo-clean-cuts",
    "default_aspect_ratio": "9:16",
    "preferred_accent_color": "#F59E0B",
    "preferred_font": "Liberation Sans",
    "caption_max_words": 3,
    "caption_uppercase": False,
    "music_ducking_db": -13.0,
    "target_lufs": -14.0,
}


def _global_memory_path() -> Path:
    base = Path(os.environ.get("KLIPPO_DATA_DIR", Path.home() / ".config" / "klippo"))
    base.mkdir(parents=True, exist_ok=True)
    return base / "memory.json"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".mem_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def get_memory(scope: str = "global", project_dir: str | None = None) -> dict[str, Any]:
    if scope == "project":
        if not project_dir:
            return {}
        path = Path(project_dir).expanduser().resolve() / "brief.json"
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))
    path = _global_memory_path()
    if not path.exists():
        return dict(DEFAULT_MEMORY)
    merged = dict(DEFAULT_MEMORY)
    merged.update(json.loads(path.read_text(encoding="utf-8")))
    return merged


def update_memory(
    patch: dict[str, Any],
    *,
    scope: str = "global",
    project_dir: str | None = None,
) -> dict[str, Any]:
    current = get_memory(scope=scope, project_dir=project_dir)
    current.update(patch)
    if scope == "project":
        if not project_dir:
            raise ValueError("project_dir is required when scope='project'.")
        path = Path(project_dir).expanduser().resolve() / "brief.json"
    else:
        path = _global_memory_path()
    _write_json_atomic(path, current)
    return current

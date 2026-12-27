"""License-aware external asset sourcing adapters (zero mandatory paid APIs).

Supports:
- ``wikimedia_commons``: No API key required (official MediaWiki API, PD/CC0/CC-BY).
- ``freesound``: Optional BYOK ``$FREESOUND_API_KEY`` (strictly filtered to CC0).
- ``pexels``: Optional BYOK ``$PEXELS_API_KEY`` (stock photos & B-roll videos).
- ``pinterest_moodboard``: Optional BYOK ``$PINTEREST_ACCESS_TOKEN`` (official API v5,
  **reference/moodboard only** — never auto-inserts copyrighted pins into videos).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError, ensure_within

_USER_AGENT = "Klippo/0.1 (open-source video editor; https://github.com/LavSarkari/Klippo)"
_MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MiB safety cap


def list_sources() -> list[dict[str, Any]]:
    """List available external asset connectors and whether optional keys are configured."""
    return [
        {
            "provider": "wikimedia_commons",
            "kinds": ["image"],
            "requires_key": False,
            "configured": True,
            "reference_only": False,
            "license_policy": "Public Domain / CC0 / CC-BY (verify per item)",
        },
        {
            "provider": "freesound",
            "kinds": ["sfx", "music"],
            "requires_key": True,
            "env_var": "FREESOUND_API_KEY",
            "configured": bool(os.environ.get("FREESOUND_API_KEY")),
            "reference_only": False,
            "license_policy": "Strictly filtered to CC0-1.0",
        },
        {
            "provider": "pexels",
            "kinds": ["image", "video"],
            "requires_key": True,
            "env_var": "PEXELS_API_KEY",
            "configured": bool(os.environ.get("PEXELS_API_KEY")),
            "reference_only": False,
            "license_policy": "Pexels License (free commercial use, check terms)",
        },
        {
            "provider": "pinterest_moodboard",
            "kinds": ["image"],
            "requires_key": True,
            "env_var": "PINTEREST_ACCESS_TOKEN",
            "configured": bool(os.environ.get("PINTEREST_ACCESS_TOKEN")),
            "reference_only": True,
            "license_policy": "Moodboard / style inspiration ONLY — do NOT bundle pins into exported videos.",
        },
    ]


def _http_get_json(url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    hdrs = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise KlippoError(
            "EXTERNAL_API_ERROR",
            f"HTTP {exc.code} from external provider.",
            recoverable=True,
        ) from exc
    except Exception as exc:
        raise KlippoError(
            "EXTERNAL_API_ERROR",
            f"Network error contacting provider: {exc}",
            recoverable=True,
        ) from exc


def search_source(
    provider: str,
    query: str,
    *,
    kind: str = "image",
    limit: int = 5,
) -> dict[str, Any]:
    """Search a configured external asset provider."""
    prov = provider.lower().strip()
    lim = max(1, min(20, int(limit)))
    q = query.strip()
    if not q:
        raise KlippoError("VALIDATION_ERROR", "query must not be empty.")

    if prov == "wikimedia_commons":
        params = urllib.parse.urlencode(
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": q,
                "gsrlimit": str(lim),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
            }
        )
        data = _http_get_json(f"https://commons.wikimedia.org/w/api.php?{params}")
        pages = (data.get("query") or {}).get("pages") or {}
        results: list[dict[str, Any]] = []
        for page in pages.values():
            ii = (page.get("imageinfo") or [{}])[0]
            ext = ii.get("extmetadata") or {}
            lic = (ext.get("LicenseShortName") or {}).get("value") or "verify_license"
            artist = (ext.get("Artist") or {}).get("value") or ""
            results.append(
                {
                    "title": page.get("title"),
                    "url": ii.get("url"),
                    "mime": ii.get("mime"),
                    "width": ii.get("width"),
                    "height": ii.get("height"),
                    "license": lic,
                    "attribution": artist[:160],
                    "reference_only": False,
                }
            )
        return {"provider": prov, "query": q, "reference_only": False, "results": results[:lim]}

    if prov == "freesound":
        key = os.environ.get("FREESOUND_API_KEY")
        if not key:
            raise KlippoError(
                "DEPENDENCY_MISSING",
                "FREESOUND_API_KEY is not set.",
                recoverable=True,
                hint="Set FREESOUND_API_KEY to search Freesound CC0 audio.",
            )
        params = urllib.parse.urlencode(
            {
                "query": q,
                "filter": 'license:"Creative Commons 0"',
                "fields": "id,name,duration,license,username,previews",
                "page_size": str(lim),
            }
        )
        data = _http_get_json(
            f"https://freesound.org/apiv2/search/text/?{params}",
            headers={"Authorization": f"Token {key}"},
        )
        results = [
            {
                "id": it.get("id"),
                "title": it.get("name"),
                "duration_s": it.get("duration"),
                "url": (it.get("previews") or {}).get("preview-hq-mp3"),
                "license": it.get("license"),
                "attribution": f"Sound by {it.get('username')} (Freesound)",
                "reference_only": False,
            }
            for it in (data.get("results") or [])[:lim]
        ]
        return {"provider": prov, "query": q, "reference_only": False, "results": results}

    if prov == "pexels":
        key = os.environ.get("PEXELS_API_KEY")
        if not key:
            raise KlippoError(
                "DEPENDENCY_MISSING",
                "PEXELS_API_KEY is not set.",
                recoverable=True,
                hint="Set PEXELS_API_KEY to search Pexels stock photos/videos.",
            )
        endpoint = (
            "https://api.pexels.com/videos/search"
            if kind == "video"
            else "https://api.pexels.com/v1/search"
        )
        params = urllib.parse.urlencode({"query": q, "per_page": str(lim)})
        data = _http_get_json(f"{endpoint}?{params}", headers={"Authorization": key})
        items = data.get("videos" if kind == "video" else "photos") or []
        results = []
        for it in items[:lim]:
            if kind == "video":
                files = [f for f in (it.get("video_files") or []) if f.get("link")]
                best_file = None
                if files:
                    def _score_video(vf: dict[str, Any]) -> tuple[int, int, int]:
                        w = int(vf.get("width") or 0)
                        h = int(vf.get("height") or 0)
                        quality = str(vf.get("quality") or "").lower()
                        is_mp4 = 1 if "mp4" in str(vf.get("file_type") or "mp4").lower() else 0
                        is_hd = 1 if quality == "hd" or max(w, h) >= 1080 else 0
                        is_vertical = 1 if h >= w and h > 0 else 0
                        return (is_mp4, is_hd, is_vertical * 10_000_000 + min(w * h, 1920 * 1920))

                    best_file = max(files, key=_score_video)
                best_url = best_file.get("link") if best_file else None
                results.append(
                    {
                        "id": it.get("id"),
                        "title": f"Pexels video {it.get('id')}",
                        "url": best_url,
                        "width": best_file.get("width") if best_file else it.get("width"),
                        "height": best_file.get("height") if best_file else it.get("height"),
                        "duration_s": it.get("duration"),
                        "license": "Pexels License",
                        "attribution": f"Video by {(it.get('user') or {}).get('name', 'Pexels creator')}",
                        "reference_only": False,
                    }
                )
            else:
                results.append(
                    {
                        "id": it.get("id"),
                        "title": it.get("alt") or f"Pexels photo {it.get('id')}",
                        "url": (it.get("src") or {}).get("large2x"),
                        "license": "Pexels License",
                        "attribution": f"Photo by {it.get('photographer', 'Pexels creator')}",
                        "reference_only": False,
                    }
                )
        return {"provider": prov, "query": q, "reference_only": False, "results": results}

    if prov == "pinterest_moodboard":
        token = os.environ.get("PINTEREST_ACCESS_TOKEN")
        if not token:
            raise KlippoError(
                "DEPENDENCY_MISSING",
                "PINTEREST_ACCESS_TOKEN is not set.",
                recoverable=True,
                hint="Set PINTEREST_ACCESS_TOKEN (official Pinterest API v5 OAuth) for read-only moodboard lookup.",
            )
        params = urllib.parse.urlencode({"page_size": str(lim)})
        data = _http_get_json(
            f"https://api.pinterest.com/v5/pins?{params}",
            headers={"Authorization": f"Bearer {token}"},
        )
        results = [
            {
                "id": it.get("id"),
                "title": it.get("title") or it.get("description", "")[:80],
                "url": ((it.get("media") or {}).get("images") or {}).get("600x", {}).get("url"),
                "license": "COPYRIGHTED — moodboard reference only",
                "reference_only": True,
            }
            for it in (data.get("items") or [])[:lim]
        ]
        return {
            "provider": prov,
            "query": q,
            "reference_only": True,
            "warning": "Pinterest pins are for moodboard/style inspiration ONLY; do not insert into exported videos.",
            "results": results,
        }

    raise KlippoError(
        "VALIDATION_ERROR",
        f"Unknown provider '{provider}'. Supported: wikimedia_commons, freesound, pexels, pinterest_moodboard.",
    )


def record_attribution(
    project_dir: str | Path,
    entry: dict[str, Any],
) -> Path:
    """Append license/attribution metadata for an imported external asset."""
    pdir = Path(project_dir).expanduser().resolve()
    attr_path = pdir / "assets_attributions.json"
    existing: list[dict[str, Any]] = []
    if attr_path.exists():
        existing = json.loads(attr_path.read_text(encoding="utf-8"))
    existing.append(entry)
    attr_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return attr_path


def download_asset(
    project_dir: str | Path,
    url: str,
    filename: str,
    *,
    license_name: str,
    attribution: str = "",
    reference_only: bool = False,
) -> dict[str, Any]:
    """Download an HTTPS asset into <project>/media/ and log attribution."""
    if reference_only:
        raise KlippoError(
            "VALIDATION_ERROR",
            "Refusing to download a reference_only (moodboard) asset into project media.",
        )
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise KlippoError("VALIDATION_ERROR", "Only https:// URLs are allowed for external downloads.")
    safe_name = Path(filename).name
    if not safe_name or safe_name in (".", ".."):
        raise KlippoError("VALIDATION_ERROR", f"Invalid filename '{filename}'.")

    pdir = Path(project_dir).expanduser().resolve()
    media_dir = pdir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    dest = ensure_within(media_dir, media_dir / safe_name)
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read(_MAX_DOWNLOAD_BYTES + 1)
        if len(raw) > _MAX_DOWNLOAD_BYTES:
            raise KlippoError("VALIDATION_ERROR", "Asset exceeds 50 MiB download cap.")
        dest.write_bytes(raw)

    attr_path = record_attribution(
        pdir,
        {
            "file": f"media/{safe_name}",
            "source_url": url,
            "license": license_name,
            "attribution": attribution,
        },
    )
    return {
        "path": str(dest),
        "relative_path": f"media/{safe_name}",
        "size_bytes": dest.stat().st_size,
        "license": license_name,
        "attribution_log": str(attr_path),
    }

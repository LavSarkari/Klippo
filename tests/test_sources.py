"""Tests for license-aware external asset source connectors."""

from __future__ import annotations

from pathlib import Path

import pytest

from klippo.envelope import KlippoError
from klippo.sources import download_asset, list_sources, record_attribution, search_source


def test_list_sources_metadata_and_pinterest_guard(monkeypatch) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PINTEREST_ACCESS_TOKEN", raising=False)

    srcs = {s["provider"]: s for s in list_sources()}
    assert srcs["wikimedia_commons"]["configured"] is True
    assert srcs["freesound"]["configured"] is False
    assert srcs["pexels"]["configured"] is False
    assert srcs["pinterest_moodboard"]["reference_only"] is True


def test_missing_keys_return_clean_error(monkeypatch) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PINTEREST_ACCESS_TOKEN", raising=False)

    for prov in ("freesound", "pexels", "pinterest_moodboard"):
        with pytest.raises(KlippoError) as exc:
            search_source(prov, "whoosh")
        assert exc.value.code == "DEPENDENCY_MISSING"


def test_download_rejects_non_https_and_reference_only(tmp_path: Path) -> None:
    with pytest.raises(KlippoError):
        download_asset(tmp_path, "http://example.com/a.png", "a.png", license_name="CC0")
    with pytest.raises(KlippoError):
        download_asset(
            tmp_path,
            "https://example.com/pin.jpg",
            "pin.jpg",
            license_name="COPYRIGHTED",
            reference_only=True,
        )


def test_record_attribution(tmp_path: Path) -> None:
    p = record_attribution(
        tmp_path,
        {"file": "media/x.wav", "license": "CC0-1.0", "attribution": ""},
    )
    assert p.exists()
    assert "CC0-1.0" in p.read_text(encoding="utf-8")

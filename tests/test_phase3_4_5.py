"""Tests for Phase 3 (audio SFX/ducking/LUFS, graphics), Phase 4 (depth QA), Phase 5 (styles, memory, analyzer, export)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from klippo.audio import build_ducked_mix_filter, list_audio_catalog, measure_lufs, synthesize_sfx_pack
from klippo.depth import check_safe_zone_collision, depth_available
from klippo.export import export_interchange
from klippo.graphics import list_templates
from klippo.memory import get_memory, update_memory
from klippo.project import apply_timeline_ops, create_project, import_media
from klippo.style_analyzer import analyze_reference_style
from klippo.styles import get_style, list_styles


def test_synth_sfx_pack_and_catalog(tmp_path: Path) -> None:
    res = synthesize_sfx_pack(tmp_path)
    assert res["count"] == 7
    items = list_audio_catalog(tmp_path, role="sfx", mood="ui")
    assert len(items) == 2
    assert all((tmp_path / it["path"]).exists() for it in items)
    assert all("CC0" in it["license"] for it in items)


def test_ducked_mix_filter_and_measure_lufs(tmp_path: Path) -> None:
    parts, out_lbl = build_ducked_mix_filter("[acat]", 1, sfx_events=[(2, 500, -3.0)], duration_s=5.0)
    assert out_lbl == "[amixed]"
    joined = ";".join(parts)
    assert "sidechaincompress" in joined
    assert "adelay=500|500" in joined

    wav = tmp_path / "tone.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "sine=frequency=440:duration=2", str(wav)],
        check=True, shell=False,
    )
    lufs = measure_lufs(wav)
    assert lufs["has_audio"] is True
    assert lufs["integrated_lufs"] is not None


def test_templates_and_10_original_styles() -> None:
    tpls = list_templates()
    assert len(tpls) == 6
    styles = list_styles()
    assert len(styles) == 10
    s = get_style("klippo-depth-card")
    assert s["reference_category"] == "Layercut"
    assert s["requires_segmentation"] is True


def test_depth_qa_safe_zone_and_face_collision() -> None:
    avail = depth_available()
    assert "supported_backends" in avail
    issues = check_safe_zone_collision(0.95, {"y0": 0.15, "y1": 0.45})
    assert any(i["rule"] == "safe_zone" for i in issues)
    issues2 = check_safe_zone_collision(0.30, {"y0": 0.15, "y1": 0.45})
    assert any(i["rule"] == "face_occlusion" for i in issues2)
    assert check_safe_zone_collision(0.75, {"y0": 0.15, "y1": 0.45}) == []


def test_memory_style_analyzer_and_export(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("KLIPPO_DATA_DIR", str(tmp_path / "cfg"))
    m = update_memory({"preferred_accent_color": "#8B5CF6"}, scope="global")
    assert m["preferred_accent_color"] == "#8B5CF6"
    assert get_memory("global")["preferred_accent_color"] == "#8B5CF6"

    # Synthetic 3s clip
    vid = tmp_path / "ref.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "testsrc2=size=320x568:rate=30:duration=3",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(vid)],
        check=True, shell=False,
    )
    pdir = tmp_path / "proj"
    create_project(str(pdir), "Full Test", aspect_ratio="9:16")
    _, asset = import_media(str(pdir), str(vid), mode="reference")
    apply_timeline_ops(
        str(pdir), "setup",
        [
            {"op": "add_clip", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 2000},
            {"op": "add_caption_block", "tl_start_ms": 0, "tl_end_ms": 1500, "text": "Hello Klippo"},
        ],
    )

    ana = analyze_reference_style(pdir, [str(vid)], "custom_ref")
    assert Path(ana["profile_path"]).exists()
    assert ana["profile"]["clips_analyzed"] == 1
    assert len(ana["profile"]["dominant_palette_hex"]) >= 1

    for fmt in ("srt", "ass", "edl"):
        exp = export_interchange(pdir, fmt)
        assert Path(exp["path"]).exists()
        assert exp["size_bytes"] > 0

"""Comprehensive M1-M3 integration test suite (no stubs, real FFmpeg & Playwright)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from klippo.audio import list_audio_catalog, synthesize_sfx_pack
from klippo.depth import depth_available
from klippo.export import _fmt_tc, export_interchange
from klippo.graphics import list_templates, render_html_template
from klippo.intel import DEFAULT_FILLERS
from klippo.media import probe_media
from klippo.project import apply_timeline_ops, create_project, import_media, load_timeline
from klippo.render import _COLOR_PRESETS, qa_inspect, render_timeline
from klippo.server import klippo_auto_edit, klippo_style_apply
from klippo.styles import list_styles


def _make_synthetic_av(path: Path, *, width: int = 540, height: int = 960, duration: float = 3.0, freq: int = 220) -> None:
    """Generate a real MP4 with visual content and audible tone/voice-like envelope."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={width}x{height}:rate=30:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:duration={duration}",
            "-filter_complex",
            "[1:a]volume='0.35+0.25*sin(2*PI*3*t)':eval=frame[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            str(path),
        ],
        check=True,
        shell=False,
    )


def test_all_10_styles_have_valid_presets_and_metadata() -> None:
    styles = list_styles()
    assert len(styles) == 10
    template_ids = {t["template_id"] for t in list_templates()}
    valid_anims = {"karaoke", "pop", "slide", "pill", "outline"}
    valid_pos = {"bottom", "center", "top"}
    valid_cuts = {"hard", "crossfade", "whip", "flash"}

    for s in styles:
        sid = s["id"]
        cg = s.get("color_grade")
        assert isinstance(cg, dict) and cg.get("preset"), f"{sid} missing color_grade.preset"
        assert cg["preset"] in _COLOR_PRESETS, (
            f"{sid} preset {cg['preset']!r} not in render._COLOR_PRESETS {sorted(_COLOR_PRESETS)}"
        )

        cs = s.get("caption_style")
        assert isinstance(cs, dict), f"{sid} missing caption_style"
        assert cs.get("animation") in valid_anims, f"{sid} invalid animation {cs.get('animation')}"
        assert cs.get("position") in valid_pos, f"{sid} invalid position {cs.get('position')}"
        assert isinstance(cs.get("uppercase"), bool)

        tr = s.get("transitions")
        assert isinstance(tr, dict), f"{sid} missing transitions"
        assert tr.get("default_cut") in valid_cuts, f"{sid} invalid cut {tr.get('default_cut')}"
        assert isinstance(tr.get("crossfade_ms"), int) and tr["crossfade_ms"] >= 0

        cues = s.get("sfx_cues")
        assert isinstance(cues, list) and len(cues) >= 1, f"{sid} missing sfx_cues"

        tpls = s.get("templates")
        assert isinstance(tpls, list), f"{sid} missing templates list"
        for tid in tpls:
            assert tid in template_ids, f"{sid} references unknown template {tid!r}"


def test_depth_available_honest_without_weights(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("KLIPPO_SEGMENTER_MODEL", str(tmp_path / "nonexistent.tflite"))
    info = depth_available(model_path=tmp_path / "missing.tflite", project_dir=tmp_path)
    assert info["ready"] is False
    assert isinstance(info.get("supported_backends"), list)
    assert info.get("reason") or info.get("message") or info.get("detail") or "model" in str(info).lower()


@pytest.mark.parametrize(
    ("fps", "expected_num", "expected_den"),
    [
        (23.976, 24000, 1001),
        (24.0, 24000, 1000),
        (29.97, 30000, 1001),
        (30.0, 30000, 1000),
        (59.94, 60000, 1001),
        (60.0, 60000, 1000),
    ],
)
def test_create_project_exact_rational_fps(tmp_path: Path, fps: float, expected_num: int, expected_den: int) -> None:
    pdir = tmp_path / f"proj_{fps}"
    tl = create_project(str(pdir), f"FPS {fps}", aspect_ratio="9:16", fps=fps)
    assert tl.canvas.fps_num == expected_num
    assert tl.canvas.fps_den == expected_den


def test_default_fillers_excludes_like() -> None:
    assert "like" not in {f.lower() for f in DEFAULT_FILLERS}
    assert "um" in DEFAULT_FILLERS
    assert "uh" in DEFAULT_FILLERS


def test_audio_catalog_lists_all_7_cc0_sfx(tmp_path: Path) -> None:
    res = synthesize_sfx_pack(tmp_path)
    assert res["count"] == 7
    items = list_audio_catalog(tmp_path, role="sfx")
    assert len(items) == 7
    names = {Path(it["path"]).stem for it in items}
    expected = {"whoosh", "pop", "hit", "riser", "tick", "shutter", "sub_boom"}
    assert expected.issubset(names)
    assert all("CC0" in it["license"] for it in items)


def test_cut_ranges_ripples_linked_tracks_and_all_new_ops(tmp_path: Path) -> None:
    vid = tmp_path / "src.mp4"
    _make_synthetic_av(vid, width=320, height=568, duration=5.0)
    sfx_dir = tmp_path / "sfx"
    synthesize_sfx_pack(sfx_dir)
    sfx_file = next(sfx_dir.rglob("*.wav"))

    pdir = tmp_path / "proj"
    create_project(str(pdir), "Ops Test", aspect_ratio="9:16", fps=30.0)
    _, asset = import_media(str(pdir), str(vid), mode="reference")
    _, sfx_asset = import_media(str(pdir), str(sfx_file), mode="copy")

    # Add video, caption, graphics, b-roll, and audio clips
    apply_timeline_ops(
        str(pdir),
        "populate",
        [
            {"op": "add_clip", "clip_id": "v1", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 4000},
            {"op": "add_caption_block", "clip_id": "c1", "tl_start_ms": 2000, "tl_end_ms": 3000, "text": "Rippled line"},
            {
                "op": "add_graphics_clip",
                "clip_id": "g1",
                "tl_start_ms": 2000,
                "tl_end_ms": 3000,
                "template_id": "glass_callout_card",
                "props": {"headline": "Hello"},
                "z_index": 30,
            },
            {
                "op": "add_broll_clip",
                "clip_id": "b1",
                "asset_id": asset["asset_id"],
                "src_in_ms": 0,
                "src_out_ms": 1000,
                "tl_start_ms": 2000,
                "tl_end_ms": 3000,
            },
            {
                "op": "add_audio_clip",
                "clip_id": "a1",
                "asset_id": sfx_asset["asset_id"],
                "role": "sfx",
                "tl_start_ms": 2000,
                "tl_end_ms": 2000 + min(300, int(sfx_asset["duration_ms"])),
                "gain_db": -6.0,
            },
        ],
    )

    # Cut 500..1500ms -> all downstream clips at 2000ms must ripple to 1000ms
    apply_timeline_ops(str(pdir), "cut middle", [{"op": "cut_ranges", "ranges": [{"start_ms": 500, "end_ms": 1500}]}])
    tl = load_timeline(str(pdir))

    def _find(clip_id: str):
        for tr in tl.tracks:
            for c in tr.clips:
                if c["clip_id"] == clip_id:
                    return c
        return None

    assert _find("c1")["tl_start_ms"] == 1000
    assert _find("g1")["tl_start_ms"] == 1000
    assert _find("b1")["tl_start_ms"] == 1000
    assert _find("a1")["tl_start_ms"] == 1000

    # Remaining new ops: set_transition, set_style, set_canvas, remove_clip, clear_captions
    apply_timeline_ops(
        str(pdir),
        "ops batch",
        [
            {"op": "set_transition", "default_cut": "crossfade", "crossfade_ms": 120},
            {"op": "set_style", "style_id": "klippo-gilded-talk", "color_grade": {"preset": "aurora_warm"}},
            {"op": "set_canvas", "aspect_ratio": "1:1", "fps": 29.97},
            {"op": "remove_clip", "clip_id": "a1"},
            {"op": "clear_captions"},
        ],
    )
    tl2 = load_timeline(str(pdir))
    assert tl2.style.transitions["default_cut"] == "crossfade"
    assert tl2.style.transitions["crossfade_ms"] == 120
    assert tl2.style.style_id == "klippo-gilded-talk"
    assert tl2.canvas.width == tl2.canvas.height
    assert tl2.canvas.fps_num == 30000 and tl2.canvas.fps_den == 1001
    assert _find_in(tl2, "a1") is None
    assert all(len(tr.clips) == 0 for tr in tl2.tracks if tr.type == "captions")


def _find_in(tl, clip_id: str):
    for tr in tl.tracks:
        for c in tr.clips:
            if c["clip_id"] == clip_id:
                return c
    return None


def test_export_edl_ntsc_ndf_timecodes(tmp_path: Path) -> None:
    assert _fmt_tc(1000, 29.97) == "00:00:01:00"
    assert _fmt_tc(1000, 59.94) == "00:00:01:00"
    assert _fmt_tc(2000, 23.976) == "00:00:02:00"

    vid = tmp_path / "src.mp4"
    _make_synthetic_av(vid, width=320, height=568, duration=2.5)
    pdir = tmp_path / "proj"
    create_project(str(pdir), "EDL NTSC", aspect_ratio="9:16", fps=29.97)
    _, asset = import_media(str(pdir), str(vid), mode="reference")
    apply_timeline_ops(
        str(pdir),
        "add",
        [{"op": "add_clip", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 2000}],
    )
    res = export_interchange(pdir, "edl")
    edl_text = Path(res["path"]).read_text(encoding="utf-8")
    assert "NON-DROP FRAME" in edl_text
    assert "00:00:00:00 00:00:02:00" in edl_text


def test_full_multitrack_render_with_playwright_overlay_atempo_and_qa(tmp_path: Path) -> None:
    vid = tmp_path / "talk.mp4"
    _make_synthetic_av(vid, width=540, height=960, duration=5.0, freq=300)

    music = tmp_path / "music.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=110:duration=5",
            "-af", "volume=0.25", str(music),
        ],
        check=True, shell=False,
    )

    pdir = tmp_path / "proj"
    create_project(str(pdir), "Full MultiTrack", aspect_ratio="9:16", fps=30.0)
    _, v_asset = import_media(str(pdir), str(vid), mode="reference")
    _, m_asset = import_media(str(pdir), str(music), mode="copy")

    sfx_res = synthesize_sfx_pack(pdir / "media" / "sfx")
    whoosh_path = next((pdir / "media" / "sfx").rglob("whoosh.wav"))
    _, s_asset = import_media(str(pdir), str(whoosh_path), mode="reference")
    assert sfx_res["count"] == 7

    # Render a real Playwright PNG sequence overlay (short 10-frame clip for test speed)
    overlay_dir = pdir / "media" / "gfx_callout"
    gfx_res = render_html_template(
        "glass_callout_card",
        overlay_dir,
        width=540,
        height=960,
        fps=10,
        duration_ms=1000,
        props={"headline": "Klippo E2E", "body": "Multi-track Playwright PNG sequence", "accent": "#F59E0B"},
    )
    assert gfx_res["frame_count"] >= 5
    pattern_path = gfx_res["pattern"]

    klippo_style_apply(str(pdir), "klippo-gilded-talk")
    apply_timeline_ops(
        str(pdir),
        "assemble multitrack",
        [
            {
                "op": "add_clip",
                "asset_id": v_asset["asset_id"],
                "src_in_ms": 0,
                "src_out_ms": 2500,
                "speed": 2.5,  # exercises chained atempo (>2.0)
            },
            {
                "op": "add_clip",
                "asset_id": v_asset["asset_id"],
                "src_in_ms": 2500,
                "src_out_ms": 3300,
                "speed": 0.4,  # exercises chained atempo (<0.5)
            },
            {
                "op": "add_graphics_clip",
                "template_id": "glass_callout_card",
                "overlay_path": pattern_path,
                "tl_start_ms": 200,
                "tl_end_ms": 1200,
                "z_index": 30,
            },
            {
                "op": "add_audio_clip",
                "asset_id": m_asset["asset_id"],
                "role": "music",
                "tl_start_ms": 0,
                "tl_end_ms": 3000,
                "gain_db": -12.0,
                "ducking": True,
            },
            {
                "op": "add_audio_clip",
                "asset_id": s_asset["asset_id"],
                "role": "sfx",
                "tl_start_ms": 200,
                "tl_end_ms": 200 + min(600, int(s_asset["duration_ms"])),
                "gain_db": -6.0,
            },
            {
                "op": "add_caption_block",
                "tl_start_ms": 100,
                "tl_end_ms": 2500,
                "text": "Build stunning reels fast",
                "words": [
                    {"word_id": "w1", "text": "Build", "start_ms": 100, "end_ms": 600, "accent": False},
                    {"word_id": "w2", "text": "stunning", "start_ms": 600, "end_ms": 1200, "accent": True},
                    {"word_id": "w3", "text": "reels", "start_ms": 1200, "end_ms": 1800, "accent": False},
                    {"word_id": "w4", "text": "fast", "start_ms": 1800, "end_ms": 2500, "accent": True},
                ],
            },
            {
                "op": "set_color_grade",
                "preset": "aurora_warm",
                "grain": 0.05,
                "vignette": 0.2,
            },
        ],
    )

    render_res = render_timeline(str(pdir), profile="draft", target_lufs=-14.0)
    out_mp4 = Path(render_res["artifact_path"])
    assert out_mp4.exists() and out_mp4.stat().st_size > 10_000
    info = probe_media(out_mp4)
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"
    assert info["duration_ms"] > 2000

    qa = qa_inspect(str(pdir))
    rules = {c["rule"] for c in qa["checks"]}
    assert "av_duration_drift" in rules
    assert "audio_lufs" in rules
    assert "safe_zone_margins" in rules
    assert qa.get("contact_sheet") and Path(qa["contact_sheet"]).exists()


def test_klippo_auto_edit_mcp_end_to_end(tmp_path: Path) -> None:
    vid = tmp_path / "raw.mp4"
    _make_synthetic_av(vid, width=360, height=640, duration=3.0)
    pdir = tmp_path / "auto_proj"

    res = klippo_auto_edit(
        str(pdir),
        str(vid),
        style_id="klippo-clean-cuts",
        profile="draft",
        aspect_ratio="9:16",
        generate_captions=False,
        cut_silences=False,
        synth_sfx=True,
        render=True,
    )
    assert res["ok"] is True
    assert res["data"]["render"]["artifact_path"]
    out_mp4 = Path(res["data"]["render"]["artifact_path"])
    assert out_mp4.exists() and out_mp4.stat().st_size > 5000
    assert res["data"]["qa"]["checks"]

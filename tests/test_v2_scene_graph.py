"""Comprehensive tests for Klippo V2 Unified Scene Graph (M-V2-2)."""

from __future__ import annotations

import hashlib
import io
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from klippo.beats import BEAT_TYPES, BeatPlan, SceneBeat, default_safe_zone
from klippo.graphics import (
    _build_font_face_css,
    _find_chromium_executable,
    load_motion_runtime_js,
)
from klippo.models import CaptionClip, CaptionWord, StyleConfig, Timeline, Track
from klippo.scene_graph import (
    SCENE_RUNTIME_HTML,
    VALID_CAPTION_PRESETS,
    VALID_ENVIRONMENTS,
    build_scene_spec,
    evaluate_camera_rig,
    render_scene_graph,
)
from klippo.styles import list_styles

REQUIRED_RIG_KEYS = {
    "scale",
    "tx",
    "ty",
    "rot_deg",
    "vx",
    "vy",
    "v_scale",
    "speed_px_s",
    "blur_x",
    "blur_y",
    "flash_opacity",
    "vignette_shift_x",
    "vignette_shift_y",
}


def _sample_timeline(style_id: str = "klippo-depth-card", width: int = 1080, height: int = 1920) -> Timeline:
    tl = Timeline(
        project_id="proj_sg_test",
        name="SG Test",
        created_at="2026-12-27T00:00:00Z",
        updated_at="2026-12-27T00:00:00Z",
    )
    tl.canvas.width = width
    tl.canvas.height = height
    tl.canvas.fps = 30.0
    tl.style.style_id = style_id
    tl.tracks.append(
        Track(
            track_id="caps_1",
            type="captions",
            z_index=40,
            clips=[
                CaptionClip(
                    clip_id="c1",
                    tl_start_ms=0,
                    tl_end_ms=2000,
                    words=[
                        CaptionWord(word_id="w1", text="Costs", start_ms=0, end_ms=500, accent=False),
                        CaptionWord(word_id="w2", text="dropped", start_ms=500, end_ms=1000, accent=True),
                        CaptionWord(word_id="w3", text="eighty", start_ms=1000, end_ms=1500, accent=True),
                        CaptionWord(word_id="w4", text="percent", start_ms=1500, end_ms=2000, accent=False),
                    ],
                ).model_dump()
            ],
        )
    )
    return tl


# ---------------------------------------------------------------------------
# 1. StyleConfig backwards compatibility
# ---------------------------------------------------------------------------

def test_style_config_v2_optional_fields() -> None:
    default_cfg = StyleConfig()
    assert default_cfg.render_mode == "ffmpeg"
    assert default_cfg.caption_preset is None

    unified_cfg = StyleConfig(render_mode="unified", caption_preset="editorial_pill")
    assert unified_cfg.render_mode == "unified"
    assert unified_cfg.caption_preset == "editorial_pill"


# ---------------------------------------------------------------------------
# 2. evaluate_camera_rig()
# ---------------------------------------------------------------------------

def test_camera_rig_static_hold_has_zero_blur() -> None:
    rig = evaluate_camera_rig([], 0.5, 30.0, 1080, 1920)
    assert set(rig.keys()) == REQUIRED_RIG_KEYS
    assert rig["scale"] == 1.0
    assert rig["tx"] == 0.0
    assert rig["ty"] == 0.0
    assert rig["blur_x"] == 0.0
    assert rig["blur_y"] == 0.0
    assert rig["speed_px_s"] == 0.0
    assert rig["flash_opacity"] == 0.0

    # head_lock is also static
    rig_hl = evaluate_camera_rig(
        [{"move": "head_lock", "at_ms": 0, "scale": 1.15, "head_x": 0.5, "head_y": 0.35}],
        1.0,
        30.0,
        1080,
        1920,
    )
    assert rig_hl["scale"] > 1.1
    assert rig_hl["blur_x"] == 0.0
    assert rig_hl["blur_y"] == 0.0


def test_camera_rig_whip_and_punch_in_produce_velocity_and_blur() -> None:
    whip_kfs = [{"move": "whip", "at_ms": 0, "duration_ms": 350, "direction": "left", "scale": 1.16}]
    # Sample early in the whip spring where velocity peaks
    rig_whip = evaluate_camera_rig(whip_kfs, 0.04, 30.0, 1080, 1920)
    assert rig_whip["speed_px_s"] > 500.0
    assert 0.6 <= rig_whip["blur_x"] <= 18.0
    assert 0.0 <= rig_whip["flash_opacity"] <= 0.35

    # After whip settles, blur drops to zero
    rig_settled = evaluate_camera_rig(whip_kfs, 1.2, 30.0, 1080, 1920)
    assert rig_settled["blur_x"] == 0.0
    assert rig_settled["blur_y"] == 0.0

    punch_kfs = [{"move": "punch_in", "at_ms": 500, "duration_ms": 400, "from_scale": 1.0, "to_scale": 1.22}]
    rig_pre = evaluate_camera_rig(punch_kfs, 0.2, 30.0, 1080, 1920)
    assert rig_pre["scale"] == 1.0
    rig_mid = evaluate_camera_rig(punch_kfs, 0.62, 30.0, 1080, 1920)
    assert abs(rig_mid["v_scale"]) > 0.2


@pytest.mark.parametrize("move", ["zoom_out", "punch_in", "head_lock", "shake", "whip", "glide"])
def test_camera_rig_all_moves_finite_and_deterministic(move: str) -> None:
    kfs = [{"move": move, "at_ms": 100, "duration_ms": 450, "scale": 1.12, "to_scale": 1.18}]
    r1 = evaluate_camera_rig(kfs, 0.25, 30.0, 1080, 1920)
    r2 = evaluate_camera_rig(kfs, 0.25, 30.0, 1080, 1920)
    assert r1 == r2
    assert set(r1.keys()) == REQUIRED_RIG_KEYS
    for v in r1.values():
        assert math.isfinite(v)
    assert 0.0 <= r1["blur_x"] <= 18.0
    assert 0.0 <= r1["blur_y"] <= 18.0
    assert 0.0 <= r1["flash_opacity"] <= 0.35
    assert -1.0 <= r1["vignette_shift_x"] <= 1.0
    assert -1.0 <= r1["vignette_shift_y"] <= 1.0


# ---------------------------------------------------------------------------
# 3. build_scene_spec()
# ---------------------------------------------------------------------------

def test_build_scene_spec_maps_all_10_styles(tmp_path: Path) -> None:
    all_styles = list_styles()
    assert len(all_styles) == 10
    for st in all_styles:
        sid = st["id"]
        tl = _sample_timeline(style_id=sid)
        spec = build_scene_spec(tl, tmp_path, width=1080, height=1920, fps=30.0)
        assert spec["style_id"] == sid
        assert spec["caption_preset"] in VALID_CAPTION_PRESETS
        assert spec["environment"] in VALID_ENVIRONMENTS
        assert spec["aspect_ratio"] == "9:16"
        assert spec["safe_zone"]["bottom_pct"] >= 20.0
        assert len(spec["captions"]) == 1
        assert len(spec["captions"][0]["words"]) == 4


def test_build_scene_spec_embeds_beats_and_safe_zone(tmp_path: Path) -> None:
    tl = _sample_timeline(width=1080, height=1080)
    plan = BeatPlan(
        style_id="klippo-paper-board",
        aspect_ratio="1:1",
        safe_zone=default_safe_zone("1:1"),
        beats=[
            SceneBeat(
                beat_id="b1",
                type="metric_chart",
                start_ms=0,
                end_ms=2000,
                spoken_text="Costs dropped 80%",
                props={"hero_value": -80, "hero_suffix": "%"},
            )
        ],
    )
    spec = build_scene_spec(tl, tmp_path, width=1080, height=1080, fps=30.0, beat_plan=plan)
    assert spec["aspect_ratio"] == "1:1"
    assert spec["safe_zone"]["bottom_pct"] == 20.0
    assert len(spec["beats"]) == 1
    assert spec["beats"][0]["type"] == "metric_chart"


# ---------------------------------------------------------------------------
# 4. Playwright Chromium Runtime Tests (fonts, zero net, determinism,
#    pixel diff, all 4 caption presets, all 8 beats, DOM non-overlap)
# ---------------------------------------------------------------------------

def _open_stage_page(pw, width: int, height: int):
    chrome_exe = _find_chromium_executable()
    launch_kwargs = {
        "headless": True,
        "args": [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu-sandbox",
            "--no-browser-gpu",
            "--disable-setuid-sandbox",
        ],
    }
    if chrome_exe:
        launch_kwargs["executable_path"] = chrome_exe
    browser = pw.chromium.launch(**launch_kwargs)
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    page = ctx.new_page()

    blocked_urls: list[str] = []

    def _route_handler(route):
        url = route.request.url
        if url.startswith(("file://", "data:", "blob:")):
            route.continue_()
        else:
            blocked_urls.append(url)
            route.abort()

    page.route("**/*", _route_handler)
    page.goto(SCENE_RUNTIME_HTML.as_uri(), wait_until="load")
    page.add_style_tag(content=_build_font_face_css())
    page.add_script_tag(content=load_motion_runtime_js())
    page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
    return browser, page, blocked_urls


def test_runtime_fonts_zero_network_determinism_and_caption_diff(tmp_path: Path) -> None:
    pw_mod = pytest.importorskip("playwright.sync_api")
    tl = _sample_timeline(style_id="klippo-gilded-talk", width=540, height=960)
    plan = BeatPlan(
        beats=[
            SceneBeat(
                beat_id="b1",
                type="metric_chart",
                start_ms=0,
                end_ms=2000,
                props={"hero_value": -80, "hero_suffix": "%", "delta_badge": "5× cheaper"},
            )
        ]
    )
    spec = build_scene_spec(tl, tmp_path, width=540, height=960, fps=30.0, beat_plan=plan)

    with pw_mod.sync_playwright() as pw:
        browser, page, blocked = _open_stage_page(pw, 540, 960)
        try:
            page.evaluate("([s, a]) => window.initScene(s, a)", [spec, {}])
            loaded_fonts = page.evaluate(
                """async () => {
                    await Promise.all([
                        document.fonts.load('700 32px "Inter"'),
                        document.fonts.load('400 32px "Anton"'),
                        document.fonts.load('400 32px "Instrument Serif"'),
                        document.fonts.load('italic 400 32px "Instrument Serif"'),
                    ]);
                    await document.fonts.ready;
                    return Array.from(document.fonts)
                        .filter(f => f.status === 'loaded')
                        .map(f => ({ family: f.family.replace(/"/g, ''), style: f.style }));
                }"""
            )
            loaded_families = {f["family"] for f in loaded_fonts}
            loaded_styles = {(f["family"], f["style"]) for f in loaded_fonts}
            for req in ("Inter", "Anton", "Instrument Serif"):
                assert req in loaded_families, f"Expected OFL font '{req}' loaded, got {loaded_fonts}"
            assert ("Instrument Serif", "italic") in loaded_styles, f"Expected italic Instrument Serif, got {loaded_fonts}"

            # Determinism: same frame rendered twice -> identical SHA-256 hash
            cam = evaluate_camera_rig([], 0.7, 30.0, 540, 960)
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [21, 0.7, {"camera": cam}])
            png_a = page.screenshot(type="png")
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [21, 0.7, {"camera": cam}])
            png_b = page.screenshot(type="png")
            assert hashlib.sha256(png_a).hexdigest() == hashlib.sha256(png_b).hexdigest()

            # Pixel diff across active word transition inside caption band (y in [76%, 87%])
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [6, 0.2, {"camera": cam}])
            png_w1 = page.screenshot(type="png")
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [24, 0.8, {"camera": cam}])
            png_w2 = page.screenshot(type="png")

            arr1 = np.array(Image.open(io.BytesIO(png_w1)).convert("RGB"))
            arr2 = np.array(Image.open(io.BytesIO(png_w2)).convert("RGB"))
            y0, y1 = int(960 * 0.76), int(960 * 0.87)
            band_diff = np.mean(np.abs(arr1[y0:y1].astype(np.float32) - arr2[y0:y1].astype(np.float32)))
            assert band_diff > 2.0, f"Expected clear pixel diff in caption band across word transition, got {band_diff}"

            assert blocked == [], f"Unexpected external network requests attempted: {blocked}"
        finally:
            browser.close()


@pytest.mark.parametrize("preset", VALID_CAPTION_PRESETS)
def test_runtime_all_4_caption_presets_render_cleanly(tmp_path: Path, preset: str) -> None:
    pw_mod = pytest.importorskip("playwright.sync_api")
    tl = _sample_timeline(width=540, height=960)
    spec = build_scene_spec(tl, tmp_path, width=540, height=960, fps=30.0, caption_preset=preset)
    with pw_mod.sync_playwright() as pw:
        browser, page, blocked = _open_stage_page(pw, 540, 960)
        try:
            page.evaluate("([s, a]) => window.initScene(s, a)", [spec, {}])
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [18, 0.6, {}])
            info = page.evaluate(
                """() => {
                    const cls = document.getElementById('layer-captions').className;
                    const words = document.querySelectorAll('.cap-word').length;
                    const pillOp = parseFloat(document.getElementById('active-pill').style.opacity || '0');
                    return { cls, words, pillOp };
                }"""
            )
            assert f"cap-preset-{preset}" in info["cls"]
            assert info["words"] == 4
            assert info["pillOp"] > 0.5
            assert blocked == []
        finally:
            browser.close()


@pytest.mark.parametrize("beat_type", BEAT_TYPES)
def test_runtime_all_8_beat_archetypes_render_cleanly(tmp_path: Path, beat_type: str) -> None:
    pw_mod = pytest.importorskip("playwright.sync_api")
    tl = _sample_timeline(width=540, height=960)
    plan = BeatPlan(
        beats=[
            SceneBeat(
                beat_id=f"beat_{beat_type}",
                type=beat_type,
                start_ms=0,
                end_ms=2000,
                spoken_text="Studio quality motion graphics.",
            )
        ]
    )
    spec = build_scene_spec(tl, tmp_path, width=540, height=960, fps=30.0, beat_plan=plan)
    with pw_mod.sync_playwright() as pw:
        browser, page, blocked = _open_stage_page(pw, 540, 960)
        try:
            page.evaluate("([s, a]) => window.initScene(s, a)", [spec, {}])
            page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [15, 0.5, {}])
            mounted_type = page.evaluate(
                "() => { const el = document.querySelector('[data-beat-type]'); return el ? el.getAttribute('data-beat-type') : null; }"
            )
            assert mounted_type == beat_type
            assert blocked == []
        finally:
            browser.close()


@pytest.mark.parametrize("dims", [(1080, 1920), (1080, 1080)])
def test_runtime_dom_non_overlap_invariant(tmp_path: Path, dims: tuple[int, int]) -> None:
    """Assert active beat graphics stay strictly ABOVE the caption band (beatBottom <= captionTop - 8)."""
    pw_mod = pytest.importorskip("playwright.sync_api")
    w, h = dims
    tl = _sample_timeline(width=w, height=h)
    with pw_mod.sync_playwright() as pw:
        browser, page, blocked = _open_stage_page(pw, w, h)
        try:
            for beat_type in BEAT_TYPES:
                plan = BeatPlan(
                    beats=[
                        SceneBeat(
                            beat_id=f"inv_{beat_type}",
                            type=beat_type,
                            start_ms=0,
                            end_ms=2000,
                            spoken_text="One shared clock with zero overlap.",
                        )
                    ]
                )
                spec = build_scene_spec(tl, tmp_path, width=w, height=h, fps=30.0, beat_plan=plan)
                page.evaluate("([s, a]) => window.initScene(s, a)", [spec, {}])
                page.evaluate("([i, t, p]) => window.renderSceneFrame(i, t, p)", [18, 0.6, {}])
                rects = page.evaluate(
                    """() => {
                        const beat = document.getElementById('beat-safe-box').getBoundingClientRect();
                        const cap = document.getElementById('caption-band').getBoundingClientRect();
                        return { beatBottom: beat.bottom, captionTop: cap.top };
                    }"""
                )
                assert rects["beatBottom"] <= rects["captionTop"] - 8, (
                    f"{beat_type} on {w}x{h} violates non-overlap: "
                    f"beatBottom={rects['beatBottom']:.1f} > captionTop-8={rects['captionTop'] - 8:.1f}"
                )
            assert blocked == []
        finally:
            browser.close()


# ---------------------------------------------------------------------------
# 5. End-to-End render_scene_graph() draft MP4 test
# ---------------------------------------------------------------------------

def test_render_scene_graph_end_to_end_draft_mp4(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    tl = _sample_timeline(style_id="klippo-paper-board", width=540, height=960)
    plan = BeatPlan(
        style_id="klippo-paper-board",
        aspect_ratio="9:16",
        beats=[
            SceneBeat(
                beat_id="b1",
                type="editorial_quote",
                start_ms=0,
                end_ms=1000,
                spoken_text="Costs dropped 80%",
                camera_hint={"move": "punch_in", "at_ms": 0, "to_scale": 1.1},
            )
        ],
    )
    spec = build_scene_spec(
        tl,
        tmp_path,
        width=540,
        height=960,
        fps=15.0,
        beat_plan=plan,
        environment="paper_drafting",
    )
    spec["duration_ms"] = 1000
    spec["force_size"] = True

    out_mp4 = tmp_path / "draft_unified.mp4"
    res = render_scene_graph(
        tmp_path,
        output_path=out_mp4,
        profile="draft",
        frame_format="jpeg",
        scene_spec=spec,
    )
    assert out_mp4.is_file()
    assert out_mp4.stat().st_size > 1000
    assert res["render_mode"] == "unified"
    assert res["width"] == 540
    assert res["height"] == 960
    assert res["frames"] == 15

    # Verify via ffprobe: playable H.264 yuv420p
    probe_proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_streams", "-show_format", str(out_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(probe_proc.stdout)
    vstream = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert vstream["codec_name"] == "h264"
    assert vstream["pix_fmt"] == "yuv420p"
    dur = float(info["format"]["duration"])
    assert 0.85 <= dur <= 1.25

    # Verify ZERO loose PNG frame files written anywhere in project_dir
    loose_pngs = list(tmp_path.rglob("frame_*.png"))
    assert loose_pngs == [], f"Unexpected loose PNG files found: {loose_pngs}"

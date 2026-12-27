"""Playwright verification tests for all 6 V2-upgraded Klippo HTML templates."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from klippo.graphics import (
    _build_font_face_css,
    _find_chromium_executable,
    get_template_path,
    load_motion_runtime_js,
)

ALL_TEMPLATES: tuple[str, ...] = (
    "hero_word_behind",
    "glass_callout_card",
    "chart_bars",
    "paper_board_scene",
    "editorial_cutout_scene",
    "poster_zine_scene",
)

SAMPLE_PROPS: dict[str, dict[str, Any]] = {
    "hero_word_behind": {
        "kicker": "Klippo Studio",
        "text": "BUILD",
        "color": "#F59E0B",
        "duration_s": 3.0,
    },
    "glass_callout_card": {
        "kicker": "BENCHMARK",
        "title": "Local render speed",
        "subtitle": "Zero cloud uploads required.",
        "badge": "FAST",
        "metric": 80,
        "metric_prefix": "-",
        "metric_suffix": "%",
        "metric_label": "COST",
        "progress": 80,
        "icon": "bolt",
        "accent": "#F59E0B",
        "duration_s": 3.0,
    },
    "chart_bars": {
        "kicker": "COST REDUCTION",
        "title": "Render spend dropped",
        "subtitle": "Measured across 30s reels",
        "hero_value": -80,
        "hero_suffix": "%",
        "delta_badge": "5x cheaper",
        "items": [
            {"label": "BEFORE", "value": 100},
            {"label": "AFTER", "value": 20},
        ],
        "highlight_index": 1,
        "accent": "#F59E0B",
        "duration_s": 3.0,
    },
    "paper_board_scene": {
        "kicker": "NOTEBOARD",
        "lead": "Edit shorts",
        "accent_word": "openly",
        "card_label": "KEY TAKEAWAY",
        "card_stat": "100%",
        "card_text": "One board, gliding camera, zero clutter.",
        "body_lines": ["Local fonts", "Spring physics", "Caption safe zone"],
        "accent_color": "#DC4A2D",
        "duration_s": 3.0,
    },
    "editorial_cutout_scene": {
        "tag": "DISPATCH",
        "date_label": "ISSUE 02",
        "headline": "From draft to final in",
        "accent_word": "410 days",
        "from_label": "DRAFT",
        "to_label": "FINAL",
        "counter_to": 410,
        "counter_label": "FRAMES",
        "stamp": "ARCHIVE",
        "accent_color": "#1D4ED8",
        "duration_s": 3.2,
    },
    "poster_zine_scene": {
        "tag": "SPECIAL EDITION",
        "headline": "BIG\nSTORY",
        "badge": "ISSUE 01",
        "footer": "Printed locally",
        "duration_s": 3.0,
    },
}


def _launch_args() -> dict[str, Any]:
    chrome_exe = _find_chromium_executable()
    kwargs: dict[str, Any] = {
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
        kwargs["executable_path"] = chrome_exe
    return kwargs


def _open_template_page(browser: Any, template_id: str, width: int, height: int):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
    )
    page = context.new_page()
    errors: list[str] = []
    blocked_external: list[str] = []

    page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
    page.on(
        "console",
        lambda msg: errors.append(f"console.{msg.type}: {msg.text}")
        if msg.type == "error"
        else None,
    )

    def _route(route: Any) -> None:
        url = route.request.url
        if url.startswith(("file://", "data:", "blob:")):
            route.continue_()
        else:
            blocked_external.append(url)
            route.abort()

    page.route("**/*", _route)
    tpl_path = get_template_path(template_id)
    page.goto(tpl_path.as_uri(), wait_until="load")
    font_css = _build_font_face_css()
    if font_css:
        page.add_style_tag(content=font_css)
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
    page.add_script_tag(content=load_motion_runtime_js())
    page.wait_for_function("typeof window.renderFrame === 'function'", timeout=5000)
    return context, page, errors, blocked_external


@pytest.mark.parametrize("template_id", ALL_TEMPLATES)
def test_v2_template_renders_cleanly_and_deterministically(template_id: str) -> None:
    pw = pytest.importorskip("playwright.sync_api")
    props = dict(SAMPLE_PROPS[template_id])
    props["__safe_zone"] = {"top_pct": 6, "bottom_pct": 22, "left_pct": 6, "right_pct": 6}
    props_json = json.dumps(props)
    transparent = template_id in {"hero_word_behind", "glass_callout_card", "chart_bars"}

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(**_launch_args())
        try:
            ctx, page, errors, blocked = _open_template_page(browser, template_id, 1080, 1920)
            try:
                assert page.evaluate("() => Boolean(window.KlippoMotion)") is True
                hashes_by_t: dict[float, str] = {}
                png_at_1_5: bytes = b""
                dom_at_1_5: str = ""
                for i, t_sec in enumerate((0.1, 0.6, 1.5, 2.5)):
                    page.evaluate(f"window.renderFrame({i}, {t_sec:.6f}, {props_json}, 42)")
                    png = page.screenshot(omit_background=transparent)
                    assert len(png) > 500
                    hashes_by_t[t_sec] = hashlib.sha256(png).hexdigest()
                    if t_sec == 1.5:
                        png_at_1_5 = png
                        dom_at_1_5 = page.evaluate("() => document.body.innerHTML")

                # Re-render 1.5s out of order and confirm determinism (exact DOM + identical pixels)
                page.evaluate(f"window.renderFrame(45, 1.500000, {props_json}, 42)")
                repeat_dom = page.evaluate("() => document.body.innerHTML")
                repeat_png = page.screenshot(omit_background=transparent)
                assert repeat_dom == dom_at_1_5, f"{template_id} DOM drifted on out-of-order render"
                if hashlib.sha256(repeat_png).hexdigest() != hashes_by_t[1.5]:
                    import io
                    import numpy as np
                    from PIL import Image

                    a = np.asarray(Image.open(io.BytesIO(png_at_1_5)), dtype=np.int16)
                    b = np.asarray(Image.open(io.BytesIO(repeat_png)), dtype=np.int16)
                    diff = np.abs(a - b)
                    nonzero_frac = float((diff.max(axis=2) > 0).mean())
                    mean_diff = float(diff.mean())
                    assert nonzero_frac < 1e-4 and mean_diff < 0.01, (
                        f"{template_id} non-deterministic pixels: "
                        f"nonzero_frac={nonzero_frac:.6f}, mean_diff={mean_diff:.6f}"
                    )
                assert not errors, f"{template_id} emitted JS errors: {errors}"
                assert not blocked, f"{template_id} attempted external requests: {blocked}"
            finally:
                ctx.close()
        finally:
            browser.close()


@pytest.mark.parametrize(
    ("aspect", "width", "height", "bottom_pct"),
    [
        ("1:1", 1080, 1080, 20),
        ("9:16", 1080, 1920, 22),
        ("16:9", 1920, 1080, 21),
    ],
)
def test_paper_board_ring_non_overlap_across_aspects(
    aspect: str, width: int, height: int, bottom_pct: int
) -> None:
    pw = pytest.importorskip("playwright.sync_api")
    props = dict(SAMPLE_PROPS["paper_board_scene"])
    props["__safe_zone"] = {
        "top_pct": 6,
        "bottom_pct": bottom_pct,
        "left_pct": 6,
        "right_pct": 6,
    }
    props_json = json.dumps(props)
    caption_safe_top = height * (1.0 - bottom_pct / 100.0)

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(**_launch_args())
        try:
            ctx, page, errors, _ = _open_template_page(browser, "paper_board_scene", width, height)
            try:
                for i, t_sec in enumerate((0.6, 1.5, 2.5)):
                    page.evaluate(f"window.renderFrame({i}, {t_sec:.6f}, {props_json}, 42)")
                    rects = page.evaluate(
                        """() => {
                            const h = document.getElementById('header-col').getBoundingClientRect();
                            const a = document.getElementById('accent-wrap').getBoundingClientRect();
                            const c = document.getElementById('card').getBoundingClientRect();
                            const r = document.getElementById('ring').getBoundingClientRect();
                            const u = document.getElementById('underline').getBoundingClientRect();
                            return {
                                headerBottom: Math.max(h.bottom, a.bottom + 8, u.bottom),
                                cardTop: c.top,
                                cardBottom: c.bottom,
                                ringTop: r.top,
                                ringBottom: r.bottom,
                            };
                        }"""
                    )
                    assert rects["ringBottom"] < caption_safe_top - 6, (
                        f"{aspect} t={t_sec}s: #ring bottom ({rects['ringBottom']:.1f}) "
                        f"must stay above captionSafeTop-6 ({caption_safe_top - 6:.1f})"
                    )
                    if aspect != "16:9":
                        assert rects["ringTop"] >= rects["headerBottom"], (
                            f"{aspect} t={t_sec}s: #ring top ({rects['ringTop']:.1f}) "
                            f"overlaps headerBottom ({rects['headerBottom']:.1f})"
                        )
                assert not errors, f"paper_board_scene ({aspect}) JS errors: {errors}"
            finally:
                ctx.close()
        finally:
            browser.close()


def test_chart_bars_preserves_bar_dom_identity_across_frames() -> None:
    pw = pytest.importorskip("playwright.sync_api")
    props = dict(SAMPLE_PROPS["chart_bars"])
    props_json = json.dumps(props)

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(**_launch_args())
        try:
            ctx, page, errors, _ = _open_template_page(browser, "chart_bars", 1080, 1920)
            try:
                page.evaluate(f"window.renderFrame(0, 0.100000, {props_json}, 42)")
                page.evaluate(
                    """() => {
                        window.__savedBars = Array.from(document.querySelectorAll('#bars .bar'));
                        window.__savedCols = Array.from(document.querySelectorAll('#bars .col'));
                    }"""
                )
                assert page.evaluate("() => window.__savedBars.length") == 2

                for i, t_sec in enumerate((0.2, 0.6, 1.5, 2.5), start=1):
                    page.evaluate(f"window.renderFrame({i}, {t_sec:.6f}, {props_json}, 42)")
                    same = page.evaluate(
                        """() => {
                            const curBars = Array.from(document.querySelectorAll('#bars .bar'));
                            const curCols = Array.from(document.querySelectorAll('#bars .col'));
                            return (
                                curBars.length === window.__savedBars.length &&
                                curCols.length === window.__savedCols.length &&
                                curBars.every((el, idx) => el === window.__savedBars[idx]) &&
                                curCols.every((el, idx) => el === window.__savedCols[idx])
                            );
                        }"""
                    )
                    assert same is True, f"chart_bars recreated bar DOM nodes at t={t_sec}s"
                assert not errors, f"chart_bars JS errors: {errors}"
            finally:
                ctx.close()
        finally:
            browser.close()

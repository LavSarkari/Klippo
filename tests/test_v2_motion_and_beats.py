"""Tests for Klippo V2 Motion Physics Engine, JS Parity, Beats Schema, and Styles."""

from __future__ import annotations

import math

import pytest

from klippo.beats import (
    BEAT_TYPES,
    VALID_SFX_TAGS,
    BeatPlan,
    BeatSfxCue,
    SceneBeat,
    default_safe_zone,
    plan_sfx_for_beat,
    suggest_beat_type,
    validate_beat_plan,
)
from klippo.graphics import load_motion_runtime_js
from klippo.motion import (
    SPRING_PRESETS,
    MotionConfig,
    anticipate_snap,
    motion_fx,
    spring_state,
    spring_value,
    spring_velocity,
    stagger_delay,
)
from klippo.styles import list_styles

VALID_CAPTION_PRESETS = {
    "editorial_pill",
    "serif_contrast",
    "kinetic_bold",
    "minimal_glass",
}


class TestSpringPhysics:
    @pytest.mark.parametrize(
        "name,stiffness,damping,mass",
        [
            ("underdamped", 260.0, 14.0, 1.0),
            ("critically_damped", 400.0, 40.0, 1.0),  # zeta == 40 / (2 * 20) == 1.0
            ("overdamped", 100.0, 35.0, 1.0),  # zeta == 35 / 20 == 1.75
        ],
    )
    def test_three_damping_regimes_boundary_and_convergence(
        self, name: str, stiffness: float, damping: float, mass: float
    ) -> None:
        from_val, to_val, v0 = -2.5, 4.0, 1.25
        x0, vel0 = spring_state(
            0.0,
            from_val=from_val,
            to_val=to_val,
            initial_velocity=v0,
            stiffness=stiffness,
            damping=damping,
            mass=mass,
        )
        assert x0 == pytest.approx(from_val, abs=1e-12), f"{name}: x(0)"
        assert vel0 == pytest.approx(v0, abs=1e-12), f"{name}: v(0)"

        x_neg, vel_neg = spring_state(
            -0.5,
            from_val=from_val,
            to_val=to_val,
            initial_velocity=v0,
            stiffness=stiffness,
            damping=damping,
            mass=mass,
        )
        assert x_neg == pytest.approx(from_val, abs=1e-12)
        assert vel_neg == pytest.approx(v0, abs=1e-12)

        x_end, vel_end = spring_state(
            10.0,
            from_val=from_val,
            to_val=to_val,
            initial_velocity=v0,
            stiffness=stiffness,
            damping=damping,
            mass=mass,
        )
        assert x_end == pytest.approx(to_val, abs=1e-4), f"{name}: convergence x(10)"
        assert vel_end == pytest.approx(0.0, abs=1e-3), f"{name}: convergence v(10)"

    @pytest.mark.parametrize(
        "stiffness,damping,mass",
        [
            (260.0, 14.0, 1.0),  # underdamped
            (400.0, 40.0, 1.0),  # critically damped
            (100.0, 35.0, 1.0),  # overdamped
        ],
    )
    def test_analytic_velocity_matches_central_finite_difference(
        self, stiffness: float, damping: float, mass: float
    ) -> None:
        h = 1e-5
        for t in (0.02, 0.08, 0.15, 0.35, 0.7):
            x_plus = spring_value(
                t + h,
                from_val=0.0,
                to_val=100.0,
                initial_velocity=15.0,
                stiffness=stiffness,
                damping=damping,
                mass=mass,
            )
            x_minus = spring_value(
                t - h,
                from_val=0.0,
                to_val=100.0,
                initial_velocity=15.0,
                stiffness=stiffness,
                damping=damping,
                mass=mass,
            )
            fd_vel = (x_plus - x_minus) / (2.0 * h)
            an_vel = spring_velocity(
                t,
                from_val=0.0,
                to_val=100.0,
                initial_velocity=15.0,
                stiffness=stiffness,
                damping=damping,
                mass=mass,
            )
            assert abs(an_vel - fd_vel) < 1e-3, (
                f"t={t}: analytic={an_vel}, fd={fd_vel}"
            )

    def test_all_six_spring_presets_defined_and_converge(self) -> None:
        expected = {"snappy", "bouncy", "heavy", "gentle", "editorial", "whip"}
        assert set(SPRING_PRESETS.keys()) == expected
        for preset in expected:
            assert spring_value(5.0, preset=preset) == pytest.approx(1.0, abs=1e-3)
            # Deterministic purity check
            assert spring_state(0.18, preset=preset) == spring_state(0.18, preset=preset)

    def test_anticipate_snap_phases(self) -> None:
        s_idle = anticipate_snap(0.05, delay=0.1, dip_duration=0.08, dip_amount=0.07)
        assert s_idle["phase"] == "idle"
        assert s_idle["value"] == 0.0

        s_ant = anticipate_snap(0.14, delay=0.1, dip_duration=0.08, dip_amount=0.07)
        assert s_ant["phase"] == "anticipation"
        assert s_ant["value"] < 0.0

        s_snap = anticipate_snap(0.22, delay=0.1, dip_duration=0.08, dip_amount=0.07, preset="bouncy")
        assert s_snap["phase"] == "snap"
        assert s_snap["velocity"] > 0.0

        s_done = anticipate_snap(5.0, delay=0.1, dip_duration=0.08, dip_amount=0.07, preset="snappy")
        assert s_done["phase"] == "done"
        assert s_done["value"] == pytest.approx(1.0, abs=1e-3)

    def test_motion_fx_threshold_and_area_conservation(self) -> None:
        idle = motion_fx(10.0, 5.0, 0.0)
        assert idle["active"] is False
        assert idle["blur_x"] == 0.0
        assert idle["blur_y"] == 0.0
        assert idle["scale_x"] * idle["scale_y"] == pytest.approx(1.0, abs=1e-9)

        fast = motion_fx(800.0, 0.0, 0.2)
        assert fast["active"] is True
        assert fast["blur_x"] == pytest.approx(min(18.0, 800.0 * 0.012), abs=1e-6)
        assert fast["blur_y"] == 0.0
        assert fast["scale_x"] > 1.0
        assert fast["scale_x"] * fast["scale_y"] == pytest.approx(1.0, abs=1e-9)

        clamped = motion_fx(50000.0, -50000.0, 10.0)
        assert clamped["blur_x"] == pytest.approx(18.0)
        assert clamped["blur_y"] == pytest.approx(18.0)
        assert clamped["scale_x"] <= 1.14 + 1e-9
        assert clamped["scale_x"] * clamped["scale_y"] == pytest.approx(1.0, abs=1e-9)

    def test_stagger_delay_curves(self) -> None:
        assert stagger_delay(0, base_delay=0.05, step=0.06) == pytest.approx(0.05)
        assert stagger_delay(2, base_delay=0.05, step=0.06, curve="linear") == pytest.approx(0.17)
        assert stagger_delay(3, curve="ease_out") < stagger_delay(3, curve="linear")
        assert stagger_delay(3, curve="ease_in") > stagger_delay(3, curve="linear")

    def test_motion_config_rejects_unknown_preset(self) -> None:
        with pytest.raises(ValueError, match="Unknown spring preset"):
            MotionConfig(preset="wobbly_nonexistent")


class TestBeatsAndArtDirection:
    def test_all_eight_beat_types_valid_in_plan(self) -> None:
        assert len(BEAT_TYPES) == 8
        beats = []
        for idx, btype in enumerate(BEAT_TYPES):
            b = SceneBeat(
                beat_id=f"b_{idx:02d}",
                type=btype,
                start_ms=idx * 2000,
                end_ms=(idx + 1) * 2000,
                spoken_text=f"Sample beat {btype}",
            )
            b.sfx = plan_sfx_for_beat(b)
            assert len(b.sfx) >= 1
            for cue in b.sfx:
                assert cue.tag in VALID_SFX_TAGS
            beats.append(b)

        plan = BeatPlan(
            style_id="klippo-depth-card",
            aspect_ratio="9:16",
            safe_zone=default_safe_zone("9:16"),
            beats=beats,
        )
        assert validate_beat_plan(plan) == []
        assert validate_beat_plan(plan.model_dump()) == []

    @pytest.mark.parametrize(
        "text,expected",
        [
            ("Our rendering costs dropped 80% in two weeks.", "metric_chart"),
            ("The old way took hours, the new way takes seconds.", "split_compare"),
            ("First transcribe, then cut silences, then render.", "step_flow"),
            ("Run uv sync and launch the MCP server.", "code_terminal"),
            ("From prototype to production in 410 days.", "map_journey"),
            ("THIS CHANGES EVERYTHING!", "headline_poster"),
            ("Consistency compounds quietly over time.", "editorial_quote"),
        ],
    )
    def test_suggest_beat_type(self, text: str, expected: str) -> None:
        assert suggest_beat_type(text) == expected

    def test_default_safe_zones_match_contracts(self) -> None:
        assert default_safe_zone("9:16").bottom_pct == pytest.approx(24.0)
        assert default_safe_zone("1:1").bottom_pct == pytest.approx(20.0)
        assert default_safe_zone("16:9").bottom_pct == pytest.approx(21.0)

    def test_validate_beat_plan_rejects_overlap_invalid_preset_and_bad_sfx(self) -> None:
        bad_dict = {
            "schema_version": "2.0",
            "style_id": "klippo-depth-card",
            "aspect_ratio": "9:16",
            "beats": [
                {
                    "beat_id": "b1",
                    "type": "metric_chart",
                    "start_ms": 0,
                    "end_ms": 2000,
                    "sfx": [{"tag": "laser_pew", "offset_ms": 0, "gain_db": -9.0}],
                },
                {
                    "beat_id": "b2",
                    "type": "unknown_type",
                    "start_ms": 1500,
                    "end_ms": 3000,
                    "motion": {"preset": "not_a_preset"},
                },
            ],
        }
        errors = validate_beat_plan(bad_dict)
        assert errors, "Expected validation errors"
        joined = " | ".join(errors)
        assert "not_a_preset" in joined

        bad_typed = BeatPlan(
            beats=[
                SceneBeat(
                    beat_id="b1",
                    type="metric_chart",
                    start_ms=0,
                    end_ms=2000,
                    sfx=[BeatSfxCue(tag="laser_pew")],
                ),
                SceneBeat(
                    beat_id="b2",
                    type="bogus_beat",
                    start_ms=1500,
                    end_ms=3000,
                ),
            ]
        )
        errors_typed = validate_beat_plan(bad_typed)
        joined_typed = " | ".join(errors_typed)
        assert "laser_pew" in joined_typed
        assert "bogus_beat" in joined_typed
        assert "Overlapping beats" in joined_typed


class TestStylesMotionMetadata:
    def test_all_ten_styles_have_valid_motion_and_caption_preset(self) -> None:
        styles = list_styles()
        assert len(styles) == 10
        required_motion_keys = {
            "preset",
            "hero_preset",
            "reveal",
            "stagger_ms",
            "motion_blur",
            "anticipation",
            "cadence_fps",
        }
        for s in styles:
            assert s["caption_preset"] in VALID_CAPTION_PRESETS, s["id"]
            assert isinstance(s["motion"], dict), s["id"]
            assert required_motion_keys.issubset(s["motion"].keys()), s["id"]
            # Validate through Pydantic MotionConfig
            cfg = MotionConfig.model_validate(s["motion"])
            assert cfg.preset in SPRING_PRESETS
            assert cfg.hero_preset in SPRING_PRESETS


class TestMotionJsParityInChromium:
    def test_motion_js_exists_and_matches_python_in_headless_chromium(self) -> None:
        js_code = load_motion_runtime_js()
        assert "KlippoMotion" in js_code

        pw = pytest.importorskip("playwright.sync_api")
        from klippo.graphics import _find_chromium_executable

        chrome_exe = _find_chromium_executable()
        launch_kwargs = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage", "--no-browser-gpu"],
        }
        if chrome_exe:
            launch_kwargs["executable_path"] = chrome_exe

        network_requests: list[str] = []
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            try:
                page = browser.new_page(viewport={"width": 1080, "height": 1920})
                page.route(
                    "**/*",
                    lambda route: (
                        network_requests.append(route.request.url),
                        route.abort(),
                    ),
                )
                page.set_content("<!doctype html><html><body></body></html>")
                page.add_script_tag(content=js_code)

                assert page.evaluate("typeof window.KlippoMotion === 'object'") is True
                assert network_requests == [], f"Unexpected network requests: {network_requests}"

                # Parity across all 6 presets
                for preset in SPRING_PRESETS:
                    for t in (0.0, 0.04, 0.12, 0.28, 0.65, 2.0):
                        py_val, py_vel = spring_state(t, from_val=-0.2, to_val=1.4, initial_velocity=0.5, preset=preset)
                        js_res = page.evaluate(
                            f"window.KlippoMotion.springState({t}, {{from: -0.2, to: 1.4, initialVelocity: 0.5, preset: '{preset}'}})"
                        )
                        assert abs(js_res["value"] - py_val) < 1e-5, f"{preset}@{t} val"
                        assert abs(js_res["velocity"] - py_vel) < 1e-5, f"{preset}@{t} vel"

                # Parity across all 3 explicit damping regimes
                for k, c, m in [(260.0, 14.0, 1.0), (400.0, 40.0, 1.0), (100.0, 35.0, 1.0)]:
                    for t in (0.03, 0.15, 0.5):
                        py_val, py_vel = spring_state(t, stiffness=k, damping=c, mass=m)
                        js_res = page.evaluate(
                            f"window.KlippoMotion.springState({t}, {{stiffness: {k}, damping: {c}, mass: {m}}})"
                        )
                        assert abs(js_res["value"] - py_val) < 1e-5
                        assert abs(js_res["velocity"] - py_vel) < 1e-5

                # Parity for anticipateSnap & motionFX
                py_as = anticipate_snap(0.14, delay=0.1, dip_duration=0.08, dip_amount=0.07)
                js_as = page.evaluate(
                    "window.KlippoMotion.anticipateSnap(0.14, {delay: 0.1, dipDuration: 0.08, dipAmount: 0.07})"
                )
                assert js_as["phase"] == py_as["phase"]
                assert abs(js_as["value"] - py_as["value"]) < 1e-5

                py_fx = motion_fx(950.0, 200.0, 0.1)
                js_fx = page.evaluate("window.KlippoMotion.motionFX(950.0, 200.0, 0.1)")
                assert js_fx["active"] == py_fx["active"]
                assert abs(js_fx["blurX"] - py_fx["blur_x"]) < 1e-5
                assert abs(js_fx["scaleX"] - py_fx["scale_x"]) < 1e-5
                assert abs(js_fx["scaleY"] - py_fx["scale_y"]) < 1e-5

                # ensureBlurFilter creates <svg id="klippo-fx-defs"> cleanly
                url = page.evaluate("window.KlippoMotion.ensureBlurFilter('test-blur', 4.5, 0.0)")
                assert url == "url(#test-blur)"
                assert page.evaluate("window.KlippoMotion.ensureBlurFilter('test-blur', 0, 0)") == "none"

                # clampToSafeZone prevents bottom caption overlap
                clamped = page.evaluate(
                    "window.KlippoMotion.clampToSafeZone({x: 100, y: 1500, width: 800, height: 300}, {top_pct: 6, bottom_pct: 24, left_pct: 6, right_pct: 6}, 1080, 1920)"
                )
                assert clamped["y"] + clamped["height"] <= 1920 * (1.0 - 0.24) + 1e-6

                # maskedRise returns clipPath & transform
                mr = page.evaluate("window.KlippoMotion.maskedRise(0.12, {direction: 'up', preset: 'editorial'})")
                assert mr["clipPath"].startswith("inset(")
                assert "translate3d(" in mr["transform"]
            finally:
                browser.close()

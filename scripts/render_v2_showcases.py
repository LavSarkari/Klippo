#!/usr/bin/env python3
"""Render real, playable Klippo V2 studio-grade showcase MP4s, contact sheets, and hero stills.

Uses Klippo's real Unified Scene Graph (`klippo.scene_graph.render_scene_graph`),
real declarative beats (`klippo.beats`), real CC0 synthesized SFX (`klippo.audio`),
and the real fixed `paper_board_scene.html` Tier 2 template.

Usage:
    uv run python scripts/render_v2_showcases.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from klippo.audio import synthesize_sfx_pack
from klippo.beats import (
    BeatPlan,
    BeatSfxCue,
    CameraHint,
    SceneBeat,
    default_safe_zone,
    plan_sfx_for_beat,
    validate_beat_plan,
)
from klippo.graphics import (
    _build_font_face_css,
    _find_chromium_executable,
    get_template_path,
    load_motion_runtime_js,
)
from klippo.models import (
    Canvas,
    CaptionClip,
    CaptionWord,
    StyleConfig,
    Timeline,
    Track,
)
from klippo.scene_graph import build_scene_spec, render_scene_graph

SHOWCASES_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "5f4d124f-808b-4b12-a4fb-dc99363d9f9b/showcases"
)


def _make_caption_clip(
    clip_id: str,
    text: str,
    start_ms: int,
    end_ms: int,
    accent_words: set[str],
) -> CaptionClip:
    tokens = [tok for tok in text.split() if tok]
    total_dur = max(100, end_ms - start_ms)
    step = total_dur / max(1, len(tokens))
    words: list[CaptionWord] = []
    for idx, tok in enumerate(tokens):
        clean = "".join(ch for ch in tok.lower() if ch.isalnum())
        w_start = int(round(start_ms + idx * step))
        w_end = int(round(start_ms + (idx + 1) * step))
        words.append(
            CaptionWord(
                word_id=f"{clip_id}_w{idx}",
                text=tok,
                start_ms=w_start,
                end_ms=max(w_start + 40, w_end),
                accent=(clean in accent_words),
            )
        )
    return CaptionClip(
        clip_id=clip_id,
        tl_start_ms=start_ms,
        tl_end_ms=end_ms,
        text=text,
        words=words,
    )


def _sfx_events_from_plan(plan: BeatPlan, sfx_paths: dict[str, Path]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for beat in plan.beats:
        cues = beat.sfx if beat.sfx else plan_sfx_for_beat(beat)
        for cue in cues:
            wav = sfx_paths.get(cue.tag)
            if wav is None or not wav.is_file():
                continue
            events.append(
                {
                    "tag": cue.tag,
                    "path": str(wav),
                    "start_ms": int(beat.start_ms + cue.offset_ms),
                    "gain_db": float(cue.gain_db),
                }
            )
    events.sort(key=lambda e: int(e["start_ms"]))
    return events


def _build_showcase_a_spec(project_dir: Path, sfx_paths: dict[str, Path]) -> dict[str, Any]:
    """Showcase A: 1080x1920 (9:16), dark_studio, serif_contrast kinetic captions."""
    b1 = SceneBeat(
        beat_id="a_beat_1",
        type="headline_poster",
        start_ms=0,
        end_ms=2000,
        spoken_text="One shared clock drives every frame.",
        layer="over_video",
        camera_hint=CameraHint(move="zoom_out", at_ms=0, to_scale=1.0, parallax=0.24),
        props={
            "kicker": "one shared clock",
            "headline": "KLIPPO\nV2",
            "stamp": "UNIFIED SCENE GRAPH",
            "accent_color": "#E5A93C",
        },
        sfx=[
            BeatSfxCue(tag="sub_boom", offset_ms=0, gain_db=-7.0),
            BeatSfxCue(tag="whoosh", offset_ms=1680, gain_db=-9.0),
        ],
    )
    b2 = SceneBeat(
        beat_id="a_beat_2",
        type="metric_chart",
        start_ms=2000,
        end_ms=4200,
        spoken_text="Render costs dropped 80 percent.",
        layer="over_video",
        camera_hint=CameraHint(move="punch_in", at_ms=2000, to_scale=1.10, parallax=0.28),
        props={
            "kicker": "COST REDUCTION",
            "title": "Render costs dropped",
            "hero_value": -80,
            "hero_suffix": "%",
            "delta_badge": "5× cheaper",
            "items": [
                {"label": "LEGACY", "value": 100},
                {"label": "CLOUD", "value": 72},
                {"label": "LOCAL", "value": 38},
                {"label": "V2 PIPE", "value": 20},
            ],
            "highlight_index": 3,
            "accent_color": "#E5A93C",
        },
        sfx=[
            BeatSfxCue(tag="whoosh", offset_ms=0, gain_db=-8.0),
            BeatSfxCue(tag="tick", offset_ms=240, gain_db=-12.0),
            BeatSfxCue(tag="pop", offset_ms=520, gain_db=-7.5),
        ],
    )
    b3 = SceneBeat(
        beat_id="a_beat_3",
        type="step_flow",
        start_ms=4200,
        end_ms=6000,
        spoken_text="Plan beats, apply springs, ship locally.",
        layer="over_video",
        camera_hint=CameraHint(move="glide", at_ms=4200, to_scale=1.06, parallax=0.22),
        props={
            "kicker": "THREE-STAGE PIPELINE",
            "steps": [
                {"num": "1", "title": "PLAN", "desc": "Per-beat direction"},
                {"num": "2", "title": "SPRING", "desc": "Damped physics"},
                {"num": "3", "title": "RENDER", "desc": "Local H.264 pipe"},
            ],
            "accent_color": "#E5A93C",
        },
        sfx=[
            BeatSfxCue(tag="pop", offset_ms=0, gain_db=-9.5),
            BeatSfxCue(tag="tick", offset_ms=240, gain_db=-12.5),
            BeatSfxCue(tag="pop", offset_ms=460, gain_db=-9.0),
        ],
    )

    plan = BeatPlan(
        style_id="klippo-gilded-talk",
        aspect_ratio="9:16",
        safe_zone=default_safe_zone("9:16"),
        beats=[b1, b2, b3],
    )
    errors = validate_beat_plan(plan)
    if errors:
        raise RuntimeError(f"Showcase A BeatPlan invalid: {errors}")

    caps = [
        _make_caption_clip(
            "a_cap_1",
            "One shared clock drives every frame.",
            80,
            1940,
            {"shared", "clock", "every"},
        ),
        _make_caption_clip(
            "a_cap_2",
            "Render costs dropped 80 percent.",
            2080,
            4140,
            {"dropped", "80", "percent"},
        ),
        _make_caption_clip(
            "a_cap_3",
            "Plan beats, apply springs, ship locally.",
            4280,
            5940,
            {"springs", "locally"},
        ),
    ]

    tl = Timeline(
        project_id="showcase_a_v2",
        name="showcase_a_v2_editorial_reel",
        created_at="2026-12-27T00:00:00Z",
        updated_at="2026-12-27T00:00:00Z",
        canvas=Canvas(width=1080, height=1920, fps=30.0, fps_num=30000, fps_den=1000),
        style=StyleConfig(
            style_id="klippo-gilded-talk",
            render_mode="unified",
            caption_preset="serif_contrast",
            seed=42,
        ),
        tracks=[
            Track(
                track_id="trk_caps",
                type="captions",
                clips=[c.model_dump() for c in caps],
            )
        ],
    )

    spec = build_scene_spec(
        tl,
        project_dir,
        width=1080,
        height=1920,
        fps=30.0,
        beat_plan=plan,
        caption_preset="serif_contrast",
        style_id="klippo-gilded-talk",
        environment="dark_studio",
    )
    spec["duration_ms"] = 6000
    spec["camera_keyframes"] = [
        {"move": "zoom_out", "at_ms": 0, "duration_ms": 1200, "from_scale": 1.15, "to_scale": 1.0},
        {"move": "whip", "at_ms": 1960, "duration_ms": 420, "direction": "left", "scale": 1.12, "distance_px": 220},
        {"move": "punch_in", "at_ms": 2080, "duration_ms": 420, "from_scale": 1.0, "to_scale": 1.07},
        {"move": "glide", "at_ms": 4200, "duration_ms": 1100, "scale": 1.05, "from_x": 0.46, "to_x": 0.54},
    ]
    spec["sfx_events"] = _sfx_events_from_plan(plan, sfx_paths)
    return spec


def _build_showcase_b_spec(project_dir: Path, sfx_paths: dict[str, Path]) -> dict[str, Any]:
    """Showcase B: 1080x1080 (1:1), paper_drafting, editorial_pill kinetic captions."""
    b1 = SceneBeat(
        beat_id="b_beat_1",
        type="split_compare",
        start_ms=0,
        end_ms=2000,
        spoken_text="Flat stickers vs. real spring physics.",
        layer="over_video",
        camera_hint=CameraHint(move="glide", at_ms=0, to_scale=1.04, parallax=0.22),
        props={
            "left_label": "BEFORE",
            "left_title": "Flat ASS",
            "left_detail": "Linear slides · hard outline · zero blur",
            "right_label": "AFTER",
            "right_title": "Spring HTML/SVG",
            "right_detail": "Damped physics · active pill · depth stage",
            "accent_color": "#DC4A2D",
        },
        sfx=[
            BeatSfxCue(tag="whoosh", offset_ms=0, gain_db=-8.5),
            BeatSfxCue(tag="hit", offset_ms=260, gain_db=-7.5),
        ],
    )
    b2 = SceneBeat(
        beat_id="b_beat_2",
        type="code_terminal",
        start_ms=2000,
        end_ms=4000,
        spoken_text="Deterministic frames, zero cloud needed.",
        layer="over_video",
        camera_hint=CameraHint(move="punch_in", at_ms=2000, to_scale=1.07, parallax=0.25),
        props={
            "filename": "klippo_v2_render.sh",
            "lines": [
                "$ uv run klippo render --unified",
                "  fonts: Inter · Anton · Instrument Serif",
                "  pipe:  Chromium → FFmpeg image2pipe",
                "  done:  zero cloud · zero loose PNGs",
            ],
            "badge": "✓ 100% deterministic local render",
            "accent_color": "#DC4A2D",
        },
        sfx=[
            BeatSfxCue(tag="shutter", offset_ms=0, gain_db=-9.0),
            BeatSfxCue(tag="tick", offset_ms=340, gain_db=-12.5),
            BeatSfxCue(tag="tick", offset_ms=680, gain_db=-13.5),
        ],
    )
    b3 = SceneBeat(
        beat_id="b_beat_3",
        type="callout_spotlight",
        start_ms=4000,
        end_ms=6000,
        spoken_text="Every beat stays clear of captions.",
        layer="over_video",
        camera_hint=CameraHint(move="glide", at_ms=4000, to_scale=1.03, parallax=0.20),
        props={
            "kicker": "SAFE-ZONE LOCKED",
            "title": "Zero overlap with captions.",
            "detail": "Every card, callout, and SVG leader line clamps cleanly above the caption reserve band.",
            "accent_color": "#DC4A2D",
        },
        sfx=[
            BeatSfxCue(tag="shutter", offset_ms=0, gain_db=-9.0),
            BeatSfxCue(tag="tick", offset_ms=240, gain_db=-12.0),
            BeatSfxCue(tag="pop", offset_ms=520, gain_db=-9.0),
        ],
    )

    plan = BeatPlan(
        style_id="klippo-paper-board",
        aspect_ratio="1:1",
        safe_zone=default_safe_zone("1:1"),
        beats=[b1, b2, b3],
    )
    errors = validate_beat_plan(plan)
    if errors:
        raise RuntimeError(f"Showcase B BeatPlan invalid: {errors}")

    caps = [
        _make_caption_clip(
            "b_cap_1",
            "Flat stickers vs. real spring physics.",
            80,
            1940,
            {"real", "spring", "physics"},
        ),
        _make_caption_clip(
            "b_cap_2",
            "Deterministic frames, zero cloud needed.",
            2080,
            3940,
            {"deterministic", "zero", "cloud"},
        ),
        _make_caption_clip(
            "b_cap_3",
            "Every beat stays clear of captions.",
            4080,
            5940,
            {"clear", "captions"},
        ),
    ]

    tl = Timeline(
        project_id="showcase_b_v2",
        name="showcase_b_v2_paper_board",
        created_at="2026-12-27T00:00:00Z",
        updated_at="2026-12-27T00:00:00Z",
        canvas=Canvas(width=1080, height=1080, fps=30.0, fps_num=30000, fps_den=1000),
        style=StyleConfig(
            style_id="klippo-paper-board",
            render_mode="unified",
            caption_preset="editorial_pill",
            seed=77,
        ),
        tracks=[
            Track(
                track_id="trk_caps",
                type="captions",
                clips=[c.model_dump() for c in caps],
            )
        ],
    )

    spec = build_scene_spec(
        tl,
        project_dir,
        width=1080,
        height=1080,
        fps=30.0,
        beat_plan=plan,
        caption_preset="editorial_pill",
        style_id="klippo-paper-board",
        environment="paper_drafting",
    )
    spec["duration_ms"] = 6000
    spec["camera_keyframes"] = [
        {"move": "glide", "at_ms": 0, "duration_ms": 1400, "scale": 1.04, "from_x": 0.48, "to_x": 0.52},
        {"move": "punch_in", "at_ms": 2000, "duration_ms": 380, "from_scale": 1.0, "to_scale": 1.06},
        {"move": "glide", "at_ms": 4000, "duration_ms": 1200, "scale": 1.03, "from_x": 0.52, "to_x": 0.48},
    ]
    spec["sfx_events"] = _sfx_events_from_plan(plan, sfx_paths)
    return spec


def _render_paper_board_fixed_png(out_png: Path) -> None:
    """Render standalone 1080x1080 verification frame of fixed paper_board_scene.html."""
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    tpl_path = get_template_path("paper_board_scene")
    props = {
        "kicker": "NOTEBOARD V2",
        "lead": "Edit shorts",
        "accent_word": "openly",
        "card_label": "KEY TAKEAWAY",
        "card_stat": "100%",
        "card_text": "One board, damped springs, zero red-ring overlap.",
        "body_lines": ["Local OFL fonts", "Spring physics", "Caption safe zone"],
        "accent_color": "#DC4A2D",
        "duration_s": 3.0,
        "__safe_zone": {
            "top_pct": 6,
            "bottom_pct": 20,
            "left_pct": 6,
            "right_pct": 6,
        },
    }
    props_json = json.dumps(props)
    font_css = _build_font_face_css()
    motion_js = load_motion_runtime_js()
    chrome_exe = _find_chromium_executable()
    launch_kwargs: dict[str, Any] = {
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

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        try:
            ctx = browser.new_context(viewport={"width": 1080, "height": 1080}, device_scale_factor=1)
            page = ctx.new_page()
            page.route(
                "**/*",
                lambda route: route.continue_()
                if route.request.url.startswith(("file://", "data:", "blob:"))
                else route.abort(),
            )
            page.goto(tpl_path.as_uri(), wait_until="load")
            if font_css:
                page.add_style_tag(content=font_css)
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            if motion_js:
                page.add_script_tag(content=motion_js)
            page.wait_for_function("typeof window.renderFrame === 'function'", timeout=5000)
            page.evaluate(f"window.renderFrame(45, 1.500000, {props_json}, 42)")
            page.screenshot(path=str(out_png), omit_background=False)
        finally:
            browser.close()


def _extract_still(ffmpeg: str, video_path: Path, timestamp_s: float, out_png: Path) -> None:
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{timestamp_s:.3f}",
        "-i", str(video_path),
        "-frames:v", "1",
        str(out_png),
    ]
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_png.is_file():
        raise RuntimeError(f"Failed to extract still at {timestamp_s}s: {proc.stderr.strip()}")


def _build_contact_sheet(
    ffmpeg: str,
    video_path: Path,
    timestamps_s: list[float],
    tile_w: int,
    tile_h: int,
    out_png: Path,
) -> None:
    """Create a 3x2 contact sheet from 6 explicit timestamps covering all beats & transitions."""
    assert len(timestamps_s) == 6
    inputs: list[str] = []
    filter_parts: list[str] = []
    for idx, ts in enumerate(timestamps_s):
        inputs.extend(["-ss", f"{ts:.3f}", "-i", str(video_path)])
        filter_parts.append(
            f"[{idx}:v]trim=end_frame=1,scale={tile_w}:{tile_h}:flags=lanczos,"
            f"drawtext=text='t={ts:.2f}s':x=18:y=18:fontsize=24:fontcolor=white:"
            f"box=1:boxcolor=black@0.58:boxborderw=8[t{idx}]"
        )
    layout = "0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0"
    inputs_lbl = "".join(f"[t{i}]" for i in range(6))
    filter_parts.append(f"{inputs_lbl}xstack=inputs=6:layout={layout}[grid]")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[grid]",
        "-frames:v", "1",
        str(out_png),
    ]
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_png.is_file():
        raise RuntimeError(f"Failed to build contact sheet {out_png}: {proc.stderr.strip()}")


def _ffprobe_summary(ffprobe: str, mp4_path: Path) -> dict[str, Any]:
    cmd = [
        ffprobe, "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {mp4_path}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    return {
        "file": str(mp4_path),
        "size_bytes": mp4_path.stat().st_size,
        "duration_s": round(float(data.get("format", {}).get("duration", 0.0)), 3),
        "video_codec": v_stream.get("codec_name"),
        "pix_fmt": v_stream.get("pix_fmt"),
        "width": v_stream.get("width"),
        "height": v_stream.get("height"),
        "r_frame_rate": v_stream.get("r_frame_rate"),
        "audio_codec": a_stream.get("codec_name"),
        "sample_rate": a_stream.get("sample_rate"),
        "channels": a_stream.get("channels"),
    }


def main() -> None:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("Both ffmpeg and ffprobe must be installed on PATH.")

    SHOWCASES_DIR.mkdir(parents=True, exist_ok=True)
    # Remove any accidental loose frame PNGs before starting
    for stray in SHOWCASES_DIR.glob("frame_*.png"):
        stray.unlink()

    with tempfile.TemporaryDirectory(prefix="klippo_v2_showcases_") as tmp_root:
        tmp_dir = Path(tmp_root)
        assets_dir = tmp_dir / "assets"
        sfx_info = synthesize_sfx_pack(assets_dir)
        sfx_paths: dict[str, Path] = {
            entry["tag"]: assets_dir / entry["path"]
            for entry in sfx_info["assets"]
        }

        proj_a = tmp_dir / "proj_a"
        proj_b = tmp_dir / "proj_b"
        proj_a.mkdir()
        proj_b.mkdir()

        out_a_mp4 = SHOWCASES_DIR / "showcase_a_v2_editorial_reel.mp4"
        out_b_mp4 = SHOWCASES_DIR / "showcase_b_v2_paper_board.mp4"
        out_b_tpl_png = SHOWCASES_DIR / "showcase_b_v2_template_fixed_1x1.png"
        out_a_sheet = SHOWCASES_DIR / "showcase_a_v2_contact_sheet.png"
        out_b_sheet = SHOWCASES_DIR / "showcase_b_v2_contact_sheet.png"
        out_a_hero = SHOWCASES_DIR / "showcase_a_v2_hero_chart.png"
        out_b_hero = SHOWCASES_DIR / "showcase_b_v2_hero_split.png"

        print("[1/5] Rendering Showcase A (1080x1920, 9:16, dark_studio, serif_contrast)...")
        spec_a = _build_showcase_a_spec(proj_a, sfx_paths)
        res_a = render_scene_graph(
            proj_a,
            output_path=out_a_mp4,
            profile="final",
            frame_format="jpeg",
            scene_spec=spec_a,
        )
        print(f"      -> {out_a_mp4.name} ({res_a['elapsed_sec']}s, {res_a['size_bytes']} bytes)")

        print("[2/5] Rendering Showcase B (1080x1080, 1:1, paper_drafting, editorial_pill)...")
        spec_b = _build_showcase_b_spec(proj_b, sfx_paths)
        res_b = render_scene_graph(
            proj_b,
            output_path=out_b_mp4,
            profile="final",
            frame_format="jpeg",
            scene_spec=spec_b,
        )
        print(f"      -> {out_b_mp4.name} ({res_b['elapsed_sec']}s, {res_b['size_bytes']} bytes)")

        print("[3/5] Rendering fixed paper_board_scene verification PNG (1080x1080)...")
        _render_paper_board_fixed_png(out_b_tpl_png)
        print(f"      -> {out_b_tpl_png.name} ({out_b_tpl_png.stat().st_size} bytes)")

        print("[4/5] Building 3x2 contact sheets & full-res hero stills...")
        _build_contact_sheet(ffmpeg, out_a_mp4, [0.45, 1.35, 2.08, 3.20, 4.45, 5.45], 405, 720, out_a_sheet)
        _build_contact_sheet(ffmpeg, out_b_mp4, [0.45, 1.35, 2.30, 3.35, 4.35, 5.45], 540, 540, out_b_sheet)
        _extract_still(ffmpeg, out_a_mp4, 3.20, out_a_hero)
        _extract_still(ffmpeg, out_b_mp4, 1.25, out_b_hero)

        print("[5/5] Running ffprobe verification...")
        summary = {
            "showcase_a": _ffprobe_summary(ffprobe, out_a_mp4),
            "showcase_b": _ffprobe_summary(ffprobe, out_b_mp4),
            "artifacts": {
                p.name: p.stat().st_size
                for p in (
                    out_a_mp4,
                    out_b_mp4,
                    out_b_tpl_png,
                    out_a_sheet,
                    out_b_sheet,
                    out_a_hero,
                    out_b_hero,
                )
            },
            "warnings": {
                "showcase_a": res_a.get("warnings", []),
                "showcase_b": res_b.get("warnings", []),
            },
        }
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

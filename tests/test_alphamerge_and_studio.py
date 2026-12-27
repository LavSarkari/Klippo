"""Tests for 3-layer alphamerge matte compositing and MCP App studio UI."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from klippo.project import apply_timeline_ops, create_project, import_media, load_timeline, _persist_timeline
from klippo.render import render_video
from klippo.server import klippo_studio_html, klippo_studio_open


def test_studio_html_resource_and_tool(tmp_path: Path) -> None:
    html = klippo_studio_html()
    assert "Klippo Studio" in html
    assert "tools/call" in html
    assert len(html.encode("utf-8")) < 1024 * 1024

    pdir = tmp_path / "studio_proj"
    create_project(str(pdir), "Studio Demo", aspect_ratio="9:16")
    resp = klippo_studio_open(str(pdir))
    assert resp["ok"] is True
    assert resp["data"]["name"] == "Studio Demo"


def test_three_layer_alphamerge_compositing(tmp_path: Path) -> None:
    """Verify background -> behind-subject graphic -> masked speaker composites via alphamerge."""
    pdir = tmp_path / "comp_proj"
    create_project(str(pdir), "Depth Comp", aspect_ratio="9:16", fps=30.0)

    # Synthetic 1s blue video
    src = tmp_path / "blue_bg.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x112244:s=540x960:r=30:d=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src),
        ],
        check=True, shell=False,
    )
    _, asset = import_media(str(pdir), str(src), mode="reference")

    # Synthetic grayscale matte: white circle in center (speaker foreground), black outside (background)
    matte_dir = pdir / ".cache" / "mattes"
    matte_dir.mkdir(parents=True, exist_ok=True)
    matte_png = tmp_path / "mask.png"
    m_img = Image.new("L", (540, 960), 0)
    ImageDraw.Draw(m_img).ellipse([170, 300, 370, 660], fill=255)
    m_img.save(matte_png)
    matte_mp4 = matte_dir / "ast_01_mask.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(matte_png), "-t", "1", "-r", "30",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(matte_mp4),
        ],
        check=True, shell=False,
    )

    # Bright red full-frame PNG graphic placed behind subject
    gfx_png = pdir / "media" / "red_behind.png"
    gfx_png.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (540, 960), (255, 0, 0, 255)).save(gfx_png)

    apply_timeline_ops(
        str(pdir), "add video clip",
        [{"op": "add_clip", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 1000}],
    )
    tl = load_timeline(pdir)
    tl.assets[0].matte_path = ".cache/mattes/ast_01_mask.mp4"
    from klippo.models import Track
    tl.tracks.append(
        Track(
            track_id="trk_gfx_behind",
            type="graphics",
            z_index=15,
            render_behind_subject=True,
            clips=[
                {
                    "clip_id": "gfx_01",
                    "overlay_path": "media/red_behind.png",
                    "tl_start_ms": 0,
                    "tl_end_ms": 1000,
                }
            ],
        )
    )
    _persist_timeline(pdir, tl, "attach matte and behind-subject graphic")

    res = render_video(str(pdir), profile="draft")
    out_mp4 = Path(res["artifact_path"])
    assert out_mp4.exists()

    # Sample frame at 0.5s and verify:
    # - Corner (background) is RED (graphic shows behind speaker)
    # - Center (masked speaker) is BLUE (speaker sits IN FRONT of graphic)
    probe_png = tmp_path / "check.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", "0.5", "-i", str(out_mp4), "-frames:v", "1", str(probe_png),
        ],
        check=True, shell=False,
    )
    with Image.open(probe_png).convert("RGB") as frame:
        corner = frame.getpixel((20, 20))
        center = frame.getpixel((270, 480))
    assert corner[0] > 180 and corner[2] < 80, f"Expected red background at corner, got {corner}"
    assert center[2] > 40 and center[0] < 80, f"Expected blue speaker at center, got {center}"


def test_graphics_behind_subject_graceful_fallback_without_matte(tmp_path: Path) -> None:
    pdir = tmp_path / "nomatte_proj"
    create_project(str(pdir), "No Matte", aspect_ratio="9:16", fps=30.0)
    src = tmp_path / "bg.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x112244:s=540x960:r=30:d=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src),
        ],
        check=True, shell=False,
    )
    _, asset = import_media(str(pdir), str(src), mode="reference")
    gfx_png = pdir / "media" / "ov.png"
    Image.new("RGBA", (540, 960), (0, 255, 0, 128)).save(gfx_png)
    apply_timeline_ops(
        str(pdir), "add video clip",
        [{"op": "add_clip", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 1000}],
    )
    tl = load_timeline(pdir)
    from klippo.models import Track
    tl.tracks.append(
        Track(
            track_id="trk_gfx_behind",
            type="graphics",
            z_index=15,
            render_behind_subject=True,
            clips=[{"clip_id": "gfx_01", "overlay_path": "media/ov.png", "tl_start_ms": 0, "tl_end_ms": 1000}],
        )
    )
    _persist_timeline(pdir, tl, "add behind-subject graphic without matte")
    res = render_video(str(pdir), profile="draft")
    assert Path(res["artifact_path"]).exists()
    assert any("no cached matte_path" in w for w in res["warnings"])

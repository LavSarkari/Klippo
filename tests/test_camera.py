"""Tests for deterministic FFmpeg camera moves: zoom_out, punch_in, head_lock, shake, whip, glide."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from klippo.camera import SUPPORTED_CAMERA_MOVES, build_camera_filters
from klippo.envelope import KlippoError
from klippo.project import apply_timeline_ops, create_project, import_media
from klippo.render import render_video


def test_supported_moves_and_filter_generation() -> None:
    assert set(SUPPORTED_CAMERA_MOVES) == {
        "zoom_out",
        "punch_in",
        "head_lock",
        "shake",
        "whip",
        "glide",
    }
    for move in SUPPORTED_CAMERA_MOVES:
        flts = build_camera_filters(
            [{"move": move, "at_ms": 0, "duration_ms": 400, "seed": 7}],
            540,
            960,
            "30000/1000",
            30.0,
        )
        assert len(flts) == 1
        assert "zoompan=" in flts[0]
        assert "s=540x960" in flts[0]


@pytest.mark.parametrize("move", SUPPORTED_CAMERA_MOVES)
def test_real_ffmpeg_render_each_camera_move(tmp_path: Path, move: str) -> None:
    src = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src),
        ],
        check=True,
        shell=False,
    )
    pdir = tmp_path / f"proj_{move}"
    create_project(str(pdir), f"Cam {move}", aspect_ratio="9:16", fps=30.0)
    _, asset = import_media(str(pdir), str(src), mode="reference")
    apply_timeline_ops(
        str(pdir),
        f"add clip with {move}",
        [
            {"op": "add_clip", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 1200},
            {"op": "set_camera_move", "move": move, "at_ms": 0, "duration_ms": 500, "seed": 42},
        ],
    )
    res = render_video(str(pdir), profile="draft")
    out = Path(res["artifact_path"])
    assert out.exists()
    assert res["width"] == 540
    assert res["height"] == 960
    assert res["size_bytes"] > 10_000


def test_invalid_camera_move_rejected(tmp_path: Path) -> None:
    pdir = tmp_path / "proj_bad"
    create_project(str(pdir), "Bad Cam", aspect_ratio="9:16")
    with pytest.raises(KlippoError):
        apply_timeline_ops(str(pdir), "bad", [{"op": "set_camera_move", "move": "barrel_roll"}])

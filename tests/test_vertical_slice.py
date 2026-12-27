"""Pytest vertical-slice suite for Klippo timeline invariants, security, undo/redo, and rendering."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from klippo.envelope import KlippoError, ensure_within
from klippo.models import (
    CaptionClip,
    CaptionWord,
    ColorGrade,
    MediaAsset,
    Timeline,
    Track,
    VideoClip,
    validate_timeline_invariants,
)
from klippo.project import (
    apply_timeline_ops,
    create_project,
    import_media,
    load_timeline,
    redo_history,
    undo_history,
)
from klippo.render import qa_inspect, render_video


def _make_synthetic_video(out_path: Path, duration_sec: int = 4) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=640x360:rate=30:duration={duration_sec}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate=48000:duration={duration_sec}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)
    return out_path


def _minimal_timeline(project_dir: Path) -> Timeline:
    return Timeline(
        project_id="proj_test",
        name="Test",
        created_at="2026-12-27T00:00:00Z",
        updated_at="2026-12-27T00:00:00Z",
        assets=[
            MediaAsset(
                asset_id="ast_01",
                path=str(project_dir / "media" / "clip.mp4"),
                sha256="0" * 64,
                duration_ms=5000,
                width=640,
                height=360,
                fps=30.0,
                has_audio=True,
            )
        ],
        tracks=[
            Track(track_id="trk_video_main", type="video", z_index=10, clips=[]),
            Track(track_id="trk_captions", type="captions", z_index=40, clips=[]),
        ],
    )


def test_invariant_rejects_overlapping_video_clips(tmp_path: Path) -> None:
    tl = _minimal_timeline(tmp_path)
    tl.tracks[0].clips = [
        VideoClip(
            clip_id="c1",
            asset_id="ast_01",
            tl_start_ms=0,
            tl_end_ms=2000,
            src_in_ms=0,
            src_out_ms=2000,
        ).model_dump(mode="json"),
        VideoClip(
            clip_id="c2",
            asset_id="ast_01",
            tl_start_ms=1500,
            tl_end_ms=3500,
            src_in_ms=0,
            src_out_ms=2000,
        ).model_dump(mode="json"),
    ]
    with pytest.raises(KlippoError) as exc_info:
        validate_timeline_invariants(tl)
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_invariant_rejects_src_out_exceeding_asset_duration(tmp_path: Path) -> None:
    tl = _minimal_timeline(tmp_path)
    tl.tracks[0].clips = [
        VideoClip(
            clip_id="c1",
            asset_id="ast_01",
            tl_start_ms=0,
            tl_end_ms=6000,
            src_in_ms=0,
            src_out_ms=6000,
        ).model_dump(mode="json")
    ]
    with pytest.raises(KlippoError) as exc_info:
        validate_timeline_invariants(tl)
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_invariant_rejects_duration_speed_mismatch(tmp_path: Path) -> None:
    tl = _minimal_timeline(tmp_path)
    tl.tracks[0].clips = [
        VideoClip(
            clip_id="c1",
            asset_id="ast_01",
            tl_start_ms=0,
            tl_end_ms=3000,
            src_in_ms=0,
            src_out_ms=2000,
            speed=1.0,
        ).model_dump(mode="json")
    ]
    with pytest.raises(KlippoError) as exc_info:
        validate_timeline_invariants(tl)
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_invariant_rejects_out_of_order_caption_words(tmp_path: Path) -> None:
    tl = _minimal_timeline(tmp_path)
    tl.tracks[1].clips = [
        CaptionClip(
            clip_id="cap_01",
            tl_start_ms=0,
            tl_end_ms=2000,
            words=[
                CaptionWord(word_id="w_1", text="hello", start_ms=500, end_ms=900),
                CaptionWord(word_id="w_2", text="world", start_ms=400, end_ms=800),
            ],
        ).model_dump(mode="json")
    ]
    with pytest.raises(KlippoError) as exc_info:
        validate_timeline_invariants(tl)
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_path_traversal_rejected(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")

    with pytest.raises(KlippoError) as exc_info:
        ensure_within(project_root, project_root / ".." / "secret.txt")
    assert exc_info.value.code == "PATH_DENIED"

    tl = _minimal_timeline(project_root)
    tl.tracks[0].clips = [
        VideoClip(
            clip_id="c1",
            asset_id="ast_01",
            tl_start_ms=0,
            tl_end_ms=2000,
            src_in_ms=0,
            src_out_ms=2000,
            color_grade=ColorGrade(lut_path="../../etc/passwd"),
        ).model_dump(mode="json")
    ]
    with pytest.raises(KlippoError) as exc_info2:
        validate_timeline_invariants(tl)
    assert exc_info2.value.code == "PATH_DENIED"


def test_undo_redo_and_expected_revision_guard(tmp_path: Path) -> None:
    src = _make_synthetic_video(tmp_path / "src.mp4", duration_sec=4)
    project_dir = tmp_path / "proj"

    tl0 = create_project(str(project_dir), "Undo Test", aspect_ratio="9:16", fps=30.0)
    assert tl0.revision == 0

    tl1, asset = import_media(str(project_dir), str(src))
    assert tl1.revision == 1

    # Dry run must not advance revision or persist clips
    dry_tl, _ = apply_timeline_ops(
        str(project_dir),
        "Dry run add",
        [{"op": "add_clip", "clip_id": "c1", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 3000}],
        dry_run=True,
    )
    assert dry_tl.revision == 1
    assert load_timeline(project_dir).duration_ms() == 0

    # Wrong expected_revision must fail
    with pytest.raises(KlippoError) as exc_info:
        apply_timeline_ops(
            str(project_dir),
            "Bad rev",
            [{"op": "add_clip", "asset_id": asset["asset_id"]}],
            expected_revision=99,
        )
    assert exc_info.value.code == "VALIDATION_ERROR"

    tl2, _ = apply_timeline_ops(
        str(project_dir),
        "Add clip and cut middle",
        [
            {"op": "add_clip", "clip_id": "c1", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 4000},
            {"op": "cut_ranges", "ranges": [{"start_ms": 1000, "end_ms": 2000}]},
        ],
        expected_revision=1,
    )
    assert tl2.revision == 2
    assert tl2.duration_ms() == 3000

    undone = undo_history(str(project_dir), steps=1)
    assert undone.revision == 1
    assert undone.duration_ms() == 0

    redone = redo_history(str(project_dir), steps=1)
    assert redone.revision == 2
    assert redone.duration_ms() == 3000

    with pytest.raises(KlippoError):
        redo_history(str(project_dir), steps=1)


def test_end_to_end_render_and_qa(tmp_path: Path) -> None:
    src = _make_synthetic_video(tmp_path / "talking.mp4", duration_sec=4)
    project_dir = tmp_path / "render_proj"

    create_project(str(project_dir), "Render Test", aspect_ratio="9:16", fps=30.0)
    _, asset = import_media(str(project_dir), str(src), mode="reference", role="primary")
    apply_timeline_ops(
        str(project_dir),
        "Trim, caption, and color grade",
        [
            {"op": "add_clip", "clip_id": "c1", "asset_id": asset["asset_id"], "src_in_ms": 0, "src_out_ms": 4000},
            {"op": "trim_clip", "clip_id": "c1", "src_in_ms": 500, "src_out_ms": 3000},
            {"op": "add_caption_block", "tl_start_ms": 100, "tl_end_ms": 2200, "text": "Hello Klippo"},
            {"op": "set_color_grade", "clip_id": "c1", "contrast": 1.05, "saturation": 1.1},
        ],
    )

    res = render_video(str(project_dir), profile="draft", target_lufs=-14.0)
    out_mp4 = Path(res["artifact_path"])
    assert out_mp4.exists() and out_mp4.stat().st_size > 0
    assert res["width"] == 540
    assert res["height"] == 960

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(out_mp4)],
        check=True,
        capture_output=True,
        text=True,
    )
    info = json.loads(probe.stdout)
    vstream = next(s for s in info["streams"] if s["codec_type"] == "video")
    astream = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert vstream["codec_name"] == "h264"
    assert vstream["pix_fmt"] == "yuv420p"
    assert astream["codec_name"] == "aac"
    dur_ms = int(round(float(info["format"]["duration"]) * 1000))
    assert abs(dur_ms - 2500) <= 300

    qa = qa_inspect(str(project_dir))
    assert qa["frames"]
    assert all(c["status"] != "fail" for c in qa["checks"])

"""Tests for Phase 1.5 (rational FPS, jobs) and Phase 2 (transcripts, VAD, cleanup, karaoke)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from klippo.captions import generate_captions_from_transcript
from klippo.envelope import KlippoError
from klippo.intel import detect_silences, plan_cleanup
from klippo.jobs import cancel_job, create_job, get_job_status, update_job
from klippo.models import Canvas, CaptionClip, CaptionWord
from klippo.project import apply_timeline_ops, create_project, import_media
from klippo.render import _write_ass_file
from klippo.transcribe import read_transcript


def test_canvas_rational_fps() -> None:
    c = Canvas(fps=29.97, fps_num=30000, fps_den=1001)
    assert c.rational_fps() == "30000/1001"


def test_job_manifest_lifecycle_and_reconcile(tmp_path: Path) -> None:
    j = create_job(tmp_path, kind="render", stage="starting")
    assert j["status"] == "queued"
    u = update_job(tmp_path, j["job_id"], status="running", progress=0.5, stage="encoding")
    assert u["progress"] == 0.5
    s = get_job_status(tmp_path, j["job_id"])
    assert s["status"] == "running"

    # Non-existent PID should reconcile to failed
    update_job(tmp_path, j["job_id"], pid=999999)
    reconciled = get_job_status(tmp_path, j["job_id"])
    assert reconciled["status"] == "failed"

    j2 = create_job(tmp_path, kind="transcribe")
    c = cancel_job(tmp_path, j2["job_id"])
    assert c["status"] == "cancelled"


def test_ass_karaoke_kf_tags(tmp_path: Path) -> None:
    out = tmp_path / "karaoke.ass"
    cap = CaptionClip(
        clip_id="cap_01",
        tl_start_ms=0,
        tl_end_ms=900,
        words=[
            CaptionWord(word_id="w_0001", text="Hello", start_ms=0, end_ms=400),
            CaptionWord(word_id="w_0002", text="world", start_ms=400, end_ms=900),
        ],
    )
    _write_ass_file(out, 1080, 1920, [cap], "DejaVu Sans")
    txt = out.read_text(encoding="utf-8")
    assert "{\\kf40}Hello {\\kf50}world" in txt


def test_silence_detect_ffmpeg_fallback_and_cleanup_plan(tmp_path: Path) -> None:
    # Build a 4s clip: 1s tone -> 2s silence -> 1s tone
    wav = tmp_path / "speech_gap.wav"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=48000:cl=mono:d=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1",
        "-filter_complex",
        "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
        "-map",
        "[a]",
        str(wav),
    ]
    subprocess.run(cmd, check=True, shell=False)

    sil = detect_silences(wav, 4000, min_silence_ms=350, speech_pad_ms=100)
    assert sil["removable_silence_ms"] >= 1500
    assert any(sp["kind"] == "silence" for sp in sil["spans"])

    # Project + fake transcript for filler & retake detection + caption generation
    pdir = tmp_path / "proj"
    create_project(str(pdir), "P2 Test", aspect_ratio="9:16", fps=30.0)
    _, asset = import_media(str(pdir), str(wav), mode="reference", role="primary")
    aid = asset["asset_id"]

    tdir = pdir / "transcripts"
    tdir.mkdir(parents=True, exist_ok=True)
    transcript = {
        "schema_version": "1.0",
        "asset_id": aid,
        "language": "en",
        "words": [
            {"word_id": "w_0001", "text": "we", "start_ms": 0, "end_ms": 150},
            {"word_id": "w_0002", "text": "build", "start_ms": 150, "end_ms": 300},
            {"word_id": "w_0003", "text": "fast", "start_ms": 300, "end_ms": 450},
            {"word_id": "w_0004", "text": "um", "start_ms": 450, "end_ms": 600},
            {"word_id": "w_0005", "text": "we", "start_ms": 650, "end_ms": 800},
            {"word_id": "w_0006", "text": "build", "start_ms": 800, "end_ms": 950},
            {"word_id": "w_0007", "text": "fast", "start_ms": 950, "end_ms": 1100},
        ],
    }
    (tdir / f"{aid}.json").write_text(json.dumps(transcript), encoding="utf-8")

    # Paginated transcript read
    page = read_transcript(pdir, aid, offset_word=0, limit_words=3, fmt="compact")
    assert page["returned_words"] == 3
    assert page["total_words"] == 7
    assert "[w_0001 0-150ms] we" in page["text"]

    # Dry-run cleanup plan detects silence + filler + retake
    plan = plan_cleanup(pdir, aid, remove_silences=True, remove_fillers=True, detect_retakes=True)
    reasons = "+".join(r["reason"] for r in plan["removed_ranges"])
    assert "silence" in reasons
    assert "retake" in reasons
    assert plan["time_saved_ms"] > 1500

    # Caption generation maps words onto active video clip
    apply_timeline_ops(
        str(pdir),
        "add audio-only clip for mapping",
        [{"op": "add_clip", "asset_id": aid, "src_in_ms": 0, "src_out_ms": 1200}],
    )
    cap_res = generate_captions_from_transcript(pdir, aid, max_words=3, uppercase=True)
    assert cap_res["caption_blocks_added"] == 3
    assert cap_res["words_mapped"] == 7


def test_transcribe_missing_dep_clean_error(tmp_path: Path) -> None:
    pdir = tmp_path / "proj"
    create_project(str(pdir), "No ASR", aspect_ratio="9:16")
    # Raises DEPENDENCY_MISSING if faster-whisper not installed, otherwise NOT_FOUND
    with pytest.raises(KlippoError) as exc:
        from klippo.transcribe import transcribe_asset

        transcribe_asset(pdir, "ast_missing")
    assert exc.value.code in ("DEPENDENCY_MISSING", "NOT_FOUND")

"""Tests for Klippo v0.3.0 features: typing SFX, YouTube fetch validation, media analyze, and help."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from klippo.envelope import KlippoError
from klippo.ingest import validate_youtube_url
from klippo.server import (
    klippo_audio_synth_typing,
    klippo_help,
    klippo_media_analyze,
    klippo_project_create,
    klippo_youtube_fetch,
)


def _write_test_wav(path: Path, duration_sec: float = 1.5, sample_rate: int = 16000) -> Path:
    n_samples = int(duration_sec * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sample_rate
            # Tone bursts separated by silence so silence detection sees activity
            amp = 12000 if (0.1 <= t <= 0.6 or 1.0 <= t <= 1.35) else 0
            sample = int(amp * math.sin(2 * math.pi * 440.0 * t))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return path


def test_validate_youtube_url_accepts_supported_hosts():
    assert "youtube.com" in validate_youtube_url("https://www.youtube.com/watch?v=abc123")
    assert "youtu.be" in validate_youtube_url("https://youtu.be/abc123")
    assert "youtube.com" in validate_youtube_url("https://youtube.com/shorts/igriiEFPcCM")


def test_validate_youtube_url_rejects_invalid_and_ssrf():
    for bad in [
        "",
        "--exec=id",
        "file:///etc/passwd",
        "ftp://youtube.com/watch?v=1",
        "https://example.com/watch?v=1",
        "http://127.0.0.1:8080/video",
    ]:
        try:
            validate_youtube_url(bad)
            raise AssertionError(f"Expected KlippoError for {bad!r}")
        except KlippoError as exc:
            assert exc.code == "VALIDATION_ERROR"


def test_klippo_youtube_fetch_rejects_bad_url_and_mode(tmp_path: Path):
    res_url = klippo_youtube_fetch("https://evil.example/video", str(tmp_path))
    assert res_url["ok"] is False
    assert res_url["error"]["code"] == "VALIDATION_ERROR"

    res_mode = klippo_youtube_fetch(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        str(tmp_path),
        mode="invalid_mode",
    )
    assert res_mode["ok"] is False
    assert res_mode["error"]["code"] == "VALIDATION_ERROR"


def test_klippo_audio_synth_typing_creates_wav_and_blocks_escape(tmp_path: Path):
    proj = tmp_path / "proj"
    created = klippo_project_create(str(proj), "Typing Test", aspect_ratio="16:9", fps=24)
    assert created["ok"] is True

    res = klippo_audio_synth_typing(
        str(proj),
        timestamps_ms=[100, 180, 260, 350],
        total_duration_ms=800,
        output_name="clicks.wav",
        enter_ms=520,
    )
    assert res["ok"] is True
    wav_path = Path(res["data"]["path"])
    assert wav_path.is_file()
    assert wav_path.parent == (proj / "media").resolve()
    assert res["data"]["key_count"] == 4
    assert res["data"]["duration_ms"] == 800

    # Path traversal outside <project_dir>/media/ must fail
    bad = klippo_audio_synth_typing(
        str(proj),
        timestamps_ms=[100],
        total_duration_ms=300,
        output_name="../escape.wav",
    )
    assert bad["ok"] is False


def test_klippo_media_analyze_local_wav(tmp_path: Path):
    proj = tmp_path / "proj"
    created = klippo_project_create(str(proj), "Analyze Test", aspect_ratio="9:16", fps=30)
    assert created["ok"] is True

    wav_file = _write_test_wav(tmp_path / "sample.wav", duration_sec=1.5)
    res = klippo_media_analyze(str(proj), str(wav_file), run_transcribe=False)
    assert res["ok"] is True
    data = res["data"]
    assert data["duration_ms"] >= 1400
    assert data["word_count"] == 0
    assert "pace_label" in data
    assert "silence_ratio" in data

    missing = klippo_media_analyze(str(proj), str(tmp_path / "nope.mp3"), run_transcribe=False)
    assert missing["ok"] is False
    assert missing["error"]["code"] == "NOT_FOUND"


def test_klippo_help_v030():
    overview = klippo_help("overview")
    assert overview["ok"] is True
    assert overview["data"]["version"] == "0.3.0"

    yt = klippo_help("youtube_repurpose")
    assert yt["ok"] is True
    assert "youtube" in yt["summary"].lower() or "youtube" in str(yt["data"]).lower()

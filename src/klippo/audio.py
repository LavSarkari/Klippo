"""Audio processing: pure-Python CC0 SFX synthesis, catalog, ducking, and LUFS measurement.

Uses deterministic synthesis for starter SFX so Klippo carries zero third-party
audio licensing risk, and supports a pluggable ``assets/catalog.json`` for
user-added CC0 packs (e.g., Freesound CC0, Kenney.nl, OpenGameArt).
"""

from __future__ import annotations

import json
import math
import random
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError

_SAMPLE_RATE = 48000
_PEAK_NORM_LINEAR = 10.0 ** (-1.0 / 20.0)  # -1.0 dBFS
_LUFS_I_RE = re.compile(r"I:\s*(-?[0-9.]+)\s*LUFS")
_LUFS_LRA_RE = re.compile(r"LRA:\s*(-?[0-9.]+)\s*LU")
_PEAK_RE = re.compile(r"Peak:\s*(-?[0-9.]+)\s*dBFS")


def _normalize_and_fade(samples: list[float], fade_ms: float = 4.0) -> list[float]:
    if not samples:
        return samples
    # Remove DC offset
    mean = sum(samples) / len(samples)
    centered = [s - mean for s in samples]
    # Short fade-in/out envelope to prevent clicks
    fade_n = max(1, min(len(centered) // 4, int(round(_SAMPLE_RATE * fade_ms / 1000.0))))
    for i in range(fade_n):
        ramp = 0.5 * (1.0 - math.cos(math.pi * (i / fade_n)))
        centered[i] *= ramp
        centered[-(i + 1)] *= ramp
    peak = max((abs(s) for s in centered), default=0.0)
    if peak > 1e-6:
        gain = _PEAK_NORM_LINEAR / peak
        centered = [s * gain for s in centered]
    return centered


def _soft_clip(x: float, drive: float = 1.4) -> float:
    return math.tanh(x * drive)


def _write_mono_wav(path: Path, samples: list[float], sample_rate: int = _SAMPLE_RATE) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = bytearray()
    for s in samples:
        clamped = max(-1.0, min(1.0, s))
        val = int(round(clamped * 32767.0))
        pcm.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return int(round(len(samples) * 1000.0 / sample_rate))


def _bandpass_sweep(
    noise: list[float],
    alphas_lo: list[float],
    alphas_hi: list[float],
) -> list[float]:
    """Two-stage sweeping bandpass filter (HP via LP subtraction + LP)."""
    out: list[float] = []
    lp1 = 0.0
    lp2 = 0.0
    for x, alo, ahi in zip(noise, alphas_lo, alphas_hi):
        lp1 = lp1 + alo * (x - lp1)
        lp2 = lp2 + ahi * (x - lp2)
        out.append(lp2 - lp1)
    return out


def _synth_whoosh(duration_s: float = 0.36, seed: int = 11) -> list[float]:
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    noise = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    ts = [i / max(1, n - 1) for i in range(n)]
    # Bandpass air sweep rising to center and relaxing outward
    a_lo = [0.01 + 0.14 * (math.sin(math.pi * t) ** 2.0) for t in ts]
    a_hi = [0.08 + 0.52 * (math.sin(math.pi * t) ** 1.4) for t in ts]
    air = _bandpass_sweep(noise, a_lo, a_hi)
    # Secondary darker body layer for fullness
    out: list[float] = []
    sub_lp = 0.0
    phase = 0.0
    for i, t in enumerate(ts):
        env = math.sin(math.pi * t) ** 1.65
        sub_lp = sub_lp + (0.015 + 0.06 * math.sin(math.pi * t)) * (noise[i] - sub_lp)
        freq = 120.0 + 180.0 * math.sin(math.pi * t)
        phase += 2.0 * math.pi * freq / _SAMPLE_RATE
        tonal = math.sin(phase) * 0.10 * (math.sin(math.pi * t) ** 2.2)
        out.append((air[i] * 0.85 + sub_lp * 0.55 + tonal) * env)
    return _normalize_and_fade(out, fade_ms=6.0)


def _synth_pop(duration_s: float = 0.13, seed: int = 17) -> list[float]:
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    out: list[float] = []
    phase1 = 0.0
    phase2 = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq = 640.0 * math.exp(-4.2 * t) + 135.0
        phase1 += 2.0 * math.pi * freq / _SAMPLE_RATE
        phase2 += 2.0 * math.pi * (freq * 2.02) / _SAMPLE_RATE
        env = (1.0 - math.exp(-t * 65.0)) * math.exp(-t * 14.5)
        body = math.sin(phase1) * 0.78 + math.sin(phase2) * 0.22 * math.exp(-t * 10.0)
        click = rng.uniform(-1.0, 1.0) * math.exp(-t * 85.0) * 0.18
        out.append(_soft_clip(body * env + click, 1.25))
    return _normalize_and_fade(out, fade_ms=2.0)


def _synth_hit(duration_s: float = 0.38, seed: int = 23) -> list[float]:
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    out: list[float] = []
    phase_sub = 0.0
    phase_mid = 0.0
    lp = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq_sub = 190.0 * math.exp(-5.0 * t) + 42.0
        freq_mid = 340.0 * math.exp(-6.5 * t) + 92.0
        phase_sub += 2.0 * math.pi * freq_sub / _SAMPLE_RATE
        phase_mid += 2.0 * math.pi * freq_mid / _SAMPLE_RATE
        sub = math.sin(phase_sub) * math.exp(-t * 6.0)
        mid = math.sin(phase_mid) * math.exp(-t * 13.0) * 0.38
        lp = lp + 0.35 * (rng.uniform(-1.0, 1.0) - lp)
        snap = lp * math.exp(-t * 48.0) * 0.55
        out.append(_soft_clip(sub * 0.85 + mid + snap, 1.6))
    return _normalize_and_fade(out, fade_ms=2.0)


def _synth_riser(duration_s: float = 0.85, seed: int = 37) -> list[float]:
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    noise = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    ts = [i / max(1, n - 1) for i in range(n)]
    a_lo = [0.008 + 0.18 * (t ** 1.8) for t in ts]
    a_hi = [0.04 + 0.65 * (t ** 1.3) for t in ts]
    sweep = _bandpass_sweep(noise, a_lo, a_hi)
    out: list[float] = []
    p1 = 0.0
    p2 = 0.0
    p3 = 0.0
    for i, t in enumerate(ts):
        base = 95.0 * (2.0 ** (2.6 * t))
        p1 += 2.0 * math.pi * base / _SAMPLE_RATE
        p2 += 2.0 * math.pi * (base * 1.498) / _SAMPLE_RATE  # rising fifth
        p3 += 2.0 * math.pi * (base * 2.0) / _SAMPLE_RATE  # octave shimmer
        tonal = (math.sin(p1) * 0.28 + math.sin(p2) * 0.18 + math.sin(p3) * 0.12)
        env = (t ** 2.15) * (1.0 - max(0.0, (t - 0.95) / 0.05))
        out.append(_soft_clip((tonal + sweep[i] * 0.65) * env, 1.2))
    return _normalize_and_fade(out, fade_ms=5.0)


def _synth_tick(duration_s: float = 0.055, seed: int = 41) -> list[float]:
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    out: list[float] = []
    for i in range(n):
        t = i / max(1, n - 1)
        sec = i / _SAMPLE_RATE
        tone = (
            math.sin(2.0 * math.pi * 1720.0 * sec) * 0.65
            + math.sin(2.0 * math.pi * 3440.0 * sec) * 0.28
        )
        click = rng.uniform(-1.0, 1.0) * math.exp(-t * 95.0) * 0.35
        env = math.exp(-t * 26.0)
        out.append(tone * env + click)
    return _normalize_and_fade(out, fade_ms=1.0)


def _synth_shutter(duration_s: float = 0.18, seed: int = 53) -> list[float]:
    """Dual-curtain mechanical camera shutter click with damped metallic tail."""
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    out: list[float] = []
    lp = 0.0
    for i in range(n):
        sec = i / _SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        lp = lp + 0.42 * (white - lp)
        # First curtain at 0 ms, second curtain snap at 55 ms
        e1 = math.exp(-max(0.0, sec) * 210.0)
        e2 = math.exp(-max(0.0, sec - 0.055) * 185.0) if sec >= 0.055 else 0.0
        mech = (
            math.sin(2.0 * math.pi * 2450.0 * sec) * 0.22 * e1
            + math.sin(2.0 * math.pi * 1880.0 * (sec - 0.055)) * 0.28 * e2
            + math.sin(2.0 * math.pi * 420.0 * sec) * 0.30 * e1
        )
        burst = lp * (e1 * 0.85 + e2 * 0.95)
        out.append(_soft_clip(burst + mech, 1.35))
    return _normalize_and_fade(out, fade_ms=1.5)


def _synth_sub_boom(duration_s: float = 1.15, seed: int = 71) -> list[float]:
    """Cinematic sub-bass impact drop (110 Hz -> 32 Hz) with warm harmonic layer."""
    rng = random.Random(seed)
    n = int(_SAMPLE_RATE * duration_s)
    out: list[float] = []
    p_sub = 0.0
    p_h2 = 0.0
    lp = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq = 112.0 * math.exp(-5.4 * t) + 32.0
        p_sub += 2.0 * math.pi * freq / _SAMPLE_RATE
        p_h2 += 2.0 * math.pi * (freq * 2.0) / _SAMPLE_RATE
        env = (1.0 - math.exp(-t * 90.0)) * math.exp(-t * 3.1)
        sub = math.sin(p_sub) * env
        warm = math.sin(p_h2) * math.exp(-t * 6.5) * 0.24
        lp = lp + 0.045 * (rng.uniform(-1.0, 1.0) - lp)
        air = lp * math.exp(-t * 4.5) * 0.35
        out.append(_soft_clip(sub + warm + air, 1.55))
    return _normalize_and_fade(out, fade_ms=4.0)


def synthesize_sfx_pack(assets_dir: str | Path) -> dict[str, Any]:
    """Generate Klippo's 7 layered, zero-license-risk starter SFX WAVs and catalog.json."""
    adir = Path(assets_dir).expanduser().resolve()
    sfx_dir = adir / "sfx"
    specs = [
        ("sfx_whoosh", "whoosh.wav", "transition", "whoosh", _synth_whoosh()),
        ("sfx_pop", "pop.wav", "ui", "pop", _synth_pop()),
        ("sfx_hit", "hit.wav", "impact", "hit", _synth_hit()),
        ("sfx_riser", "riser.wav", "tension", "riser", _synth_riser()),
        ("sfx_tick", "tick.wav", "ui", "tick", _synth_tick()),
        ("sfx_shutter", "shutter.wav", "camera", "shutter", _synth_shutter()),
        ("sfx_sub_boom", "sub_boom.wav", "impact", "sub_boom", _synth_sub_boom()),
    ]
    entries: list[dict[str, Any]] = []
    for asset_id, filename, mood, tag, samples in specs:
        target = sfx_dir / filename
        dur_ms = _write_mono_wav(target, samples)
        entries.append(
            {
                "id": asset_id,
                "kind": tag,
                "role": "sfx",
                "mood": mood,
                "tag": tag,
                "path": f"sfx/{filename}",
                "duration_ms": dur_ms,
                "license": "CC0-1.0",
                "attribution": "Synthesized locally by Klippo",
            }
        )
    catalog = {"schema_version": "1.0", "assets": entries}
    cat_path = adir / "catalog.json"
    cat_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return {"catalog_path": str(cat_path), "count": len(entries), "assets": entries}


# Alias matching M1 contract naming
synthesize_starter_sfx = synthesize_sfx_pack


def _synth_key_click(duration_s: float = 0.042, seed: int = 101) -> list[float]:
    """Synthesize a crisp, natural mechanical keyboard click transient (CC0)."""
    rng = random.Random(seed)
    n = max(1, int(_SAMPLE_RATE * duration_s))
    pitch_jitter = rng.uniform(0.88, 1.16)
    out: list[float] = []
    lp = 0.0
    bp = 0.0
    for i in range(n):
        t = i / _SAMPLE_RATE
        # Initial tactile snap transient (2–4 kHz noise burst)
        raw_n = rng.uniform(-1.0, 1.0)
        lp = lp + 0.38 * (raw_n - lp)
        bp = bp + 0.14 * (lp - bp)
        snap = (lp - bp) * math.exp(-t * 210.0) * 1.45
        # Crisp keycap body resonance (~650–950 Hz)
        body = math.sin(2.0 * math.pi * 760.0 * pitch_jitter * t) * math.exp(-t * 145.0) * 0.42
        # Subtle bottom-out thump (~190 Hz)
        thump = math.sin(2.0 * math.pi * 195.0 * pitch_jitter * t) * math.exp(-t * 95.0) * 0.30
        out.append(_soft_clip(snap + body + thump, 1.25))
    return _normalize_and_fade(out, fade_ms=1.5)


def _synth_enter_key(duration_s: float = 0.085, seed: int = 211) -> list[float]:
    """Synthesize a deeper Enter/Return key thump (CC0)."""
    rng = random.Random(seed)
    n = max(1, int(_SAMPLE_RATE * duration_s))
    out: list[float] = []
    lp = 0.0
    for i in range(n):
        t = i / _SAMPLE_RATE
        lp = lp + 0.22 * (rng.uniform(-1.0, 1.0) - lp)
        snap = lp * math.exp(-t * 130.0) * 0.9
        body = math.sin(2.0 * math.pi * 165.0 * t) * math.exp(-t * 52.0) * 0.85
        click = math.sin(2.0 * math.pi * 520.0 * t) * math.exp(-t * 160.0) * 0.3
        out.append(_soft_clip(snap + body + click, 1.35))
    return _normalize_and_fade(out, fade_ms=2.0)


def synthesize_typing_wav(
    timestamps_ms: list[int],
    total_duration_ms: int,
    out_path: str | Path,
    *,
    enter_ms: int | None = None,
    gain: float = 0.55,
    seed: int = 7,
) -> dict[str, Any]:
    """Render a mono 48kHz WAV placing randomized key clicks at exact millisecond timestamps."""
    rng = random.Random(seed)
    total_n = max(1, int(round(_SAMPLE_RATE * max(1, total_duration_ms) / 1000.0)))
    buf = [0.0] * total_n

    # Pre-synthesize 6 subtle switch variations for organic realism
    variants = [_synth_key_click(seed=seed * 31 + k * 17) for k in range(6)]
    enter_samples = _synth_enter_key(seed=seed * 97 + 13)

    for idx, ts in enumerate(timestamps_ms):
        start_i = int(round(_SAMPLE_RATE * max(0, int(ts)) / 1000.0))
        if start_i >= total_n:
            continue
        click = variants[(idx + rng.randrange(len(variants))) % len(variants)]
        amp = gain * rng.uniform(0.72, 1.0)
        end_i = min(total_n, start_i + len(click))
        for j in range(end_i - start_i):
            buf[start_i + j] += click[j] * amp

    if enter_ms is not None:
        start_i = int(round(_SAMPLE_RATE * max(0, int(enter_ms)) / 1000.0))
        end_i = min(total_n, start_i + len(enter_samples))
        for j in range(max(0, end_i - start_i)):
            buf[start_i + j] += enter_samples[j] * min(1.0, gain * 1.25)

    peak = max((abs(x) for x in buf), default=0.0)
    if peak > 0.96:
        scale = 0.92 / peak
        buf = [x * scale for x in buf]

    target = Path(out_path).expanduser().resolve()
    dur_ms = _write_mono_wav(target, buf)
    return {
        "path": str(target),
        "duration_ms": dur_ms,
        "key_count": len(timestamps_ms),
        "license": "CC0-1.0",
    }


def list_audio_catalog(
    assets_dir: str | Path,
    role: str | None = None,
    mood: str | None = None,
) -> list[dict[str, Any]]:
    """List assets from assets/catalog.json, optionally filtering by role or mood."""
    cat_path = Path(assets_dir).expanduser().resolve() / "catalog.json"
    if not cat_path.exists():
        return []
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    items = list(data.get("assets", []))
    if role and role != "all":
        items = [a for a in items if a.get("role") == role]
    if mood:
        m = mood.lower()
        items = [a for a in items if m in str(a.get("mood", "")).lower()]
    return items


def measure_lufs(media_path: str | Path) -> dict[str, Any]:
    """Measure integrated loudness (LUFS), LRA, and true peak via FFmpeg ebur128."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise KlippoError("DEPENDENCY_MISSING", "ffmpeg not found on PATH.")
    mpath = Path(media_path).expanduser().resolve()
    if not mpath.exists():
        raise KlippoError("NOT_FOUND", f"Media file not found: {mpath}")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(mpath),
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, shell=False, timeout=120)
    stderr = res.stderr or ""
    # Take the final summary values printed at EOF
    mi = _LUFS_I_RE.findall(stderr)
    ml = _LUFS_LRA_RE.findall(stderr)
    mp = _PEAK_RE.findall(stderr)
    if not mi:
        return {"integrated_lufs": None, "lra": None, "true_peak_db": None, "has_audio": False}
    return {
        "integrated_lufs": float(mi[-1]),
        "lra": float(ml[-1]) if ml else None,
        "true_peak_db": float(mp[-1]) if mp else None,
        "has_audio": True,
    }


def build_ducked_mix_filter(
    voice_label: str,
    music_input_idx: int | None,
    *,
    music_gain_db: float = -10.0,
    threshold: float = 0.03,
    ratio: float = 6.0,
    attack_ms: int = 25,
    release_ms: int = 280,
    music_fade_out_ms: int = 350,
    sfx_events: list[tuple[int, int, float]] | None = None,
    duration_s: float = 10.0,
) -> tuple[list[str], str]:
    """Build FFmpeg filtergraph parts for voice + optional ducked music + timed SFX.

    Args:
        voice_label: e.g. ``"[acat]"``
        music_input_idx: FFmpeg input index of the music bed, or ``None`` for SFX-only.
        sfx_events: list of ``(input_idx, start_ms, gain_db)``.
    Returns:
        (filter_parts, final_audio_label)
    """
    parts: list[str] = []
    mix_inputs: list[str] = []

    if music_input_idx is not None:
        fade_d = max(0.05, min(duration_s * 0.4, music_fade_out_ms / 1000.0))
        fade_st = max(0.0, duration_s - fade_d)
        parts.extend(
            [
                f"{voice_label}asplit=2[v_main][v_sc]",
                f"[{music_input_idx}:a]aloop=loop=-1:size=2e9,atrim=0:{duration_s:.3f},"
                f"asetpts=PTS-STARTPTS,volume={music_gain_db:.1f}dB,"
                f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[m_bed]",
                f"[m_bed][v_sc]sidechaincompress=threshold={threshold:.3f}:ratio={ratio:.1f}:"
                f"attack={attack_ms}:release={release_ms}[m_duck]",
            ]
        )
        mix_inputs.extend(["[v_main]", "[m_duck]"])
    else:
        mix_inputs.append(voice_label)

    for idx, (in_idx, start_ms, gain_db) in enumerate(sfx_events or []):
        delay = max(0, int(start_ms))
        lbl = f"[sfx_{idx}]"
        parts.append(
            f"[{in_idx}:a]adelay={delay}|{delay},volume={gain_db:.1f}dB,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo{lbl}"
        )
        mix_inputs.append(lbl)

    if len(mix_inputs) == 1:
        return parts, mix_inputs[0]

    parts.append(
        f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0[amixed]"
    )
    return parts, "[amixed]"

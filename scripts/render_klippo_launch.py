#!/usr/bin/env python3
"""Render the 72-second Klippo v0.2.0 YouTube (16:9 1080p) launch video using Klippo MCP tools.

Executes the full real Klippo MCP pipeline:
  1. klippo_project_create (16:9, 30 fps)
  2. klippo_audio_synth_sfx (7 CC0 SFX)
  3. Procedural CC0 ambient keynote music bed + exact frame-synced mechanical typing WAV
  4. klippo_scene_render_html (10-act Google Antigravity Light Mode Keynote scene)
  5. klippo_media_import (video + mastered audio bed)
  6. klippo_timeline_apply_ops (assemble timeline.json)
  7. klippo_render_video (H.264 yuv420p + AAC 48kHz, -14 LUFS, +faststart)
  8. klippo_qa_inspect + 12-frame contact sheet
"""

from __future__ import annotations

import base64
import math
import random
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

from klippo.audio import synthesize_typing_wav
from klippo.server import (
    klippo_audio_synth_sfx,
    klippo_media_import,
    klippo_project_create,
    klippo_qa_inspect,
    klippo_render_video,
    klippo_scene_render_html,
    klippo_timeline_apply_ops,
)

SR = 48000
WIDTH = 1280
HEIGHT = 720
FPS = 24
DURATION_MS = 72000
DURATION_S = DURATION_MS / 1000.0

ART_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "5f4d124f-808b-4b12-a4fb-dc99363d9f9b"
)
OUT_DIR = ART_DIR / "launch_video"
PROJ_DIR = OUT_DIR / "klippo_launch_proj"

LOGO_PATH = ART_DIR / "klippo_logo_concept_b_1798444402978.jpg"
HERO_BG_PATH = ART_DIR / "ag_launch_hero_bg_1798444529092.jpg"
DESK_BROLL_PATH = ART_DIR / "ag_creator_desk_broll_1798444536152.jpg"

PROMPT_TEXT = "How can I make great videos with you?"
INSTALL_CMD = (
    'agy mcp add -e PYTHONUNBUFFERED=1 klippo -- uvx --from '
    '"klippo[asr,motion,intel,depth] @ git+https://github.com/LavSarkari/Klippo.git@v0.2.0" klippo-mcp'
)


def _data_uri(path: Path, mime: str = "image/jpeg") -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _prompt_key_times_ms() -> tuple[list[int], int]:
    """Deterministic typing schedule for the Antigravity prompt (5.4s -> 10.6s)."""
    rng = random.Random(42)
    t = 5400.0
    times: list[int] = []
    for ch in PROMPT_TEXT:
        times.append(int(round(t)))
        step = rng.uniform(76.0, 128.0)
        if ch == " ":
            step += rng.uniform(35.0, 75.0)
        elif ch in "?,":
            step += 90.0
        t += step
    enter_ms = int(round(min(11150.0, t + 320.0)))
    return times, enter_ms


def _install_key_times_ms() -> tuple[list[int], int]:
    """Fast crisp typing schedule for the 1-command install terminal (40.3s -> 46.1s)."""
    rng = random.Random(99)
    n = len(INSTALL_CMD)
    # Burst typing: sample every other char for natural rapid feel while staying synced
    start_ms = 40300.0
    end_ms = 45900.0
    span = end_ms - start_ms
    times: list[int] = []
    for i in range(0, n, 2):
        frac = i / max(1, n - 1)
        jitter = rng.uniform(-16.0, 16.0)
        times.append(int(round(start_ms + frac * span + jitter)))
    return times, 46100


def _ai_reply_tick_times_ms() -> list[int]:
    """Subtle soft ticks while Antigravity streams its answer (13.0s -> 17.6s)."""
    return [int(13000 + i * 210) for i in range(22)]


def _read_wav_mono(path: Path) -> list[float]:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        vals = struct.unpack("<" + "h" * wf.getnframes(), frames)
    return [v / 32768.0 for v in vals]


def _write_stereo_wav(path: Path, left: list[float], right: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(left)
    raw = bytearray(n * 4)
    for i in range(n):
        lv = int(max(-1.0, min(1.0, left[i])) * 32767.0)
        rv = int(max(-1.0, min(1.0, right[i])) * 32767.0)
        struct.pack_into("<hh", raw, i * 4, lv, rv)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(bytes(raw))


def _mix_mono_into(
    left: list[float],
    right: list[float],
    samples: list[float],
    at_ms: int,
    gain: float = 1.0,
    pan: float = 0.0,
) -> None:
    """Mix a mono sample list into stereo buffers at exact millisecond offset."""
    start = int(round(SR * max(0, at_ms) / 1000.0))
    total = len(left)
    lg = gain * math.sqrt(max(0.0, (1.0 - pan) * 0.5))
    rg = gain * math.sqrt(max(0.0, (1.0 + pan) * 0.5))
    end = min(total, start + len(samples))
    for i in range(start, end):
        s = samples[i - start]
        left[i] += s * lg
        right[i] += s * rg


def _build_ambient_keynote_bed(total_n: int) -> tuple[list[float], list[float]]:
    """Warm, airy Google-keynote electronic chord pad + gentle pulse (100% CC0 synthesis)."""
    left = [0.0] * total_n
    right = [0.0] * total_n

    # Cadd9 -> Am7 -> Fmaj7 -> G6 (Hz)
    chords = [
        [130.81, 196.00, 246.94, 293.66, 329.63],
        [110.00, 164.81, 196.00, 261.63, 329.63],
        [174.61, 220.00, 261.63, 329.63, 392.00],
        [196.00, 246.94, 293.66, 329.63, 392.00],
    ]
    bar_s = 4.0
    bpm = 112.0
    beat_s = 60.0 / bpm

    # Subtle energy arc across the 72s film (quieter during typing hook, brighter in Features)
    def energy_at(t: float) -> float:
        if t < 1.2:
            return t / 1.2 * 0.55
        if t < 11.8:
            return 0.42  # room for mechanical keyboard clicks
        if t < 12.8:
            return 0.25  # brief dip for swish transition
        if t < 20.6:
            return 0.58
        if t < 39.5:
            return 0.72
        if t < 48.0:
            return 0.48  # room for terminal typing clicks
        if t < 65.5:
            return 0.92  # peak energy during Features montage
        if t < 69.5:
            return 0.75
        return max(0.0, 0.75 * (1.0 - (t - 69.5) / 2.5))

    two_pi = 2.0 * math.pi
    for i in range(total_n):
        t = i / SR
        en = energy_at(t)
        c_idx = int(t / bar_s) % len(chords)
        c_local = t % bar_s
        # Soft crossfade envelope per chord bar
        c_env = math.sin(math.pi * min(1.0, c_local / 0.35) * 0.5) if c_local < 0.35 else 1.0
        if c_local > bar_s - 0.35:
            c_env *= math.sin(math.pi * max(0.0, (bar_s - c_local) / 0.35) * 0.5)
        chord = chords[c_idx]

        pad_l = 0.0
        pad_r = 0.0
        for k, f in enumerate(chord):
            detune = 0.0022 * ((k % 3) - 1)
            ph1 = two_pi * f * (1.0 + detune) * t
            ph2 = two_pi * f * (1.0 - detune) * t
            s = math.sin(ph1) * 0.62 + math.sin(ph2 * 2.0) * 0.08
            pan = -0.35 + 0.7 * (k / max(1, len(chord) - 1))
            pad_l += s * (1.0 - max(0.0, pan))
            pad_r += s * (1.0 + min(0.0, pan))

        # Soft keynote sub-bass pulse on each beat
        b_local = t % beat_s
        pulse = math.exp(-b_local * 7.5) * (1.0 if t >= 20.6 and t < 66.0 else 0.42)
        bass = math.sin(two_pi * (chord[0] * 0.5) * t) * pulse * 0.22

        # Subtle airy arpeggio sparkle during Solution & Features (30s -> 65s)
        arp = 0.0
        if 29.5 <= t <= 65.5:
            step_s = beat_s * 0.5
            s_idx = int(t / step_s)
            s_loc = t % step_s
            af = chord[s_idx % len(chord)] * 2.0
            a_env = math.exp(-s_loc * 16.0) * (1.0 - math.exp(-s_loc * 260.0))
            arp = math.sin(two_pi * af * t) * a_env * 0.09

        l_val = (pad_l * 0.045 * c_env + bass + arp * 0.85) * en
        r_val = (pad_r * 0.045 * c_env + bass + arp * 1.15) * en
        left[i] = l_val
        right[i] = r_val

    return left, right


def build_audio_master(sfx_dir: Path, out_wav: Path, prompt_keys: list[int], prompt_enter: int, inst_keys: list[int], inst_enter: int) -> Path:
    total_n = int(round(SR * DURATION_S))
    left, right = _build_ambient_keynote_bed(total_n)

    # Load Klippo's synthesized 7 CC0 SFX pack
    sfx = {
        name: _read_wav_mono(sfx_dir / f"{name}.wav")
        for name in ("whoosh", "pop", "hit", "riser", "tick", "shutter", "sub_boom")
    }

    # Generate exact-timestamp mechanical keyboard typing WAVs via Klippo audio.py
    prompt_wav = out_wav.parent / "typing_prompt.wav"
    synthesize_typing_wav(prompt_keys, DURATION_MS, prompt_wav, enter_ms=prompt_enter, gain=0.72, seed=11)
    _mix_mono_into(left, right, _read_wav_mono(prompt_wav), 0, gain=0.88, pan=-0.05)

    inst_wav = out_wav.parent / "typing_install.wav"
    synthesize_typing_wav(inst_keys, DURATION_MS, inst_wav, enter_ms=inst_enter, gain=0.65, seed=29)
    _mix_mono_into(left, right, _read_wav_mono(inst_wav), 0, gain=0.82, pan=0.04)

    # Soft subtle ticks for AI reply streaming
    reply_wav = out_wav.parent / "typing_reply.wav"
    synthesize_typing_wav(_ai_reply_tick_times_ms(), DURATION_MS, reply_wav, gain=0.18, seed=47)
    _mix_mono_into(left, right, _read_wav_mono(reply_wav), 0, gain=0.55, pan=0.05)

    # Choreographed transition & beat cues locked to visual keyframes
    cues: list[tuple[str, int, float, float]] = [
        # Act 1: Cold open word slams
        ("pop", 250, 0.35, 0.0),
        ("pop", 1250, 0.32, 0.0),
        ("pop", 2250, 0.36, 0.0),
        ("hit", 3250, 0.50, 0.0),
        ("whoosh", 4550, 0.42, 0.1),
        # Act 3: Swish ("fish") transition into AI reply
        ("whoosh", 11750, 0.72, -0.15),
        ("shutter", 12250, 0.52, 0.0),
        ("hit", 12550, 0.45, 0.0),
        # Act 4: Concept B logo + pills pop
        ("pop", 15000, 0.48, 0.0),
        ("tick", 17400, 0.30, -0.2),
        ("tick", 17900, 0.30, 0.2),
        ("riser", 19800, 0.40, 0.0),
        # Act 5: Problem
        ("hit", 20650, 0.52, 0.0),
        ("pop", 21500, 0.32, 0.0),
        ("pop", 22350, 0.32, 0.0),
        ("hit", 23200, 0.48, 0.0),
        ("whoosh", 24350, 0.45, 0.0),
        ("tick", 26800, 0.36, -0.15),
        # Act 6: Solution architecture
        ("whoosh", 29350, 0.48, 0.15),
        ("pop", 31600, 0.42, -0.35),
        ("pop", 33100, 0.45, 0.0),
        ("pop", 34600, 0.42, 0.35),
        ("sub_boom", 34600, 0.35, 0.0),
        # Act 7: 1-command install
        ("whoosh", 39300, 0.48, -0.1),
        ("pop", 46350, 0.55, 0.0),
        ("hit", 46450, 0.32, 0.0),
        # Act 8: Rapid Features montage (6 beats @ 2.0s)
        ("whoosh", 48350, 0.45, 0.0),
        ("pop", 48650, 0.40, 0.0),
        ("whoosh", 50350, 0.42, 0.15),
        ("pop", 50650, 0.38, 0.0),
        ("whoosh", 52350, 0.42, -0.15),
        ("pop", 52650, 0.38, 0.0),
        ("whoosh", 54350, 0.42, 0.15),
        ("tick", 54700, 0.30, 0.0),
        ("tick", 55250, 0.30, 0.0),
        ("whoosh", 56350, 0.42, -0.15),
        ("pop", 56750, 0.40, 0.0),
        ("whoosh", 58350, 0.42, 0.15),
        ("pop", 58650, 0.42, 0.0),
        # Act 9: Full-screen mantra
        ("hit", 60500, 0.44, 0.0),
        ("pop", 61350, 0.36, 0.0),
        ("pop", 62200, 0.36, 0.0),
        ("pop", 63050, 0.36, 0.0),
        ("riser", 63700, 0.45, 0.0),
        ("sub_boom", 64500, 0.55, 0.0),
        # Act 10: Hero Outro
        ("shutter", 65500, 0.36, 0.0),
        ("pop", 66600, 0.42, 0.0),
        ("pop", 68200, 0.34, 0.0),
    ]
    for name, at_ms, gain, pan in cues:
        _mix_mono_into(left, right, sfx[name], at_ms, gain=gain, pan=pan)

    # Gentle soft limiter
    peak = max(max((abs(x) for x in left), default=0.0), max((abs(x) for x in right), default=0.0))
    if peak > 0.95:
        sc = 0.90 / peak
        left = [x * sc for x in left]
        right = [x * sc for x in right]

    _write_stereo_wav(out_wav, left, right)
    return out_wav


def build_launch_html(prompt_keys: list[int], prompt_enter: int, inst_keys: list[int]) -> str:
    logo_uri = _data_uri(LOGO_PATH)
    hero_bg_uri = _data_uri(HERO_BG_PATH)
    desk_uri = _data_uri(DESK_BROLL_PATH)

    # Normalize key timestamps into JS arrays
    pk_json = "[" + ",".join(str(x) for x in prompt_keys) + "]"
    ik_json = "[" + ",".join(str(x) for x in inst_keys) + "]"
    prompt_js = PROMPT_TEXT.replace("\\", "\\\\").replace('"', '\\"')
    install_js = INSTALL_CMD.replace("\\", "\\\\").replace('"', '\\"')

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: #FAFBFD; color: #111827;
    font-family: "Inter", system-ui, -apple-system, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  #stage {{
    position: relative; width: 1920px; height: 1080px; overflow: hidden;
    background: #FAFBFD;
    transform-origin: top left; transform: scale(0.666667);
  }}
  /* Shared keynote optical light-field background */
  #bg-img {{
    position: absolute; inset: -24px; width: 1968px; height: 1128px;
    object-fit: cover; opacity: 0.95; pointer-events: none;
  }}
  #dot-grid {{
    position: absolute; inset: 0; pointer-events: none;
    background-image: radial-gradient(rgba(15,23,42,0.065) 1.3px, transparent 1.3px);
    background-size: 36px 36px;
    mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.85) 35%, transparent 92%);
    -webkit-mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.85) 35%, transparent 92%);
  }}
  .orb {{
    position: absolute; border-radius: 50%; pointer-events: none; opacity: 0.6;
  }}
  #orb-blue {{ width: 780px; height: 780px; background: radial-gradient(circle, rgba(191,219,254,0.85) 0%, rgba(191,219,254,0) 68%); left: -180px; top: -180px; }}
  #orb-lav  {{ width: 740px; height: 740px; background: radial-gradient(circle, rgba(221,214,254,0.85) 0%, rgba(221,214,254,0) 68%); right: -150px; top: 60px; }}
  #orb-warm {{ width: 680px; height: 680px; background: radial-gradient(circle, rgba(254,215,170,0.65) 0%, rgba(254,215,170,0) 68%); left: 40%; bottom: -260px; opacity: 0.5; }}

  /* Subtle top brand rail & bottom keynote progress bar */
  #top-bar {{
    position: absolute; top: 38px; left: 56px; right: 56px; z-index: 40;
    display: flex; align-items: center; justify-content: space-between;
    pointer-events: none;
  }}
  .brand-chip {{
    display: flex; align-items: center; gap: 12px;
    background: rgba(255,255,255,0.92);
    border: 1px solid rgba(15,23,42,0.08); border-radius: 999px;
    padding: 8px 18px 8px 10px;
    box-shadow: 0 8px 24px rgba(15,23,42,0.05);
  }}
  .brand-chip img {{ width: 28px; height: 28px; object-fit: contain; mix-blend-mode: multiply; }}
  .brand-chip span {{ font-size: 16px; font-weight: 700; letter-spacing: -0.02em; color: #0F172A; }}
  .ver-chip {{
    font-size: 13px; font-weight: 600; color: #475569; letter-spacing: 0.04em;
    background: rgba(255,255,255,0.92);
    border: 1px solid rgba(15,23,42,0.08); border-radius: 999px;
    padding: 8px 16px;
  }}
  #progress-wrap {{
    position: absolute; left: 0; right: 0; bottom: 0; height: 5px;
    background: rgba(15,23,42,0.05); z-index: 50;
  }}
  #progress-bar {{
    height: 100%; width: 0%;
    background: linear-gradient(90deg, #2563EB 0%, #7C3AED 55%, #F97316 100%);
  }}

  /* Acts container */
  .act {{
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; opacity: 0; pointer-events: none;
    z-index: 10;
  }}

  /* Full-screen punchy word-by-word typography */
  .mega-word-stage {{
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    text-align: center; gap: 18px;
  }}
  .mega-kicker {{
    font-size: 20px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase;
    color: #2563EB;
  }}
  .mega-word {{
    font-size: 196px; font-weight: 800; letter-spacing: -0.045em; line-height: 0.94;
    color: #0F172A; will-change: transform, opacity, filter;
  }}
  .mega-word.serif {{
    font-family: "Instrument Serif", Georgia, serif;
    font-style: italic; font-weight: 400; font-size: 238px; letter-spacing: -0.02em;
    background: linear-gradient(110deg, #2563EB 0%, #7C3AED 55%, #EC4899 100%);
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }}
  .mega-word.grad {{
    background: linear-gradient(110deg, #0F172A 0%, #2563EB 55%, #7C3AED 100%);
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }}

  /* Subtle b-roll accent card in Cold Open */
  #desk-ghost {{
    position: absolute; right: 72px; bottom: 86px; width: 340px; height: 192px;
    border-radius: 20px; overflow: hidden;
    border: 1px solid rgba(15,23,42,0.08);
    box-shadow: 0 24px 55px rgba(15,23,42,0.10);
    opacity: 0;
  }}
  #desk-ghost img {{ width: 100%; height: 100%; object-fit: cover; }}

  /* Simulated Google Antigravity Light-Mode Desktop Window */
  #ag-window {{
    width: 1380px; height: 800px; border-radius: 28px;
    background: rgba(255,255,255,0.97);
    border: 1px solid rgba(15,23,42,0.09);
    box-shadow: 0 40px 100px rgba(15,23,42,0.12), 0 8px 24px rgba(15,23,42,0.05);
    display: flex; overflow: hidden; transform-origin: center center;
    will-change: transform, filter;
  }}
  #ag-sidebar {{
    width: 268px; background: #F4F6FA; border-right: 1px solid rgba(15,23,42,0.07);
    padding: 24px 18px; display: flex; flex-direction: column; gap: 18px;
  }}
  .win-dots {{ display: flex; gap: 8px; padding-left: 4px; }}
  .win-dot {{ width: 12px; height: 12px; border-radius: 50%; background: #CBD5E1; }}
  .win-dot.r {{ background: #FCA5A5; }} .win-dot.y {{ background: #FCD34D; }} .win-dot.g {{ background: #86EFAC; }}
  .ag-brand {{
    display: flex; align-items: center; gap: 10px; padding: 6px 8px;
    font-size: 16px; font-weight: 700; color: #0F172A;
  }}
  .ag-glyph {{
    width: 24px; height: 24px; border-radius: 7px;
    background: linear-gradient(135deg, #2563EB, #7C3AED, #F97316);
  }}
  .sb-item {{
    padding: 10px 12px; border-radius: 12px; font-size: 14px; font-weight: 500; color: #475569;
  }}
  .sb-item.active {{
    background: #FFFFFF; color: #0F172A; font-weight: 600;
    border: 1px solid rgba(15,23,42,0.07); box-shadow: 0 2px 8px rgba(15,23,42,0.04);
  }}
  #ag-main {{
    flex: 1; display: flex; flex-direction: column; padding: 28px 42px; position: relative;
  }}
  #ag-header {{
    display: flex; align-items: center; justify-content: space-between;
    padding-bottom: 18px; border-bottom: 1px solid rgba(15,23,42,0.07); margin-bottom: 30px;
  }}
  .model-pill {{
    display: inline-flex; align-items: center; gap: 8px;
    background: #EFF6FF; color: #1D4ED8; font-size: 13px; font-weight: 600;
    padding: 6px 14px; border-radius: 999px; border: 1px solid #DBEAFE;
  }}
  .model-dot {{ width: 8px; height: 8px; border-radius: 50%; background: #2563EB; }}
  #chat-thread {{ flex: 1; display: flex; flex-direction: column; gap: 26px; }}
  #user-msg {{
    align-self: flex-end; max-width: 720px;
    background: #F1F5F9; border: 1px solid rgba(15,23,42,0.07);
    border-radius: 22px 22px 6px 22px; padding: 20px 26px;
    font-size: 26px; font-weight: 600; color: #0F172A; line-height: 1.35;
    display: none;
  }}
  #ai-msg {{
    display: none; align-items: flex-start; gap: 18px; max-width: 900px;
  }}
  #ai-avatar {{
    width: 54px; height: 54px; border-radius: 16px; background: #FFFFFF;
    border: 1px solid rgba(15,23,42,0.09); display: flex; align-items: center; justify-content: center;
    box-shadow: 0 8px 24px rgba(37,99,235,0.12); flex-shrink: 0;
  }}
  #ai-avatar img {{ width: 38px; height: 38px; object-fit: contain; mix-blend-mode: multiply; }}
  #ai-body {{ flex: 1; }}
  #ai-label {{ font-size: 14px; font-weight: 700; color: #2563EB; margin-bottom: 8px; letter-spacing: 0.02em; }}
  #ai-text {{ font-size: 31px; font-weight: 600; color: #0F172A; line-height: 1.36; letter-spacing: -0.02em; }}
  #ai-text .serif-hl {{
    font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-weight: 400;
    font-size: 40px; color: #2563EB;
  }}
  #ai-pills {{ display: flex; gap: 10px; flex-wrap: wrap; margin-top: 20px; }}
  .pill {{
    padding: 8px 16px; border-radius: 999px; font-size: 14px; font-weight: 600;
    background: #FFFFFF; border: 1px solid rgba(15,23,42,0.10); color: #334155;
    box-shadow: 0 4px 12px rgba(15,23,42,0.04);
  }}
  .pill.blue {{ background: #EFF6FF; border-color: #BFDBFE; color: #1D4ED8; }}
  .pill.green {{ background: #ECFDF5; border-color: #A7F3D0; color: #047857; }}
  .pill.purple {{ background: #F5F3FF; border-color: #DDD6FE; color: #6D28D9; }}
  #composer {{
    background: #FFFFFF; border: 2px solid #DBEAFE; border-radius: 22px;
    padding: 18px 20px 18px 26px; display: flex; align-items: center; justify-content: space-between;
    box-shadow: 0 12px 32px rgba(37,99,235,0.08);
  }}
  #composer-text {{ font-size: 24px; color: #0F172A; font-weight: 500; min-height: 32px; }}
  .cursor {{
    display: inline-block; width: 3px; height: 26px; background: #2563EB;
    vertical-align: -5px; margin-left: 3px; border-radius: 2px;
  }}
  #send-btn {{
    width: 48px; height: 48px; border-radius: 14px; background: #E2E8F0; color: #FFFFFF;
    display: flex; align-items: center; justify-content: center; font-size: 22px; font-weight: 800;
  }}

  /* Cards for Problem / Solution / Install / Features */
  .section-head {{ text-align: center; margin-bottom: 42px; }}
  .section-kicker {{
    font-size: 16px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;
    color: #2563EB; margin-bottom: 12px;
  }}
  .section-title {{
    font-size: 72px; font-weight: 800; letter-spacing: -0.04em; color: #0F172A; line-height: 1.02;
  }}
  .section-title em {{
    font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-weight: 400;
    color: #7C3AED; font-size: 86px;
  }}

  /* Problem split compare */
  .compare-row {{ display: flex; gap: 36px; width: 1440px; align-items: stretch; }}
  .cmp-card {{
    flex: 1; background: rgba(255,255,255,0.92); border-radius: 28px;
    border: 1px solid rgba(15,23,42,0.08); padding: 44px;
    box-shadow: 0 28px 70px rgba(15,23,42,0.08);
    display: flex; flex-direction: column; gap: 22px; position: relative; overflow: hidden;
  }}
  .cmp-tag {{
    display: inline-block; align-self: flex-start;
    padding: 7px 14px; border-radius: 999px; font-size: 13px; font-weight: 700; letter-spacing: 0.08em;
  }}
  .cmp-tag.red {{ background: #FEF2F2; color: #DC2626; border: 1px solid #FECACA; }}
  .cmp-tag.slate {{ background: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; }}
  .cmp-big {{ font-size: 64px; font-weight: 800; letter-spacing: -0.04em; color: #0F172A; }}
  .cmp-list {{ display: flex; flex-direction: column; gap: 14px; font-size: 24px; color: #475569; font-weight: 500; }}
  .strike-svg {{ position: absolute; inset: 0; pointer-events: none; }}

  /* Solution 3-node architecture */
  .arch-row {{ display: flex; align-items: center; gap: 0px; width: 1520px; justify-content: center; }}
  .arch-node {{
    width: 390px; background: rgba(255,255,255,0.95); border-radius: 26px;
    border: 1px solid rgba(15,23,42,0.09); padding: 38px 34px;
    box-shadow: 0 28px 65px rgba(15,23,42,0.08);
    display: flex; flex-direction: column; gap: 14px; text-align: center; align-items: center;
  }}
  .arch-node.hero {{
    border: 2px solid #93C5FD;
    box-shadow: 0 32px 80px rgba(37,99,235,0.16);
  }}
  .arch-icon {{
    width: 68px; height: 68px; border-radius: 20px;
    display: flex; align-items: center; justify-content: center; font-size: 30px; font-weight: 800;
  }}
  .arch-icon.blue {{ background: #EFF6FF; color: #2563EB; }}
  .arch-icon.white {{ background: #FFFFFF; border: 1px solid rgba(15,23,42,0.08); }}
  .arch-icon.white img {{ width: 48px; height: 48px; object-fit: contain; mix-blend-mode: multiply; }}
  .arch-icon.green {{ background: #ECFDF5; color: #059669; }}
  .arch-h {{ font-size: 28px; font-weight: 800; color: #0F172A; letter-spacing: -0.02em; }}
  .arch-sub {{ font-size: 18px; color: #64748B; font-weight: 500; line-height: 1.45; }}
  .arch-conn {{ width: 120px; height: 60px; flex-shrink: 0; }}

  /* Install live terminal */
  .term-frame {{
    width: 1460px; background: #FFFFFF; border-radius: 28px; padding: 14px;
    border: 1px solid rgba(15,23,42,0.09);
    box-shadow: 0 40px 100px rgba(15,23,42,0.13);
  }}
  .term-inner {{
    background: #0F172A; border-radius: 18px; padding: 34px 40px; min-height: 360px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    color: #E2E8F0; display: flex; flex-direction: column; gap: 22px;
  }}
  .term-cmd {{ font-size: 28px; line-height: 1.55; word-break: break-all; color: #F8FAFC; }}
  .term-prompt {{ color: #60A5FA; font-weight: 700; margin-right: 12px; }}
  #term-ok {{
    display: inline-flex; align-items: center; gap: 14px; align-self: flex-start;
    background: rgba(16,185,129,0.14); border: 1px solid rgba(52,211,153,0.45);
    color: #6EE7B7; font-size: 22px; font-weight: 700;
    padding: 12px 22px; border-radius: 14px; opacity: 0;
  }}

  /* Features Montage Stage */
  .feat-card {{
    width: 1320px; height: 610px; border-radius: 32px;
    background: rgba(255,255,255,0.95); border: 1px solid rgba(15,23,42,0.09);
    box-shadow: 0 36px 90px rgba(15,23,42,0.10);
    padding: 54px 64px; display: flex; flex-direction: column; justify-content: space-between;
    position: relative; overflow: hidden;
  }}
  .feat-label {{ font-size: 15px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: #2563EB; }}
  .feat-h {{ font-size: 62px; font-weight: 800; letter-spacing: -0.04em; color: #0F172A; line-height: 1.05; }}
  .feat-h em {{ font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-weight: 400; color: #7C3AED; font-size: 74px; }}
  .bars-wrap {{ display: flex; align-items: flex-end; gap: 38px; height: 250px; padding-top: 20px; }}
  .bar-col {{ flex: 1; display: flex; flex-direction: column; align-items: center; gap: 12px; height: 100%; justify-content: flex-end; }}
  .bar-fill {{ width: 100%; border-radius: 14px 14px 6px 6px; background: #E2E8F0; }}
  .bar-fill.win {{ background: linear-gradient(180deg, #2563EB 0%, #7C3AED 100%); box-shadow: 0 12px 30px rgba(37,99,235,0.28); }}
  .bar-num {{ font-size: 24px; font-weight: 800; color: #0F172A; }}
  .bar-lbl {{ font-size: 16px; font-weight: 600; color: #64748B; letter-spacing: 0.06em; }}

  /* Isometric 5-layer stack */
  .iso-stack {{ position: relative; width: 640px; height: 320px; margin: 0 auto; }}
  .iso-layer {{
    position: absolute; left: 50%; width: 520px; height: 92px; border-radius: 18px;
    border: 1.5px solid rgba(37,99,235,0.25); background: rgba(255,255,255,0.88);
    box-shadow: 0 16px 36px rgba(15,23,42,0.08);
    display: flex; align-items: center; justify-content: space-between; padding: 0 26px;
    font-size: 20px; font-weight: 700; color: #0F172A;
    transform: translate(-50%, 0) rotateX(48deg) rotateZ(-14deg);
  }}
  .iso-layer span:last-child {{ font-size: 14px; font-weight: 600; color: #2563EB; }}

  /* Kinetic captions demo */
  .cap-demo-line {{
    font-size: 74px; font-weight: 800; letter-spacing: -0.03em; color: #94A3B8;
    display: flex; gap: 22px; align-items: center; justify-content: center; flex-wrap: wrap;
  }}
  .cap-w {{ padding: 8px 22px; border-radius: 18px; }}
  .cap-w.active {{
    background: linear-gradient(135deg, #2563EB, #7C3AED); color: #FFFFFF;
    box-shadow: 0 14px 36px rgba(37,99,235,0.32);
  }}
  .cap-w.serif {{ font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-weight: 400; font-size: 92px; }}

  /* Outro lockup */
  #outro-logo {{
    width: 176px; height: 176px; object-fit: contain; mix-blend-mode: multiply;
    filter: drop-shadow(0 18px 40px rgba(37,99,235,0.16));
  }}
  #outro-title {{
    font-family: "Anton", sans-serif; font-size: 164px; line-height: 0.9;
    letter-spacing: 0.02em; color: #0F172A;
  }}
  #outro-sub {{
    font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-size: 52px;
    color: #475569; margin-top: 8px;
  }}
  .cta-row {{ display: flex; gap: 18px; align-items: center; margin-top: 34px; }}
  .cta-url {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 26px; font-weight: 700;
    background: #FFFFFF; color: #0F172A; padding: 16px 30px; border-radius: 999px;
    border: 1px solid rgba(15,23,42,0.12); box-shadow: 0 14px 36px rgba(15,23,42,0.08);
  }}
  .cta-star {{
    font-size: 24px; font-weight: 700; color: #FFFFFF;
    background: linear-gradient(120deg, #2563EB 0%, #7C3AED 100%);
    padding: 16px 32px; border-radius: 999px;
    box-shadow: 0 16px 40px rgba(37,99,235,0.34);
  }}
</style>
</head>
<body>
<div id="stage">
  <svg width="0" height="0" style="position:absolute">
    <defs>
      <filter id="whip-blur" x="-30%" y="-30%" width="160%" height="160%">
        <feGaussianBlur id="whip-blur-node" in="SourceGraphic" stdDeviation="0 0" />
      </filter>
    </defs>
  </svg>

  <img id="bg-img" src="{hero_bg_uri}" alt="" />
  <div id="dot-grid"></div>
  <div class="orb" id="orb-blue"></div>
  <div class="orb" id="orb-lav"></div>
  <div class="orb" id="orb-warm"></div>

  <div id="top-bar">
    <div class="brand-chip">
      <img src="{logo_uri}" alt="Klippo" />
      <span>Klippo</span>
    </div>
    <div class="ver-chip">v0.2.0 · Apache-2.0 · Local-First MCP</div>
  </div>

  <!-- ACT 1: Cold Open Full-Screen Word-by-Word -->
  <div class="act" id="act-cold">
    <div class="mega-word-stage">
      <div class="mega-kicker" id="cold-kicker">THE FUTURE OF VIDEO EDITING</div>
      <div class="mega-word" id="cold-word">Every</div>
    </div>
    <div id="desk-ghost"><img src="{desk_uri}" alt="" /></div>
  </div>

  <!-- ACT 2-4: Simulated Antigravity Light-Mode Desktop UI -->
  <div class="act" id="act-ag">
    <div id="ag-window">
      <aside id="ag-sidebar">
        <div class="win-dots"><span class="win-dot r"></span><span class="win-dot y"></span><span class="win-dot g"></span></div>
        <div class="ag-brand"><span class="ag-glyph"></span>Google Antigravity</div>
        <div class="sb-item active">+ New Conversation</div>
        <div class="sb-item">Projects</div>
        <div class="sb-item">Plugins · MCP</div>
        <div class="sb-item">Skills &amp; Rules</div>
        <div style="margin-top:auto; font-size:12px; color:#94A3B8; padding:8px;">Free Local Workspace</div>
      </aside>
      <main id="ag-main">
        <div id="ag-header">
          <div style="font-size:18px; font-weight:700; color:#0F172A;">Video Editing Assistant</div>
          <div class="model-pill"><span class="model-dot"></span>Antigravity · MCP Connected</div>
        </div>
        <div id="chat-thread">
          <div id="user-msg"></div>
          <div id="ai-msg">
            <div id="ai-avatar"><img src="{logo_uri}" alt="Klippo" /></div>
            <div id="ai-body">
              <div id="ai-label">ANTIGRAVITY · KLIPPO MCP</div>
              <div id="ai-text"></div>
              <div id="ai-pills">
                <span class="pill blue" id="ap-1">v0.2.0</span>
                <span class="pill green" id="ap-2">Apache-2.0</span>
                <span class="pill purple" id="ap-3">39 MCP Tools</span>
                <span class="pill" id="ap-4">Zero Cloud Uploads</span>
              </div>
            </div>
          </div>
        </div>
        <div id="composer">
          <div id="composer-text"></div>
          <div id="send-btn">↑</div>
        </div>
      </main>
    </div>
  </div>

  <!-- ACT 5A: Problem Punchy Word-by-Word -->
  <div class="act" id="act-prob-words">
    <div class="mega-word-stage">
      <div class="mega-kicker" style="color:#DC2626;">THE PROBLEM</div>
      <div class="mega-word" id="prob-word">Paid</div>
    </div>
  </div>

  <!-- ACT 5B: Problem Split Compare -->
  <div class="act" id="act-prob-card">
    <div class="section-head">
      <div class="section-kicker" style="color:#DC2626;">WHY WE BUILT KLIPPO</div>
      <div class="section-title">Great edits shouldn't cost <em>a subscription.</em></div>
    </div>
    <div class="compare-row">
      <div class="cmp-card" id="cmp-left">
        <span class="cmp-tag red">PAID AI STACK</span>
        <div class="cmp-big">$10–$150/mo</div>
        <div class="cmp-list">
          <div>• Credits burn fast on every regenerate</div>
          <div>• Raw footage uploaded to the cloud</div>
          <div>• Closed-source lock-in</div>
        </div>
        <svg class="strike-svg" viewBox="0 0 700 400">
          <path id="strike-path" d="M 36 330 Q 340 165 655 78" fill="none" stroke="#EF4444" stroke-width="10" stroke-linecap="round" opacity="0.72" />
        </svg>
      </div>
      <div class="cmp-card" id="cmp-right">
        <span class="cmp-tag slate">CHAT AI ALONE?</span>
        <div class="cmp-big">No Engine.</div>
        <div class="cmp-list">
          <div>• Can't run FFmpeg or frame cuts</div>
          <div>• Can't render spring motion graphics</div>
          <div>• Can't mix SFX to -14 LUFS</div>
        </div>
      </div>
    </div>
  </div>

  <!-- ACT 6: Solution Architecture -->
  <div class="act" id="act-solution">
    <div class="section-head">
      <div class="section-kicker">THE SOLUTION</div>
      <div class="section-title">Your <em>agent</em> thinks. Your PC renders.</div>
    </div>
    <div class="arch-row">
      <div class="arch-node" id="node-1">
        <div class="arch-icon blue">AI</div>
        <div class="arch-h">Your Existing Agent</div>
        <div class="arch-sub">Antigravity, Claude, Cursor, or Codex acts as the creative director.</div>
      </div>
      <svg class="arch-conn" viewBox="0 0 120 60">
        <path id="conn-1" d="M 4 30 L 116 30" stroke="#2563EB" stroke-width="5" stroke-linecap="round" />
      </svg>
      <div class="arch-node hero" id="node-2">
        <div class="arch-icon white"><img src="{logo_uri}" alt="Klippo" /></div>
        <div class="arch-h">Klippo MCP</div>
        <div class="arch-sub">39 deterministic tools, timelines, branches, styles, and QA checks.</div>
      </div>
      <svg class="arch-conn" viewBox="0 0 120 60">
        <path id="conn-2" d="M 4 30 L 116 30" stroke="#7C3AED" stroke-width="5" stroke-linecap="round" />
      </svg>
      <div class="arch-node" id="node-3">
        <div class="arch-icon green">PC</div>
        <div class="arch-h">Your Local Machine</div>
        <div class="arch-sub">FFmpeg + headless Chromium + Whisper. Zero cloud uploads.</div>
      </div>
    </div>
  </div>

  <!-- ACT 7: 1-Command Install -->
  <div class="act" id="act-install">
    <div class="section-head">
      <div class="section-kicker">READY IN 10 SECONDS</div>
      <div class="section-title">One command. <em>Zero Node.js.</em></div>
    </div>
    <div class="term-frame">
      <div class="term-inner">
        <div class="win-dots"><span class="win-dot r"></span><span class="win-dot y"></span><span class="win-dot g"></span></div>
        <div class="term-cmd"><span class="term-prompt">$</span><span id="term-text"></span><span class="cursor" id="term-cur"></span></div>
        <div id="term-ok">✔ 39 tools connected · local stdio · Apache-2.0</div>
      </div>
    </div>
  </div>

  <!-- ACT 8: 6-Beat Features Montage -->
  <div class="act" id="act-feat">
    <!-- Beat 0: Metric Chart -->
    <div class="feat-card" id="feat-0">
      <div>
        <div class="feat-label">01 · BEAT ART DIRECTION</div>
        <div class="feat-h">Render costs dropped <em>-80%</em></div>
      </div>
      <div class="bars-wrap">
        <div class="bar-col"><div class="bar-num">100</div><div class="bar-fill" id="bf-1" style="height:175px;"></div><div class="bar-lbl">LEGACY</div></div>
        <div class="bar-col"><div class="bar-num">72</div><div class="bar-fill" id="bf-2" style="height:126px;"></div><div class="bar-lbl">CLOUD</div></div>
        <div class="bar-col"><div class="bar-num">38</div><div class="bar-fill" id="bf-3" style="height:68px;"></div><div class="bar-lbl">LOCAL</div></div>
        <div class="bar-col"><div class="bar-num" style="color:#2563EB;">20</div><div class="bar-fill win" id="bf-4" style="height:40px;"></div><div class="bar-lbl" style="color:#2563EB;">KLIPPO V2</div></div>
      </div>
    </div>

    <!-- Beat 1: Unified Scene Graph -->
    <div class="feat-card" id="feat-1" style="display:none;">
      <div>
        <div class="feat-label">02 · UNIFIED SCENE GRAPH</div>
        <div class="feat-h">One clock. <em>Real parallax depth.</em></div>
      </div>
      <div class="iso-stack">
        <div class="iso-layer" id="iso-1" style="top:185px;"><span>Environment</span><span>LAYER 01</span></div>
        <div class="iso-layer" id="iso-2" style="top:138px;"><span>Behind-Subject Hero</span><span>LAYER 02</span></div>
        <div class="iso-layer" id="iso-3" style="top:92px;"><span>Video + Subject Matte</span><span>LAYER 03</span></div>
        <div class="iso-layer" id="iso-4" style="top:46px;"><span>Motion Graphics Beats</span><span>LAYER 04</span></div>
        <div class="iso-layer" id="iso-5" style="top:0px; border-color:#7C3AED;"><span>Kinetic Captions + Grain</span><span>LAYER 05</span></div>
      </div>
    </div>

    <!-- Beat 2: Damped Spring Physics -->
    <div class="feat-card" id="feat-2" style="display:none;">
      <div>
        <div class="feat-label">03 · MOTION PHYSICS</div>
        <div class="feat-h">Real damped <em>spring</em> curves.</div>
      </div>
      <div style="display:flex; align-items:center; gap:50px;">
        <svg viewBox="0 0 680 240" style="width:680px; height:240px;">
          <path d="M 20 120 L 660 120" stroke="#E2E8F0" stroke-width="2" stroke-dasharray="6 6" />
          <path id="spring-curve" d="M 20 210 C 80 210, 110 26, 175 48 C 235 68, 250 156, 315 130 C 370 108, 405 124, 660 120"
                fill="none" stroke="#2563EB" stroke-width="8" stroke-linecap="round" />
        </svg>
        <div style="display:flex; flex-direction:column; gap:14px;">
          <span class="pill blue">snappy · overshoot</span>
          <span class="pill purple">whip · motion blur</span>
          <span class="pill green">bouncy · playful</span>
          <span class="pill">editorial · smooth</span>
        </div>
      </div>
    </div>

    <!-- Beat 3: Word-by-Word Kinetic Captions -->
    <div class="feat-card" id="feat-3" style="display:none; justify-content:center; align-items:center; text-align:center; gap:44px;">
      <div class="feat-label">04 · KINETIC CAPTIONS</div>
      <div class="cap-demo-line">
        <span class="cap-w" id="cw-1">Built</span>
        <span class="cap-w serif" id="cw-2">word</span>
        <span class="cap-w" id="cw-3">by</span>
        <span class="cap-w serif active" id="cw-4">word.</span>
      </div>
      <div style="font-size:22px; color:#64748B; font-weight:500;">4 presets · Inter + Instrument Serif Italic · Auto safe-zone clamp</div>
    </div>

    <!-- Beat 4: Timeline Branching -->
    <div class="feat-card" id="feat-4" style="display:none;">
      <div>
        <div class="feat-label">05 · GIT-STYLE BRANCHING</div>
        <div class="feat-h">Test <em>every hook.</em> Keep the winner.</div>
      </div>
      <div style="display:flex; align-items:center; gap:36px; justify-content:center; padding-bottom:24px;">
        <div class="pill" style="font-size:24px; padding:16px 28px;">main · rev 12</div>
        <div style="font-size:32px; color:#94A3B8;">→</div>
        <div class="pill blue" id="br-a" style="font-size:24px; padding:16px 28px;">hook_a · editorial</div>
        <div class="pill purple" id="br-b" style="font-size:24px; padding:16px 28px;">hook_b · paper board</div>
      </div>
    </div>

    <!-- Beat 5: Custom HTML/SVG Scenes -->
    <div class="feat-card" id="feat-5" style="display:none;">
      <div>
        <div class="feat-label">06 · KLIPPO_SCENE_RENDER_HTML</div>
        <div class="feat-h">Bespoke scenes. <em>Zero Remotion license.</em></div>
      </div>
      <div style="display:flex; gap:32px; align-items:center;">
        <div style="flex:1.1; background:#0F172A; border-radius:20px; padding:28px; color:#E2E8F0; font-family:ui-monospace,monospace; font-size:20px; line-height:1.6;">
          <span style="color:#60A5FA;">window.renderFrame</span> = (i, t) =&gt; {{<br/>
          &nbsp;&nbsp;<span style="color:#C084FC;">const</span> s = KlippoMotion.spring(t, <span style="color:#86EFAC;">'snappy'</span>);<br/>
          &nbsp;&nbsp;el.style.transform = <span style="color:#FDE047;">`scale(${{s}})`</span>;<br/>
          }};
        </div>
        <div style="flex:0.9; height:190px; border-radius:20px; overflow:hidden; border:1px solid rgba(15,23,42,0.09); box-shadow:0 18px 40px rgba(15,23,42,0.10);">
          <img src="{desk_uri}" style="width:100%; height:100%; object-fit:cover;" alt="" />
        </div>
      </div>
    </div>
  </div>

  <!-- ACT 9: Full-Screen Punchy Mantra -->
  <div class="act" id="act-mantra">
    <div class="mega-word-stage">
      <div class="mega-kicker">OPEN-SOURCE · LOCAL-FIRST</div>
      <div class="mega-word" id="mantra-word">Your</div>
    </div>
  </div>

  <!-- ACT 10: Hero Outro & CTA -->
  <div class="act" id="act-outro">
    <img id="outro-logo" src="{logo_uri}" alt="Klippo Logo" />
    <div id="outro-title">KLIPPO</div>
    <div id="outro-sub">Open-source. Local-first. Yours.</div>
    <div class="cta-row">
      <div class="cta-url">github.com/LavSarkari/Klippo</div>
      <div class="cta-star">★ Star on GitHub</div>
    </div>
    <div style="margin-top:26px; font-size:17px; color:#64748B; font-weight:600; letter-spacing:0.04em;">
      Built by LavSarkari · v0.2.0 · Apache-2.0
    </div>
  </div>

  <div id="progress-wrap"><div id="progress-bar"></div></div>
</div>

<script>
const PROMPT_TEXT = "{prompt_js}";
const INSTALL_CMD = "{install_js}";
const PROMPT_KEYS = {pk_json};
const PROMPT_ENTER = {prompt_enter};
const INSTALL_KEYS = {ik_json};

const COLD_WORDS = [
  {{ t: 0.25, text: "Every", cls: "mega-word" }},
  {{ t: 1.25, text: "creator", cls: "mega-word" }},
  {{ t: 2.25, text: "wants", cls: "mega-word" }},
  {{ t: 3.25, text: "cinema.", cls: "mega-word serif" }}
];
const PROB_WORDS = [
  {{ t: 20.6, text: "Paid", cls: "mega-word" }},
  {{ t: 21.5, text: "editors", cls: "mega-word" }},
  {{ t: 22.35, text: "burn", cls: "mega-word" }},
  {{ t: 23.2, text: "credits.", cls: "mega-word serif" }}
];
const MANTRA_WORDS = [
  {{ t: 60.5, text: "Your", cls: "mega-word" }},
  {{ t: 61.35, text: "agent.", cls: "mega-word serif" }},
  {{ t: 62.2, text: "Your", cls: "mega-word" }},
  {{ t: 63.05, text: "machine.", cls: "mega-word serif" }},
  {{ t: 63.9, text: "Zero", cls: "mega-word" }},
  {{ t: 64.55, text: "limits.", cls: "mega-word grad" }}
];

const AI_WORDS = [
  {{ text: "Yes,", hl: false }}, {{ text: "we", hl: false }}, {{ text: "can", hl: false }},
  {{ text: "—", hl: false }}, {{ text: "with", hl: false }},
  {{ text: "Klippo,", hl: true }},
  {{ text: "an", hl: false }}, {{ text: "open-source", hl: false }}, {{ text: "MCP", hl: false }},
  {{ text: "built", hl: false }}, {{ text: "by", hl: false }},
  {{ text: "LavSarkari.", hl: true }}
];

function sp(t, preset) {{
  if (window.KlippoMotion && window.KlippoMotion.spring) {{
    return window.KlippoMotion.spring(Math.max(0, t), preset || "snappy");
  }}
  return Math.min(1, Math.max(0, 1 - Math.pow(1 - Math.min(1, Math.max(0, t / 0.4)), 3)));
}}
function clamp(x, a, b) {{ return Math.max(a, Math.min(b, x)); }}
function drawStroke(el, p) {{
  const len = el.getTotalLength();
  el.style.strokeDasharray = String(len);
  el.style.strokeDashoffset = String(len * (1 - clamp(p, 0, 1)));
}}
function actAlpha(t, t0, t1, fadeIn, fadeOut) {{
  if (t < t0 || t > t1) return 0;
  const fi = fadeIn > 0 ? clamp((t - t0) / fadeIn, 0, 1) : 1;
  const fo = fadeOut > 0 ? clamp((t1 - t) / fadeOut, 0, 1) : 1;
  return Math.min(fi, fo);
}}

function renderWordStage(actId, wordId, words, t, t0, t1) {{
  const act = document.getElementById(actId);
  const op = actAlpha(t, t0, t1, 0.14, 0.2);
  act.style.opacity = String(op);
  if (op <= 0.001) return;
  let active = words[0];
  for (let i = 0; i < words.length; i++) {{
    if (t >= words[i].t) active = words[i];
  }}
  const el = document.getElementById(wordId);
  el.textContent = active.text;
  el.className = active.cls;
  const lt = Math.max(0, t - active.t);
  const s = sp(lt, "snappy");
  const sc = 0.72 + 0.28 * s;
  const ty = (1 - s) * 44;
  const bl = Math.max(0, (1 - clamp(lt / 0.16, 0, 1)) * 10);
  el.style.transform = `translateY(${{ty.toFixed(1)}}px) scale(${{sc.toFixed(4)}})`;
  el.style.filter = bl > 0.2 ? `blur(${{bl.toFixed(1)}}px)` : "none";
}}

window.renderFrame = function(frameIndex, t, props, seed) {{
  // Global subtle living background drift
  document.getElementById("bg-img").style.transform =
    `translate(${{(Math.sin(t * 0.22) * 14).toFixed(1)}}px, ${{(Math.cos(t * 0.18) * 10).toFixed(1)}}px) scale(1.02)`;
  document.getElementById("orb-blue").style.transform = `translate(${{(Math.sin(t * 0.35) * 45).toFixed(1)}}px, ${{(Math.cos(t * 0.28) * 35).toFixed(1)}}px)`;
  document.getElementById("orb-lav").style.transform = `translate(${{(Math.cos(t * 0.3) * 40).toFixed(1)}}px, ${{(Math.sin(t * 0.25) * 32).toFixed(1)}}px)`;
  document.getElementById("progress-bar").style.width = (clamp(t / 72.0, 0, 1) * 100).toFixed(2) + "%";

  // Top bar hides during Outro
  document.getElementById("top-bar").style.opacity = String(t < 65.4 ? 1 : clamp((65.8 - t) / 0.4, 0, 1));

  // ACT 1: Cold open (0 -> 4.8s)
  renderWordStage("act-cold", "cold-word", COLD_WORDS, t, 0.0, 4.85);
  const ghost = document.getElementById("desk-ghost");
  if (t >= 2.2 && t <= 4.85) {{
    const gs = sp(t - 2.2, "editorial");
    ghost.style.opacity = String(clamp(gs, 0, 0.92) * clamp((4.85 - t) / 0.25, 0, 1));
    ghost.style.transform = `translateY(${{((1 - gs) * 42).toFixed(1)}}px) rotate(-2deg)`;
  }} else {{
    ghost.style.opacity = "0";
  }}

  // ACT 2-4: Simulated Antigravity Desktop UI (4.8 -> 20.6s)
  const actAg = document.getElementById("act-ag");
  const agOp = actAlpha(t, 4.75, 20.65, 0.28, 0.28);
  actAg.style.opacity = String(agOp);
  if (agOp > 0.001) {{
    const win = document.getElementById("ag-window");
    const enterS = sp(t - 4.8, "editorial");
    const tMs = t * 1000;

    // Swish ("fish") whip-zoom transition around 11.75s -> 12.9s
    let camScale = 0.90 + 0.10 * enterS;
    let camX = 0, camY = 0, blurX = 0, blurY = 0;
    if (t >= 11.75 && t < 12.9) {{
      const p = clamp((t - 11.75) / 1.15, 0, 1);
      const bump = Math.sin(p * Math.PI);
      camScale = 1.0 + bump * 0.44 + (p > 0.5 ? (p - 0.5) * 0.22 : 0);
      camX = bump * -65;
      camY = p * 78;
      blurX = bump * 14;
      blurY = bump * 4;
    }} else if (t >= 12.9) {{
      const settle = sp(t - 12.9, "editorial");
      camScale = 1.11 + Math.sin((t - 12.9) * 0.45) * 0.01;
      camX = (1 - settle) * -18;
      camY = 78 + (1 - settle) * -10;
    }}
    win.style.transform = `translate(${{camX.toFixed(1)}}px, ${{camY.toFixed(1)}}px) scale(${{camScale.toFixed(4)}})`;
    const blurNode = document.getElementById("whip-blur-node");
    if (blurX > 0.3 || blurY > 0.3) {{
      blurNode.setAttribute("stdDeviation", `${{blurX.toFixed(1)}} ${{blurY.toFixed(1)}}`);
      win.style.filter = "url(#whip-blur)";
    }} else {{
      win.style.filter = "none";
    }}

    // Key-by-key prompt typing in composer before Enter
    const compText = document.getElementById("composer-text");
    const sendBtn = document.getElementById("send-btn");
    const userMsg = document.getElementById("user-msg");
    if (tMs < PROMPT_ENTER) {{
      let count = 0;
      for (let k = 0; k < PROMPT_KEYS.length; k++) {{
        if (tMs >= PROMPT_KEYS[k]) count = k + 1;
      }}
      const typed = PROMPT_TEXT.slice(0, count);
      const blink = Math.floor(t * 2.2) % 2 === 0 ? 1 : 0;
      compText.innerHTML = typed + `<span class="cursor" style="opacity:${{blink}};"></span>`;
      sendBtn.style.background = count > 0 ? "#2563EB" : "#CBD5E1";
      sendBtn.style.transform = "scale(1)";
      userMsg.style.display = "none";
    }} else {{
      compText.innerHTML = `<span style="color:#94A3B8; font-weight:500;">Ask Antigravity anything…</span>`;
      const btnPop = sp((tMs - PROMPT_ENTER) / 1000, "snappy");
      sendBtn.style.background = "#2563EB";
      sendBtn.style.transform = `scale(${{(0.84 + 0.16 * btnPop).toFixed(3)}})`;
      userMsg.style.display = "block";
      userMsg.textContent = PROMPT_TEXT;
      const ms = sp((tMs - PROMPT_ENTER) / 1000, "snappy");
      userMsg.style.transform = `translateY(${{((1 - ms) * 24).toFixed(1)}}px) scale(${{(0.96 + 0.04 * ms).toFixed(3)}})`;
    }}

    // AI reply streaming word-by-word after swish
    const aiMsg = document.getElementById("ai-msg");
    if (t >= 12.6) {{
      aiMsg.style.display = "flex";
      const aiS = sp(t - 12.6, "editorial");
      aiMsg.style.opacity = String(clamp(aiS, 0, 1));
      aiMsg.style.transform = `translateY(${{((1 - aiS) * 22).toFixed(1)}}px)`;
      const shown = Math.floor(clamp((t - 12.85) / 0.32, 0, AI_WORDS.length));
      const aiText = document.getElementById("ai-text");
      aiText.innerHTML = AI_WORDS.slice(0, shown).map(w =>
        w.hl ? `<span class="serif-hl">${{w.text}}</span>` : w.text
      ).join(" ");
      ["ap-1", "ap-2", "ap-3", "ap-4"].forEach((id, idx) => {{
        const el = document.getElementById(id);
        const ps = sp(t - (16.9 + idx * 0.22), "bouncy");
        el.style.opacity = String(clamp(ps, 0, 1));
        el.style.transform = `translateY(${{((1 - ps) * 14).toFixed(1)}}px) scale(${{(0.8 + 0.2 * ps).toFixed(3)}})`;
      }});
    }} else {{
      aiMsg.style.display = "none";
    }}
  }}

  // ACT 5A: Problem word-by-word (20.6 -> 24.4s)
  renderWordStage("act-prob-words", "prob-word", PROB_WORDS, t, 20.55, 24.45);

  // ACT 5B: Problem split compare (24.4 -> 29.5s)
  const actProb = document.getElementById("act-prob-card");
  const probOp = actAlpha(t, 24.35, 29.55, 0.24, 0.24);
  actProb.style.opacity = String(probOp);
  if (probOp > 0.001) {{
    const sL = sp(t - 24.5, "snappy");
    const sR = sp(t - 24.72, "snappy");
    document.getElementById("cmp-left").style.transform = `translateX(${{((1 - sL) * -60).toFixed(1)}}px)`;
    document.getElementById("cmp-right").style.transform = `translateX(${{((1 - sR) * 60).toFixed(1)}}px)`;
    drawStroke(document.getElementById("strike-path"), (t - 26.6) / 0.55);
  }}

  // ACT 6: Solution Architecture (29.5 -> 39.5s)
  const actSol = document.getElementById("act-solution");
  const solOp = actAlpha(t, 29.4, 39.55, 0.28, 0.28);
  actSol.style.opacity = String(solOp);
  if (solOp > 0.001) {{
    [["node-1", 31.4], ["node-2", 32.9], ["node-3", 34.4]].forEach(([id, ts]) => {{
      const s = sp(t - ts, "bouncy");
      const el = document.getElementById(id);
      el.style.opacity = String(clamp(s, 0, 1));
      el.style.transform = `translateY(${{((1 - s) * 44).toFixed(1)}}px) scale(${{(0.9 + 0.1 * s).toFixed(3)}})`;
    }});
    drawStroke(document.getElementById("conn-1"), (t - 32.2) / 0.45);
    drawStroke(document.getElementById("conn-2"), (t - 33.7) / 0.45);
  }}

  // ACT 7: 1-Command Install Terminal (39.5 -> 48.5s)
  const actInst = document.getElementById("act-install");
  const instOp = actAlpha(t, 39.4, 48.55, 0.26, 0.26);
  actInst.style.opacity = String(instOp);
  if (instOp > 0.001) {{
    const frac = clamp((t * 1000 - 40300) / 5600, 0, 1);
    const chars = Math.floor(frac * INSTALL_CMD.length);
    document.getElementById("term-text").textContent = INSTALL_CMD.slice(0, chars);
    document.getElementById("term-cur").style.opacity = String(Math.floor(t * 2.5) % 2 === 0 ? 1 : 0);
    const okEl = document.getElementById("term-ok");
    const okS = sp(t - 46.25, "bouncy");
    okEl.style.opacity = String(clamp(okS, 0, 1));
    okEl.style.transform = `translateY(${{((1 - okS) * 16).toFixed(1)}}px) scale(${{(0.9 + 0.1 * okS).toFixed(3)}})`;
  }}

  // ACT 8: 6-Beat Features Montage (48.5 -> 60.5s, 2.0s each)
  const actFeat = document.getElementById("act-feat");
  const featOp = actAlpha(t, 48.4, 60.55, 0.22, 0.22);
  actFeat.style.opacity = String(featOp);
  if (featOp > 0.001) {{
    const idx = Math.min(5, Math.max(0, Math.floor((t - 48.5) / 2.0)));
    const lt = (t - 48.5) - idx * 2.0;
    for (let k = 0; k < 6; k++) {{
      const card = document.getElementById("feat-" + k);
      if (k === idx) {{
        card.style.display = "flex";
        const s = sp(lt, "snappy");
        card.style.transform = `translateY(${{((1 - s) * 34).toFixed(1)}}px) scale(${{(0.94 + 0.06 * s).toFixed(4)}})`;
      }} else {{
        card.style.display = "none";
      }}
    }}
    if (idx === 0) {{
      [175, 126, 68, 40].forEach((h, j) => {{
        const bs = sp(lt - 0.15 - j * 0.09, "bouncy");
        document.getElementById("bf-" + (j + 1)).style.height = Math.max(4, h * clamp(bs, 0, 1.08)).toFixed(1) + "px";
      }});
    }} else if (idx === 1) {{
      for (let j = 1; j <= 5; j++) {{
        const ls = sp(lt - (j - 1) * 0.12, "editorial");
        const base = 230 - j * 44;
        document.getElementById("iso-" + j).style.top = (base + (1 - ls) * 40).toFixed(1) + "px";
        document.getElementById("iso-" + j).style.opacity = String(clamp(ls, 0, 1));
      }}
    }} else if (idx === 2) {{
      drawStroke(document.getElementById("spring-curve"), lt / 0.85);
    }} else if (idx === 3) {{
      const wIdx = Math.min(4, Math.floor(lt / 0.42) + 1);
      for (let j = 1; j <= 4; j++) {{
        const el = document.getElementById("cw-" + j);
        el.classList.toggle("active", j === wIdx);
      }}
    }} else if (idx === 4) {{
      const flip = lt > 0.9;
      document.getElementById("br-a").style.transform = flip ? "scale(0.95)" : "scale(1.12)";
      document.getElementById("br-b").style.transform = flip ? "scale(1.12)" : "scale(0.95)";
    }}
  }}

  // ACT 9: Full-Screen Punchy Mantra (60.5 -> 65.5s)
  renderWordStage("act-mantra", "mantra-word", MANTRA_WORDS, t, 60.45, 65.55);

  // ACT 10: Hero Outro & GitHub CTA (65.5 -> 72.0s)
  const actOutro = document.getElementById("act-outro");
  const outOp = actAlpha(t, 65.45, 72.1, 0.35, 0.35);
  actOutro.style.opacity = String(outOp);
  if (outOp > 0.001) {{
    const sLogo = sp(t - 65.5, "editorial");
    const sTitle = sp(t - 65.8, "snappy");
    const floatY = Math.sin((t - 65.5) * 1.8) * 8;
    document.getElementById("outro-logo").style.transform = `translateY(${{((1 - sLogo) * 32 + floatY).toFixed(1)}}px) scale(${{(0.82 + 0.18 * sLogo).toFixed(4)}})`;
    document.getElementById("outro-title").style.transform = `translateY(${{((1 - sTitle) * 28).toFixed(1)}}px)`;
  }}
}};
</script>
</body>
</html>"""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if PROJ_DIR.exists():
        shutil.rmtree(PROJ_DIR)

    print("[1/7] Creating Klippo project via klippo_project_create...")
    res = klippo_project_create(str(PROJ_DIR), "Klippo v0.2.0 Launch", aspect_ratio="16:9", fps=float(FPS))
    assert res["ok"], res

    print("[2/7] Synthesizing 7 CC0 SFX via klippo_audio_synth_sfx...")
    sfx_res = klippo_audio_synth_sfx(str(PROJ_DIR / "assets"))
    assert sfx_res["ok"], sfx_res

    print("[3/7] Mixing 72s keynote music bed + mechanical typing SFX + CC0 cues...")
    prompt_keys, prompt_enter = _prompt_key_times_ms()
    inst_keys, inst_enter = _install_key_times_ms()
    audio_wav = PROJ_DIR / "media" / "launch_audio_master.wav"
    build_audio_master(PROJ_DIR / "assets" / "sfx", audio_wav, prompt_keys, prompt_enter, inst_keys, inst_enter)

    print("[4/7] Rendering 1080p 10-act Antigravity Light Mode scene via klippo_scene_render_html...")
    html = build_launch_html(prompt_keys, prompt_enter, inst_keys)
    (OUT_DIR / "launch_scene.html").write_text(html, encoding="utf-8")
    vid_res = klippo_scene_render_html(
        str(PROJ_DIR),
        html,
        "launch_visual_master.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps=FPS,
        duration_ms=DURATION_MS,
        output_mode="mp4",
        capture_format="jpeg",
        jpeg_quality=92,
    )
    assert vid_res["ok"], vid_res
    print("  -> Rendered:", vid_res["summary"])

    print("[5/7] Importing media & assembling timeline via klippo_media_import + klippo_timeline_apply_ops...")
    v_imp = klippo_media_import(str(PROJ_DIR), str(PROJ_DIR / "media" / "launch_visual_master.mp4"), mode="reference", role="primary")
    assert v_imp["ok"], v_imp
    a_imp = klippo_media_import(str(PROJ_DIR), str(audio_wav), mode="reference", role="music")
    assert a_imp["ok"], a_imp
    ops_res = klippo_timeline_apply_ops(
        str(PROJ_DIR),
        "Assemble Klippo v0.2.0 launch video and mastered audio",
        [
            {"op": "add_clip", "clip_id": "clp_launch", "asset_id": v_imp["data"]["asset_id"], "src_in_ms": 0, "src_out_ms": DURATION_MS},
            {"op": "add_audio_clip", "clip_id": "aud_master", "asset_id": a_imp["data"]["asset_id"], "role": "music", "tl_start_ms": 0, "tl_end_ms": DURATION_MS, "src_in_ms": 0, "src_out_ms": DURATION_MS, "gain_db": 0.0},
        ],
    )
    assert ops_res["ok"], ops_res

    print("[6/7] Rendering final -14 LUFS H.264/AAC MP4 via klippo_render_video...")
    final_mp4 = OUT_DIR / "klippo_v020_launch_1080p.mp4"
    ren_res = klippo_render_video(str(PROJ_DIR), profile="final", target_lufs=-14.0, render_mode="ffmpeg")
    assert ren_res["ok"], ren_res
    shutil.copy2(ren_res["data"]["artifact_path"], final_mp4)
    print("  -> Final MP4:", final_mp4, f"({final_mp4.stat().st_size:,} bytes)")

    print("[7/7] Running klippo_qa_inspect & building 12-frame contact sheet...")
    qa_res = klippo_qa_inspect(str(PROJ_DIR), timestamps_ms=[3500, 9500, 12300, 18500])
    assert qa_res["ok"], qa_res
    print("  -> QA:", qa_res["summary"])

    # Build 12-frame contact sheet covering every single act
    cs_path = OUT_DIR / "klippo_v020_launch_contact_sheet.png"
    sample_ts = [3.5, 9.2, 12.25, 18.2, 23.5, 27.6, 35.5, 46.9, 49.4, 51.6, 55.6, 68.5]
    sheet_inputs: list[str] = []
    for i, ts in enumerate(sample_ts):
        fp = OUT_DIR / f"_cs_{i:02d}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", "scale=640:360", str(fp)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        sheet_inputs.extend(["-i", str(fp)])
    fc = (
        "".join(f"[{i}:v]" for i in range(12))
        + "xstack=inputs=12:layout=0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0|0_h0+h3|w0_h0+h3|w0+w1_h0+h3|0_h0+h3+h6|w0_h0+h3+h6|w0+w1_h0+h3+h6[out]"
    )
    subprocess.run(
        ["ffmpeg", "-y", *sheet_inputs, "-filter_complex", fc, "-map", "[out]", str(cs_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("  -> Contact sheet:", cs_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

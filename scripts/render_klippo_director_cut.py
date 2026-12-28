#!/usr/bin/env python3
"""Klippo v0.2.0 — TRUE 1920x1080 Full HD Director's Cut (54s, 16:9, 24fps).

Built end-to-end through Klippo's own MCP tools:
  - klippo_project_create
  - klippo_audio_synth_sfx + synthesize_typing_wav + procedural keynote music bed
  - klippo_scene_render_html (TRUE 1920x1080, capture_format='jpeg')
  - klippo_media_import + klippo_timeline_apply_ops
  - klippo_render_video (-14 LUFS H.264/AAC +faststart)
  - klippo_qa_inspect + 12-frame contact sheet

Visual direction:
  - Full-bleed edge-to-edge editorial photography (8 distinct generated shots)
  - ZERO PowerPoint boxed cards floating in empty white space
  - Continuous Ken Burns camera motion, flash/whip cuts, light sweeps
  - Crisp Google Antigravity Light Mode UI hook with mechanical typing SFX + motion-blur swish
  - Giant full-screen word-by-word kinetic typography layered directly over imagery
  - Animated laser playhead over floating glass timeline & live 32-bar audio spectrum
"""

from __future__ import annotations

import base64
import math
import random
import shutil
import struct
import subprocess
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
WIDTH = 1920
HEIGHT = 1080
FPS = 24
DURATION_MS = 54000
DURATION_S = DURATION_MS / 1000.0

ART_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "5f4d124f-808b-4b12-a4fb-dc99363d9f9b"
)
OUT_DIR = ART_DIR / "director_cut"
PROJ_DIR = OUT_DIR / "klippo_director_proj"

IMG_STUDIO = ART_DIR / "film_01_creator_studio_1798447103460.jpg"
IMG_CARDS = ART_DIR / "film_02_overwhelmed_subs_1798447102344.jpg"
IMG_PRISM = ART_DIR / "film_03_brain_prism_1798447093830.jpg"
IMG_LAPTOP = ART_DIR / "film_04_hardware_power_1798447098710.jpg"
IMG_TIMELINE = ART_DIR / "film_05_timeline_glass_1798447161134.jpg"
IMG_FRAMES = ART_DIR / "film_06_film_frames_1798447162648.jpg"
IMG_DESK = ART_DIR / "ag_creator_desk_broll_1798444536152.jpg"
IMG_HERO_BG = ART_DIR / "ag_launch_hero_bg_1798444529092.jpg"
IMG_LOGO = ART_DIR / "klippo_logo_concept_b_1798444402978.jpg"

PROMPT_TEXT = "How do I make great videos with you?"
INSTALL_LINE_1 = "agy mcp add klippo -- uvx --from"
INSTALL_LINE_2 = '"klippo[asr,motion,intel,depth] @ git+https://github.com/LavSarkari/Klippo.git@v0.2.0" klippo-mcp'


def _data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _prompt_key_times_ms() -> tuple[list[int], int]:
    rng = random.Random(42)
    t = 5000.0
    times: list[int] = []
    for ch in PROMPT_TEXT:
        times.append(int(round(t)))
        step = rng.uniform(72.0, 118.0)
        if ch == " ":
            step += rng.uniform(30.0, 62.0)
        t += step
    return times, int(round(min(9750.0, t + 260.0)))


def _install_key_times_ms() -> tuple[list[int], int]:
    rng = random.Random(77)
    start, end = 24400.0, 27900.0
    times = [int(round(start + (i / 28.0) * (end - start) + rng.uniform(-18, 18))) for i in range(28)]
    return times, 28100


def _read_wav_mono(path: Path) -> list[float]:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return [v / 32768.0 for v in struct.unpack("<" + "h" * (len(raw) // 2), raw)]


def _write_stereo_wav(path: Path, left: list[float], right: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(left)
    raw = bytearray(n * 4)
    for i in range(n):
        struct.pack_into(
            "<hh",
            raw,
            i * 4,
            int(max(-1.0, min(1.0, left[i])) * 32767.0),
            int(max(-1.0, min(1.0, right[i])) * 32767.0),
        )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(bytes(raw))


def _mix(left: list[float], right: list[float], s: list[float], at_ms: int, gain: float = 1.0, pan: float = 0.0) -> None:
    start = int(round(SR * max(0, at_ms) / 1000.0))
    lg = gain * math.sqrt(max(0.0, (1.0 - pan) * 0.5))
    rg = gain * math.sqrt(max(0.0, (1.0 + pan) * 0.5))
    end = min(len(left), start + len(s))
    for i in range(start, end):
        v = s[i - start]
        left[i] += v * lg
        right[i] += v * rg


def _build_cinema_score(total_n: int) -> tuple[list[float], list[float]]:
    left = [0.0] * total_n
    right = [0.0] * total_n
    chords = [
        [130.81, 196.00, 246.94, 293.66, 329.63],  # Cadd9
        [110.00, 164.81, 196.00, 261.63, 329.63],  # Am7
        [174.61, 220.00, 261.63, 329.63, 392.00],  # Fmaj7
        [196.00, 246.94, 293.66, 329.63, 392.00],  # G6
    ]
    bar_s = 3.0
    beat_s = 60.0 / 120.0
    tp = 2.0 * math.pi

    for i in range(total_n):
        t = i / SR
        if t < 0.8:
            en = t / 0.8 * 0.65
        elif t < 10.2:
            en = 0.50
        elif t < 11.2:
            en = 0.25
        elif t < 24.0:
            en = 0.78
        elif t < 28.5:
            en = 0.52
        elif t < 44.5:
            en = 0.96
        elif t < 50.5:
            en = 0.72
        else:
            en = max(0.0, 0.72 * (1.0 - (t - 50.5) / 3.5))

        ci = int(t / bar_s) % len(chords)
        cl = t % bar_s
        c_env = math.sin(math.pi * min(1.0, cl / 0.28) * 0.5) if cl < 0.28 else 1.0
        if cl > bar_s - 0.28:
            c_env *= math.sin(math.pi * max(0.0, (bar_s - cl) / 0.28) * 0.5)
        ch = chords[ci]

        pl = pr = 0.0
        for k, f in enumerate(ch):
            d = 0.0024 * ((k % 3) - 1)
            val = math.sin(tp * f * (1.0 + d) * t) * 0.6 + math.sin(tp * f * 2.0 * (1.0 - d) * t) * 0.09
            pan = -0.38 + 0.76 * (k / max(1, len(ch) - 1))
            pl += val * (1.0 - max(0.0, pan))
            pr += val * (1.0 + min(0.0, pan))

        bl = t % beat_s
        kick = math.exp(-bl * 8.5) * (1.0 if 13.5 <= t <= 45.0 else 0.45)
        bass = math.sin(tp * ch[0] * 0.5 * t) * kick * 0.28

        arp = 0.0
        if 17.0 <= t <= 45.5:
            st = beat_s * 0.5
            si = int(t / st)
            sl = t % st
            af = ch[si % len(ch)] * 2.0
            arp = math.sin(tp * af * t) * math.exp(-sl * 16.0) * (1.0 - math.exp(-sl * 280.0)) * 0.11

        left[i] = (pl * 0.048 * c_env + bass + arp * 0.85) * en
        right[i] = (pr * 0.048 * c_env + bass + arp * 1.15) * en
    return left, right


def build_audio_master(sfx_dir: Path, out_wav: Path, p_keys: list[int], p_enter: int, i_keys: list[int], i_enter: int) -> Path:
    n = int(round(SR * DURATION_S))
    left, right = _build_cinema_score(n)
    sfx = {k: _read_wav_mono(sfx_dir / f"{k}.wav") for k in ("whoosh", "pop", "hit", "riser", "tick", "shutter", "sub_boom")}

    pw = out_wav.parent / "dc_typing_prompt.wav"
    synthesize_typing_wav(p_keys, DURATION_MS, pw, enter_ms=p_enter, gain=0.76, seed=13)
    _mix(left, right, _read_wav_mono(pw), 0, gain=0.90, pan=-0.04)

    iw = out_wav.parent / "dc_typing_install.wav"
    synthesize_typing_wav(i_keys, DURATION_MS, iw, enter_ms=i_enter, gain=0.70, seed=31)
    _mix(left, right, _read_wav_mono(iw), 0, gain=0.86, pan=0.04)

    rw = out_wav.parent / "dc_typing_reply.wav"
    synthesize_typing_wav([int(10900 + j * 150) for j in range(18)], DURATION_MS, rw, gain=0.20, seed=53)
    _mix(left, right, _read_wav_mono(rw), 0, gain=0.55)

    cues = [
        ("sub_boom", 50, 0.42, 0.0),
        ("hit", 1600, 0.48, 0.0),
        ("whoosh", 4250, 0.50, 0.1),
        ("whoosh", 9900, 0.78, -0.15),
        ("shutter", 10350, 0.55, 0.0),
        ("pop", 11800, 0.45, 0.0),
        ("riser", 13100, 0.45, 0.0),
        ("hit", 14000, 0.58, 0.0),
        ("hit", 15600, 0.46, 0.0),
        ("hit", 16900, 0.52, 0.0),
        ("whoosh", 18350, 0.52, 0.15),
        ("pop", 19800, 0.42, -0.25),
        ("pop", 21000, 0.46, 0.0),
        ("pop", 22200, 0.42, 0.25),
        ("whoosh", 23800, 0.50, -0.1),
        ("pop", 28250, 0.55, 0.0),
        ("whoosh", 29300, 0.55, 0.1),
        ("sub_boom", 29600, 0.36, 0.0),
        ("whoosh", 34300, 0.50, -0.15),
        ("hit", 34650, 0.40, 0.0),
        ("hit", 35850, 0.40, 0.0),
        ("hit", 37050, 0.40, 0.0),
        ("hit", 38250, 0.42, 0.0),
        ("whoosh", 39300, 0.48, 0.1),
        ("riser", 43600, 0.50, 0.0),
        ("sub_boom", 44500, 0.55, 0.0),
        ("hit", 45800, 0.46, 0.0),
        ("hit", 47000, 0.52, 0.0),
        ("shutter", 48300, 0.42, 0.0),
        ("pop", 49500, 0.42, 0.0),
    ]
    for name, ms, g, pan in cues:
        _mix(left, right, sfx[name], ms, gain=g, pan=pan)

    peak = max(max(abs(x) for x in left), max(abs(x) for x in right), 1e-6)
    if peak > 0.94:
        sc = 0.89 / peak
        left = [x * sc for x in left]
        right = [x * sc for x in right]
    _write_stereo_wav(out_wav, left, right)
    return out_wav


def build_html(p_keys: list[int], p_enter: int) -> str:
    imgs = {
        "studio": _data_uri(IMG_STUDIO),
        "cards": _data_uri(IMG_CARDS),
        "prism": _data_uri(IMG_PRISM),
        "laptop": _data_uri(IMG_LAPTOP),
        "timeline": _data_uri(IMG_TIMELINE),
        "frames": _data_uri(IMG_FRAMES),
        "desk": _data_uri(IMG_DESK),
        "hero": _data_uri(IMG_HERO_BG),
        "logo": _data_uri(IMG_LOGO),
    }
    pk_json = "[" + ",".join(str(x) for x in p_keys) + "]"
    prompt_js = PROMPT_TEXT.replace('"', '\\"')
    inst1_js = INSTALL_LINE_1.replace('"', '\\"')
    inst2_js = INSTALL_LINE_2.replace('"', '\\"')
    bars_html = "".join(f'<div class="eq-bar" id="eq-{i}"></div>' for i in range(32))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1920px; height: 1080px; overflow: hidden;
    background: #FFFFFF; color: #0F172A;
    font-family: "Inter", system-ui, -apple-system, sans-serif;
  }}
  #stage {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #FAFBFD; }}
  .shot {{
    position: absolute; inset: 0; overflow: hidden; opacity: 0; pointer-events: none;
  }}
  .photo {{
    position: absolute; inset: -6%; width: 112%; height: 112%; object-fit: cover;
    transform-origin: center center; will-change: transform;
  }}
  /* Clean airy optical scrims only for instant legibility over photography */
  .scrim-light {{
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0.06) 45%, rgba(255,255,255,0.52) 100%);
  }}
  .scrim-left {{
    position: absolute; inset: 0;
    background: linear-gradient(90deg, rgba(255,255,255,0.05) 0%, rgba(255,255,255,0.12) 38%, rgba(255,255,255,0.78) 68%, rgba(255,255,255,0.90) 100%);
  }}
  .scrim-center {{
    position: absolute; inset: 0;
    background: radial-gradient(circle at 50% 50%, rgba(255,255,255,0.58) 0%, rgba(255,255,255,0.10) 65%, rgba(255,255,255,0.22) 100%);
  }}
  .scrim-dark {{
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(15,23,42,0.16) 0%, rgba(15,23,42,0.44) 100%);
  }}

  /* White flash / light leak transition */
  #flash {{
    position: absolute; inset: 0; background: #FFFFFF; opacity: 0; z-index: 80; pointer-events: none;
  }}
  /* Subtle brand watermark & bottom progress */
  #wm {{
    position: absolute; top: 40px; left: 52px; z-index: 60;
    display: flex; align-items: center; gap: 10px;
    background: rgba(255,255,255,0.88); border: 1px solid rgba(15,23,42,0.10);
    padding: 8px 18px 8px 10px; border-radius: 999px;
    box-shadow: 0 8px 24px rgba(15,23,42,0.08);
  }}
  #wm img {{ width: 28px; height: 28px; object-fit: contain; mix-blend-mode: multiply; }}
  #wm span {{ font-size: 16px; font-weight: 800; color: #0F172A; letter-spacing: -0.02em; }}
  #prog {{
    position: absolute; left: 0; bottom: 0; height: 6px; width: 0%; z-index: 90;
    background: linear-gradient(90deg, #2563EB, #7C3AED, #F97316);
  }}

  /* Giant Full-Screen Editorial Typography (NO tiny PowerPoint cards!) */
  .hero-type {{
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; text-align: center; z-index: 20;
  }}
  .big-sans {{
    font-family: "Anton", sans-serif; font-size: 240px; line-height: 0.88;
    letter-spacing: 0.01em; color: #0F172A; text-transform: uppercase;
    text-shadow: 0 22px 60px rgba(255,255,255,0.75);
  }}
  .big-sans.white {{
    color: #FFFFFF; text-shadow: 0 22px 60px rgba(15,23,42,0.45);
  }}
  .big-serif {{
    font-family: "Instrument Serif", Georgia, serif; font-style: italic;
    font-size: 260px; line-height: 0.88; color: #FFFFFF;
    text-shadow: 0 24px 70px rgba(15,23,42,0.48);
  }}
  .big-serif.grad {{
    background: linear-gradient(110deg, #2563EB, #7C3AED, #EC4899);
    -webkit-background-clip: text; background-clip: text; color: transparent;
    text-shadow: none;
  }}
  .edge-tag {{
    display: inline-block; padding: 10px 22px; border-radius: 999px;
    font-size: 20px; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase;
    background: rgba(255,255,255,0.92); color: #0F172A;
    border: 1px solid rgba(15,23,42,0.10);
    box-shadow: 0 12px 32px rgba(15,23,42,0.12);
    margin-bottom: 24px;
  }}

  /* Shot 2: Antigravity Light-Mode Desktop Chat over Studio World */
  #ag-shell {{
    position: absolute; left: 50%; top: 50%; width: 1480px; height: 810px;
    margin-left: -740px; margin-top: -405px;
    background: rgba(255,255,255,0.96); border-radius: 30px;
    border: 1px solid rgba(15,23,42,0.10);
    box-shadow: 0 46px 120px rgba(15,23,42,0.22);
    display: flex; overflow: hidden; transform-origin: center center;
  }}
  #ag-side {{
    width: 260px; background: #F4F6FA; border-right: 1px solid rgba(15,23,42,0.08);
    padding: 26px 20px; display: flex; flex-direction: column; gap: 16px;
  }}
  .dots {{ display: flex; gap: 9px; }}
  .dot {{ width: 13px; height: 13px; border-radius: 50%; background: #CBD5E1; }}
  .dot.r {{ background: #FCA5A5; }} .dot.y {{ background: #FCD34D; }} .dot.g {{ background: #86EFAC; }}
  .ag-logo-row {{ display: flex; align-items: center; gap: 10px; font-size: 17px; font-weight: 800; color: #0F172A; margin-top: 8px; }}
  .ag-orb {{ width: 24px; height: 24px; border-radius: 7px; background: linear-gradient(135deg, #2563EB, #7C3AED, #F97316); }}
  .sb {{ padding: 11px 14px; border-radius: 12px; font-size: 15px; color: #475569; font-weight: 500; }}
  .sb.on {{ background: #FFFFFF; color: #0F172A; font-weight: 700; box-shadow: 0 2px 8px rgba(15,23,42,0.05); }}
  #ag-main {{ flex: 1; display: flex; flex-direction: column; padding: 30px 46px; }}
  #ag-top {{ display: flex; justify-content: space-between; align-items: center; padding-bottom: 18px; border-bottom: 1px solid rgba(15,23,42,0.08); margin-bottom: 34px; }}
  .mpill {{ background: #EFF6FF; color: #1D4ED8; font-size: 14px; font-weight: 700; padding: 7px 15px; border-radius: 999px; border: 1px solid #BFDBFE; }}
  #thread {{ flex: 1; display: flex; flex-direction: column; gap: 28px; }}
  #u-bub {{
    align-self: flex-end; max-width: 780px; background: #F1F5F9;
    padding: 20px 28px; border-radius: 24px 24px 6px 24px;
    font-size: 29px; font-weight: 600; color: #0F172A; display: none;
  }}
  #a-row {{ display: none; gap: 20px; align-items: flex-start; max-width: 960px; }}
  #a-ico {{
    width: 60px; height: 60px; border-radius: 18px; background: #FFFFFF;
    border: 1px solid rgba(15,23,42,0.10); display: flex; align-items: center; justify-content: center;
    box-shadow: 0 10px 26px rgba(37,99,235,0.16); flex-shrink: 0;
  }}
  #a-ico img {{ width: 42px; height: 42px; object-fit: contain; mix-blend-mode: multiply; }}
  #a-txt {{ font-size: 38px; font-weight: 700; color: #0F172A; line-height: 1.28; letter-spacing: -0.025em; }}
  #a-txt em {{ font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-weight: 400; color: #2563EB; font-size: 48px; }}
  #a-badges {{ display: flex; gap: 12px; margin-top: 22px; flex-wrap: wrap; }}
  .bdg {{ padding: 9px 18px; border-radius: 999px; font-size: 16px; font-weight: 700; background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; }}
  .bdg.v {{ background: #F5F3FF; color: #6D28D9; border-color: #DDD6FE; }}
  .bdg.g {{ background: #ECFDF5; color: #047857; border-color: #A7F3D0; }}
  #comp {{
    background: #FFFFFF; border: 2px solid #93C5FD; border-radius: 24px;
    padding: 18px 20px 18px 28px; display: flex; align-items: center; justify-content: space-between;
    box-shadow: 0 14px 36px rgba(37,99,235,0.12);
  }}
  #comp-txt {{ font-size: 27px; font-weight: 500; color: #0F172A; }}
  .cur {{ display: inline-block; width: 3px; height: 28px; background: #2563EB; vertical-align: -5px; margin-left: 3px; }}
  #send {{ width: 52px; height: 52px; border-radius: 16px; background: #CBD5E1; color: #fff; font-size: 26px; font-weight: 800; display: flex; align-items: center; justify-content: center; }}

  /* Shot 4: Prism Trio Over Real Spectrum */
  .prism-trio {{
    position: absolute; left: 0; right: 0; bottom: 110px;
    display: flex; align-items: center; justify-content: center; gap: 40px; z-index: 25;
  }}
  .p-pill {{
    background: rgba(255,255,255,0.92); border: 1px solid rgba(15,23,42,0.10);
    border-radius: 22px; padding: 24px 38px; text-align: center;
    box-shadow: 0 24px 60px rgba(15,23,42,0.14);
  }}
  .p-pill b {{ display: block; font-size: 30px; font-weight: 800; color: #0F172A; letter-spacing: -0.02em; }}
  .p-pill small {{ font-size: 17px; color: #475569; font-weight: 600; }}
  .p-arrow {{ font-size: 40px; font-weight: 800; color: #FFFFFF; text-shadow: 0 4px 16px rgba(15,23,42,0.4); }}

  /* Shot 5: Laptop + Clean Wide Terminal Overlay */
  #term-ov {{
    position: absolute; right: 76px; top: 50%; transform: translateY(-50%); width: 1060px;
    background: rgba(15,23,42,0.94); border-radius: 26px; padding: 38px 42px;
    border: 1px solid rgba(255,255,255,0.16);
    box-shadow: 0 36px 90px rgba(15,23,42,0.34); z-index: 25;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  #term-ov .cmd {{ font-size: 26px; line-height: 1.65; color: #F8FAFC; white-space: nowrap; overflow: hidden; }}
  #term-ov .cmd2 {{ font-size: 19px; line-height: 1.6; color: #93C5FD; white-space: nowrap; overflow: hidden; }}
  #term-badge {{
    display: inline-block; margin-top: 24px; padding: 11px 22px; border-radius: 12px;
    background: rgba(16,185,129,0.2); border: 1px solid rgba(52,211,153,0.55);
    color: #6EE7B7; font-size: 21px; font-weight: 700; opacity: 0;
  }}

  /* Shot 6: Animated Vertical Laser Playhead over Glass Timeline */
  #laser {{
    position: absolute; top: 0; bottom: 0; width: 4px; left: 10%;
    background: linear-gradient(180deg, rgba(37,99,235,0) 0%, #3B82F6 25%, #FFFFFF 50%, #7C3AED 75%, rgba(124,58,237,0) 100%);
    box-shadow: 0 0 28px 6px rgba(59,130,246,0.75); z-index: 25;
  }}

  /* Shot 8: Live 32-Bar Audio Spectrum Visualizer */
  #eq-wrap {{
    position: absolute; left: 160px; right: 160px; bottom: 84px; height: 220px;
    display: flex; align-items: flex-end; justify-content: space-between; gap: 14px; z-index: 25;
  }}
  .eq-bar {{
    flex: 1; height: 40px; border-radius: 999px;
    background: linear-gradient(180deg, #FFFFFF 0%, rgba(191,219,254,0.85) 100%);
    box-shadow: 0 10px 30px rgba(37,99,235,0.35);
  }}

  /* Shot 10: Finale Hero */
  #fin-logo {{ width: 184px; height: 184px; object-fit: contain; mix-blend-mode: multiply; }}
  #fin-title {{ font-family: "Anton", sans-serif; font-size: 192px; line-height: 0.88; color: #0F172A; letter-spacing: 0.02em; }}
  #fin-sub {{ font-family: "Instrument Serif", Georgia, serif; font-style: italic; font-size: 56px; color: #334155; margin-top: 6px; }}
  #fin-cta {{ display: flex; gap: 20px; margin-top: 34px; align-items: center; }}
  .url-pill {{
    font-family: ui-monospace, monospace; font-size: 27px; font-weight: 700;
    background: rgba(255,255,255,0.95); color: #0F172A; padding: 17px 34px;
    border-radius: 999px; border: 1px solid rgba(15,23,42,0.12);
    box-shadow: 0 16px 40px rgba(15,23,42,0.10);
  }}
  .star-pill {{
    font-size: 25px; font-weight: 700; color: #FFFFFF;
    background: linear-gradient(120deg, #2563EB, #7C3AED);
    padding: 17px 34px; border-radius: 999px;
    box-shadow: 0 16px 40px rgba(37,99,235,0.35);
  }}
</style>
</head>
<body>
<div id="stage">
  <svg width="0" height="0" style="position:absolute">
    <defs><filter id="wb" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur id="wb-n" stdDeviation="0 0" /></filter></defs>
  </svg>

  <div id="wm"><img src="{imgs['logo']}" alt="" /><span>Klippo</span></div>

  <!-- SHOT 1: Full-Bleed Cinema Studio Opening (0 -> 4.5s) -->
  <div class="shot" id="s1">
    <img class="photo" id="p1" src="{imgs['studio']}" alt="" />
    <div class="scrim-dark"></div>
    <div class="hero-type">
      <div class="edge-tag">INTRODUCING KLIPPO v0.2.0</div>
      <div class="big-sans white" id="s1-w">MAKE</div>
    </div>
  </div>

  <!-- SHOT 2: Crisp Antigravity Desktop UI Hook over Blurred Studio World (4.5 -> 14.0s) -->
  <div class="shot" id="s2">
    <img class="photo" id="p2" src="{imgs['desk']}" alt="" />
    <div class="scrim-center"></div>
    <div id="ag-shell">
      <aside id="ag-side">
        <div class="dots"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span></div>
        <div class="ag-logo-row"><span class="ag-orb"></span>Antigravity</div>
        <div class="sb on">+ New Chat</div>
        <div class="sb">Projects</div>
        <div class="sb">Plugins · MCP</div>
        <div class="sb">Skills</div>
      </aside>
      <main id="ag-main">
        <div id="ag-top">
          <div style="font-size:20px;font-weight:700;color:#0F172A;">Video Studio</div>
          <div class="mpill">● Klippo MCP Connected</div>
        </div>
        <div id="thread">
          <div id="u-bub"></div>
          <div id="a-row">
            <div id="a-ico"><img src="{imgs['logo']}" alt="" /></div>
            <div>
              <div style="font-size:14px;font-weight:800;color:#2563EB;margin-bottom:8px;">ANTIGRAVITY · KLIPPO MCP</div>
              <div id="a-txt"></div>
              <div id="a-badges">
                <span class="bdg">v0.2.0</span>
                <span class="bdg g">Apache-2.0</span>
                <span class="bdg v">39 MCP Tools</span>
              </div>
            </div>
          </div>
        </div>
        <div id="comp">
          <div id="comp-txt"></div>
          <div id="send">↑</div>
        </div>
      </main>
    </div>
  </div>

  <!-- SHOT 3: Cascading Subscription Cards (14.0 -> 18.5s) -->
  <div class="shot" id="s3">
    <img class="photo" id="p3" src="{imgs['cards']}" alt="" />
    <div class="scrim-light"></div>
    <div class="hero-type">
      <div class="edge-tag" style="color:#DC2626;">THE PROBLEM · $150/MO?</div>
      <div class="big-sans" id="s3-w">STOP</div>
    </div>
  </div>

  <!-- SHOT 4: Optical Prism Light Spectrum (18.5 -> 24.0s) -->
  <div class="shot" id="s4">
    <img class="photo" id="p4" src="{imgs['prism']}" alt="" />
    <div class="scrim-light"></div>
    <div class="hero-type" style="justify-content:flex-start; padding-top:96px;">
      <div class="edge-tag" style="color:#2563EB;">THE SOLUTION</div>
      <div class="big-sans" style="font-size:132px;">ONE ENGINE.</div>
    </div>
    <div class="prism-trio">
      <div class="p-pill" id="pp-1"><b>Your Agent</b><small>The creative brain</small></div>
      <div class="p-arrow">→</div>
      <div class="p-pill" id="pp-2" style="border:2px solid #2563EB;"><b>Klippo MCP</b><small>39 deterministic tools</small></div>
      <div class="p-arrow">→</div>
      <div class="p-pill" id="pp-3"><b>Your PC</b><small>Zero cloud uploads</small></div>
    </div>
  </div>

  <!-- SHOT 5: Brushed Aluminum Hardware + Clean Terminal (24.0 -> 29.5s) -->
  <div class="shot" id="s5">
    <img class="photo" id="p5" src="{imgs['laptop']}" alt="" />
    <div class="scrim-left"></div>
    <div id="term-ov">
      <div class="dots" style="margin-bottom:24px;"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span></div>
      <div class="cmd"><span style="color:#60A5FA;font-weight:700;">$ </span><span id="tc1"></span><span class="cur" id="tcur"></span></div>
      <div class="cmd2" id="tc2"></div>
      <div id="term-badge">✔ 39 tools ready · local stdio · zero Node.js</div>
    </div>
  </div>

  <!-- SHOT 6: Floating Glass Timeline + Sweeping Laser Playhead (29.5 -> 34.5s) -->
  <div class="shot" id="s6">
    <img class="photo" id="p6" src="{imgs['timeline']}" alt="" />
    <div class="scrim-light"></div>
    <div id="laser"></div>
    <div class="hero-type" style="justify-content:flex-start; padding-top:86px;">
      <div class="edge-tag" style="color:#7C3AED;">UNIFIED SCENE GRAPH</div>
      <div class="big-sans" style="font-size:150px;">ONE CLOCK.</div>
    </div>
  </div>

  <!-- SHOT 7: Sweeping Cinema Film Frames Ribbon (34.5 -> 39.5s) -->
  <div class="shot" id="s7">
    <img class="photo" id="p7" src="{imgs['frames']}" alt="" />
    <div class="scrim-dark"></div>
    <div class="hero-type">
      <div class="big-sans white" id="s7-w" style="font-size:210px;">SPRINGS.</div>
    </div>
  </div>

  <!-- SHOT 8: Sculptural Spectrum + Live 32-Bar Audio Visualizer (39.5 -> 44.5s) -->
  <div class="shot" id="s8">
    <img class="photo" id="p8" src="{imgs['prism']}" alt="" style="filter:hue-rotate(18deg) saturate(1.15);" />
    <div class="scrim-dark"></div>
    <div class="hero-type" style="justify-content:flex-start; padding-top:110px;">
      <div class="edge-tag">-14 LUFS · CC0 SOUND DESIGN</div>
      <div class="big-serif" style="font-size:210px;">hear every beat.</div>
    </div>
    <div id="eq-wrap">{bars_html}</div>
  </div>

  <!-- SHOT 9: Punchy Mantra Flash (44.5 -> 48.5s) -->
  <div class="shot" id="s9">
    <img class="photo" id="p9" src="{imgs['frames']}" alt="" style="filter:brightness(1.08) contrast(0.95);" />
    <div class="scrim-center"></div>
    <div class="hero-type">
      <div class="big-sans" id="s9-w" style="font-size:240px;">FREE.</div>
    </div>
  </div>

  <!-- SHOT 10: Serene Airy Finale + Concept B Logo (48.5 -> 54.0s) -->
  <div class="shot" id="s10">
    <img class="photo" id="p10" src="{imgs['hero']}" alt="" />
    <div class="hero-type">
      <img id="fin-logo" src="{imgs['logo']}" alt="Klippo" />
      <div id="fin-title">KLIPPO</div>
      <div id="fin-sub">Open-source. Local-first. Yours.</div>
      <div id="fin-cta">
        <div class="url-pill">github.com/LavSarkari/Klippo</div>
        <div class="star-pill">★ Star on GitHub</div>
      </div>
      <div style="margin-top:26px;font-size:20px;font-weight:600;color:#475569;letter-spacing:0.04em;">
        Built by LavSarkari · v0.2.0 · Apache-2.0
      </div>
    </div>
  </div>

  <div id="flash"></div>
  <div id="prog"></div>
</div>

<script>
const PROMPT_TEXT = "{prompt_js}";
const PROMPT_KEYS = {pk_json};
const PROMPT_ENTER = {p_enter};
const INST1 = "{inst1_js}";
const INST2 = "{inst2_js}";
const AI_WORDS = [
  {{ t: "Meet", h: false }}, {{ t: "Klippo", h: true }}, {{ t: "—", h: false }},
  {{ t: "an", h: false }}, {{ t: "open-source", h: false }}, {{ t: "video", h: false }},
  {{ t: "MCP", h: false }}, {{ t: "built", h: false }}, {{ t: "by", h: false }},
  {{ t: "LavSarkari.", h: true }}
];

function sp(t, p) {{
  return (window.KlippoMotion && window.KlippoMotion.spring)
    ? window.KlippoMotion.spring(Math.max(0, t), p || "snappy")
    : Math.min(1, Math.max(0, 1 - Math.pow(1 - Math.min(1, Math.max(0, t / 0.38)), 3)));
}}
function cl(x, a, b) {{ return Math.max(a, Math.min(b, x)); }}
function vis(id, t, t0, t1, fi, fo) {{
  const el = document.getElementById(id);
  const op = (t < t0 || t > t1) ? 0 : Math.min(cl((t - t0) / fi, 0, 1), cl((t1 - t) / fo, 0, 1));
  el.style.opacity = String(op);
  return op;
}}
function kb(id, p, s0, s1, x0, x1, y0, y1) {{
  const s = s0 + (s1 - s0) * p;
  const x = x0 + (x1 - x0) * p;
  const y = y0 + (y1 - y0) * p;
  document.getElementById(id).style.transform = `translate(${{x.toFixed(1)}}px, ${{y.toFixed(1)}}px) scale(${{s.toFixed(4)}})`;
}}

window.renderFrame = function(i, t) {{
  document.getElementById("prog").style.width = (cl(t / 54.0, 0, 1) * 100).toFixed(2) + "%";
  document.getElementById("wm").style.opacity = String(t < 48.2 ? 1 : cl((48.6 - t) / 0.4, 0, 1));

  // Crisp optical white flashes on major cuts
  let fl = 0;
  [4.5, 14.0, 18.5, 24.0, 29.5, 34.5, 39.5, 44.5, 48.5].forEach(c => {{
    const d = Math.abs(t - c);
    if (d < 0.14) fl = Math.max(fl, (1 - d / 0.14) * 0.72);
  }});
  document.getElementById("flash").style.opacity = fl.toFixed(3);

  // SHOT 1 (0 -> 4.5s)
  if (vis("s1", t, 0, 4.6, 0.25, 0.2) > 0) {{
    kb("p1", cl(t / 4.5, 0, 1), 1.0, 1.12, 0, -28, 0, -14);
    const w = t < 1.55 ? "MAKE" : t < 2.85 ? "REAL" : "CINEMA.";
    const wt = t < 1.55 ? t : t < 2.85 ? t - 1.55 : t - 2.85;
    const el = document.getElementById("s1-w");
    el.textContent = w;
    el.className = w === "CINEMA." ? "big-serif" : "big-sans white";
    const s = sp(wt, "snappy");
    el.style.transform = `translateY(${{((1 - s) * 44).toFixed(1)}}px) scale(${{(0.78 + 0.22 * s).toFixed(4)}})`;
  }}

  // SHOT 2 (4.5 -> 14.0s)
  if (vis("s2", t, 4.4, 14.1, 0.25, 0.2) > 0) {{
    kb("p2", cl((t - 4.4) / 9.7, 0, 1), 1.04, 1.14, 0, 24, 0, -12);
    const sh = document.getElementById("ag-shell");
    const en = sp(t - 4.5, "editorial");
    let sc = 0.90 + 0.10 * en, cx = 0, cy = 0, bx = 0;
    if (t >= 9.95 && t < 10.95) {{
      const p = cl((t - 9.95) / 1.0, 0, 1);
      const b = Math.sin(p * Math.PI);
      sc = 1.0 + b * 0.42 + (p > 0.5 ? (p - 0.5) * 0.24 : 0);
      cx = b * -72; cy = p * 74; bx = b * 14;
    }} else if (t >= 10.95) {{
      sc = 1.12; cy = 74;
    }}
    sh.style.transform = `translate(${{cx.toFixed(1)}}px, ${{cy.toFixed(1)}}px) scale(${{sc.toFixed(4)}})`;
    const bn = document.getElementById("wb-n");
    if (bx > 0.4) {{ bn.setAttribute("stdDeviation", `${{bx.toFixed(1)}} 3`); sh.style.filter = "url(#wb)"; }}
    else sh.style.filter = "none";

    const tMs = t * 1000;
    const ct = document.getElementById("comp-txt");
    const sb = document.getElementById("send");
    const ub = document.getElementById("u-bub");
    if (tMs < PROMPT_ENTER) {{
      let c = 0;
      for (let k = 0; k < PROMPT_KEYS.length; k++) if (tMs >= PROMPT_KEYS[k]) c = k + 1;
      const bk = Math.floor(t * 2.4) % 2 === 0 ? 1 : 0;
      ct.innerHTML = PROMPT_TEXT.slice(0, c) + `<span class="cur" style="opacity:${{bk}};"></span>`;
      sb.style.background = c > 0 ? "#2563EB" : "#CBD5E1";
      ub.style.display = "none";
    }} else {{
      ct.innerHTML = `<span style="color:#94A3B8;">Ask Antigravity anything…</span>`;
      sb.style.background = "#2563EB";
      ub.style.display = "block";
      ub.textContent = PROMPT_TEXT;
    }}
    const ar = document.getElementById("a-row");
    if (t >= 10.6) {{
      ar.style.display = "flex";
      const shown = Math.floor(cl((t - 10.75) / 0.22, 0, AI_WORDS.length));
      document.getElementById("a-txt").innerHTML = AI_WORDS.slice(0, shown).map(w => w.h ? `<em>${{w.t}}</em>` : w.t).join(" ");
      document.getElementById("a-badges").style.opacity = String(cl(sp(t - 12.1, "bouncy"), 0, 1));
    }} else {{
      ar.style.display = "none";
    }}
  }}

  // SHOT 3 (14.0 -> 18.5s)
  if (vis("s3", t, 13.9, 18.6, 0.2, 0.2) > 0) {{
    kb("p3", cl((t - 13.9) / 4.7, 0, 1), 1.0, 1.14, -20, 30, 0, -24);
    const w = t < 15.5 ? "STOP" : t < 16.9 ? "BURNING" : "CREDITS.";
    const wt = t < 15.5 ? t - 14.0 : t < 16.9 ? t - 15.5 : t - 16.9;
    const el = document.getElementById("s3-w");
    el.textContent = w;
    el.className = w === "CREDITS." ? "big-serif grad" : "big-sans";
    const s = sp(wt, "snappy");
    el.style.transform = `scale(${{(0.76 + 0.24 * s).toFixed(4)}})`;
  }}

  // SHOT 4 (18.5 -> 24.0s)
  if (vis("s4", t, 18.4, 24.1, 0.22, 0.22) > 0) {{
    kb("p4", cl((t - 18.4) / 5.7, 0, 1), 1.0, 1.10, -24, 18, 0, -10);
    [["pp-1", 19.6], ["pp-2", 20.8], ["pp-3", 22.0]].forEach(([id, ts]) => {{
      const s = sp(t - ts, "bouncy");
      const el = document.getElementById(id);
      el.style.opacity = String(cl(s, 0, 1));
      el.style.transform = `translateY(${{((1 - s) * 40).toFixed(1)}}px) scale(${{(0.9 + 0.1 * s).toFixed(3)}})`;
    }});
  }}

  // SHOT 5 (24.0 -> 29.5s)
  if (vis("s5", t, 23.9, 29.6, 0.22, 0.22) > 0) {{
    kb("p5", cl((t - 23.9) / 5.7, 0, 1), 1.02, 1.12, 0, -20, 0, -8);
    const p1 = cl((t - 24.3) / 1.5, 0, 1);
    const p2 = cl((t - 25.8) / 2.2, 0, 1);
    document.getElementById("tc1").textContent = INST1.slice(0, Math.floor(p1 * INST1.length));
    document.getElementById("tc2").textContent = INST2.slice(0, Math.floor(p2 * INST2.length));
    document.getElementById("tcur").style.opacity = String(Math.floor(t * 3) % 2 === 0 ? 1 : 0);
    document.getElementById("term-badge").style.opacity = String(cl(sp(t - 28.1, "bouncy"), 0, 1));
  }}

  // SHOT 6 (29.5 -> 34.5s)
  if (vis("s6", t, 29.4, 34.6, 0.22, 0.22) > 0) {{
    kb("p6", cl((t - 29.4) / 5.2, 0, 1), 1.04, 1.12, -26, 26, 0, 0);
    const lx = 12 + cl((t - 29.5) / 4.8, 0, 1) * 76;
    document.getElementById("laser").style.left = lx.toFixed(2) + "%";
  }}

  // SHOT 7 (34.5 -> 39.5s)
  if (vis("s7", t, 34.4, 39.6, 0.22, 0.22) > 0) {{
    kb("p7", cl((t - 34.4) / 5.2, 0, 1), 1.02, 1.14, 32, -32, 0, -10);
    const seq = ["SPRINGS.", "BRANCHES.", "CUSTOM HTML.", "ZERO NODE.JS."];
    const idx = Math.min(3, Math.max(0, Math.floor((t - 34.5) / 1.25)));
    const lt = (t - 34.5) - idx * 1.25;
    const el = document.getElementById("s7-w");
    el.textContent = seq[idx];
    const s = sp(lt, "snappy");
    el.style.transform = `translateY(${{((1 - s) * 40).toFixed(1)}}px) scale(${{(0.82 + 0.18 * s).toFixed(4)}})`;
  }}

  // SHOT 8 (39.5 -> 44.5s)
  if (vis("s8", t, 39.4, 44.6, 0.22, 0.22) > 0) {{
    kb("p8", cl((t - 39.4) / 5.2, 0, 1), 1.08, 1.0, 0, 22, 0, 14);
    for (let k = 0; k < 32; k++) {{
      const wave = 0.28 + 0.72 * Math.abs(Math.sin(t * 6.5 + k * 0.42)) * (0.55 + 0.45 * Math.sin(t * 2.3 + k * 0.18));
      document.getElementById("eq-" + k).style.height = (26 + wave * 186).toFixed(1) + "px";
    }}
  }}

  // SHOT 9 (44.5 -> 48.5s)
  if (vis("s9", t, 44.4, 48.6, 0.2, 0.2) > 0) {{
    kb("p9", cl((t - 44.4) / 4.2, 0, 1), 1.12, 1.02, -18, 18, 0, 0);
    const w = t < 45.75 ? "FREE." : t < 47.0 ? "LOCAL." : "YOURS.";
    const wt = t < 45.75 ? t - 44.5 : t < 47.0 ? t - 45.75 : t - 47.0;
    const el = document.getElementById("s9-w");
    el.textContent = w;
    el.className = w === "YOURS." ? "big-serif grad" : "big-sans";
    const s = sp(wt, "snappy");
    el.style.transform = `scale(${{(0.78 + 0.22 * s).toFixed(4)}})`;
  }}

  // SHOT 10 (48.5 -> 54.0s)
  if (vis("s10", t, 48.4, 54.1, 0.3, 0.3) > 0) {{
    kb("p10", cl((t - 48.4) / 5.6, 0, 1), 1.0, 1.08, 0, 0, 0, -10);
    const s = sp(t - 48.5, "editorial");
    const fy = Math.sin((t - 48.5) * 1.9) * 8;
    document.getElementById("fin-logo").style.transform = `translateY(${{((1 - s) * 32 + fy).toFixed(1)}}px) scale(${{(0.84 + 0.16 * s).toFixed(4)}})`;
  }}
}};
</script>
</body>
</html>"""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if PROJ_DIR.exists():
        shutil.rmtree(PROJ_DIR)

    print("[1/6] Creating 1920x1080 project via klippo_project_create...")
    assert klippo_project_create(str(PROJ_DIR), "Klippo Director Cut", aspect_ratio="16:9", fps=float(FPS))["ok"]

    print("[2/6] Synthesizing CC0 SFX via klippo_audio_synth_sfx...")
    assert klippo_audio_synth_sfx(str(PROJ_DIR / "assets"))["ok"]

    print("[3/6] Mixing 54s stereo keynote score + mechanical typing SFX...")
    pk, pe = _prompt_key_times_ms()
    ik, ie = _install_key_times_ms()
    audio_wav = PROJ_DIR / "media" / "dc_audio_master.wav"
    build_audio_master(PROJ_DIR / "assets" / "sfx", audio_wav, pk, pe, ik, ie)

    print("[4/6] Rendering TRUE 1920x1080 10-shot film via klippo_scene_render_html (fast JPEG)...")
    html = build_html(pk, pe)
    v_res = klippo_scene_render_html(
        str(PROJ_DIR),
        html,
        "dc_visual_master.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps=FPS,
        duration_ms=DURATION_MS,
        output_mode="mp4",
        capture_format="jpeg",
        jpeg_quality=92,
    )
    assert v_res["ok"], v_res
    print("  ->", v_res["summary"])

    print("[5/6] Assembling & rendering final -14 LUFS 1080p MP4 via Klippo MCP...")
    v_imp = klippo_media_import(str(PROJ_DIR), str(PROJ_DIR / "media" / "dc_visual_master.mp4"), mode="reference", role="primary")
    a_imp = klippo_media_import(str(PROJ_DIR), str(audio_wav), mode="reference", role="music")
    assert v_imp["ok"] and a_imp["ok"]
    assert klippo_timeline_apply_ops(
        str(PROJ_DIR),
        "Assemble Director Cut",
        [
            {"op": "add_clip", "clip_id": "clp_dc", "asset_id": v_imp["data"]["asset_id"], "src_in_ms": 0, "src_out_ms": DURATION_MS},
            {"op": "add_audio_clip", "clip_id": "aud_dc", "asset_id": a_imp["data"]["asset_id"], "role": "music", "tl_start_ms": 0, "tl_end_ms": DURATION_MS, "src_in_ms": 0, "src_out_ms": DURATION_MS, "gain_db": 0.0},
        ],
    )["ok"]
    ren = klippo_render_video(str(PROJ_DIR), profile="final", target_lufs=-14.0, render_mode="ffmpeg")
    assert ren["ok"], ren
    final_mp4 = OUT_DIR / "klippo_director_cut_1080p.mp4"
    shutil.copy2(ren["data"]["artifact_path"], final_mp4)
    print("  -> Final 1080p MP4:", final_mp4, f"({final_mp4.stat().st_size:,} bytes)")

    print("[6/6] Running klippo_qa_inspect & building 12-frame contact sheet...")
    qa = klippo_qa_inspect(str(PROJ_DIR), timestamps_ms=[3200, 10400, 21500, 50000])
    assert qa["ok"], qa
    print("  -> QA:", qa["summary"])

    cs_path = OUT_DIR / "klippo_director_cut_contact_sheet.png"
    sample_ts = [0.7, 3.3, 8.2, 10.4, 12.2, 17.3, 22.8, 28.4, 32.0, 36.2, 42.0, 51.0]
    ins: list[str] = []
    for idx, ts in enumerate(sample_ts):
        fp = OUT_DIR / f"_dc_{idx:02d}.png"
        subprocess.run(["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", "scale=640:360", str(fp)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ins.extend(["-i", str(fp)])
    fc = "".join(f"[{i}:v]" for i in range(12)) + "xstack=inputs=12:layout=0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0|0_h0+h3|w0_h0+h3|w0+w1_h0+h3|0_h0+h3+h6|w0_h0+h3+h6|w0+w1_h0+h3+h6[out]"
    subprocess.run(["ffmpeg", "-y", *ins, "-filter_complex", fc, "-map", "[out]", str(cs_path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("  -> Contact sheet:", cs_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

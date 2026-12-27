"""Deterministic FFmpeg camera moves and transitions.

Supports all six core short-form camera moves using pure FFmpeg filtergraphs
(zero Chromium dependency, works on CPU-only 8 GB laptops):

- ``zoom_out``: Opening ease-out zoom from ``from_scale`` down to ``to_scale``.
- ``punch_in``: Crisp zoom-in at ``at_ms`` onto an optional focal point.
- ``head_lock``: Locked framing anchored to a normalized head point ``(x, y)``.
- ``shake``: Seeded damped micro-shake on impact beats at ``at_ms``.
- ``whip``: Fast directional horizontal/vertical whip-pan at clip entry.
- ``glide``: Smooth pan across a slightly zoomed canvas (board/editorial feel).
"""

from __future__ import annotations

from typing import Any

SUPPORTED_CAMERA_MOVES = (
    "zoom_out",
    "punch_in",
    "head_lock",
    "shake",
    "whip",
    "glide",
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _build_single_zoom_expr(kf: dict[str, Any], fps: float) -> tuple[str, str, str, float, float]:
    """Return ``(z_expr, x_expr, y_expr, start_s, end_s)`` for FFmpeg ``zoompan``."""
    move = str(kf.get("move") or kf.get("type") or "").lower().strip()
    at_s = max(0.0, float(kf.get("at_ms", 0)) / 1000.0)
    dur_s = max(0.08, float(kf.get("duration_ms", 450)) / 1000.0)
    end_s = at_s + dur_s
    seed = int(kf.get("seed", 42))
    fx = _clamp(kf.get("focus_x", 0.5), 0.1, 0.9)
    fy = _clamp(kf.get("focus_y", 0.5), 0.1, 0.9)

    t = f"((in/{fps:.4f})-{at_s:.4f})"
    p = f"clip({t}/{dur_s:.4f},0,1)"
    ease_out = f"(1-pow(1-{p},3))"
    # Smooth cubic ease-in-out: 3p^2 - 2p^3
    ease_in_out = f"({p}*{p}*(3-2*{p}))"
    # Exponential whip ease-out that snaps hard into the landing frame
    whip_snap = f"exp(-{p}*5.5)*(1-{p})"

    # Default centered crop for any zoom level
    cx = f"iw*{fx:.3f}-(iw/zoom*{fx:.3f})"
    cy = f"ih*{fy:.3f}-(ih/zoom*{fy:.3f})"

    if move == "zoom_out":
        z0 = _clamp(kf.get("from_scale", 1.18), 1.0, 2.5)
        z1 = _clamp(kf.get("to_scale", 1.0), 1.0, 2.5)
        z = f"{z0:.3f}+({z1 - z0:.3f})*{ease_out}"
        return z, cx, cy, at_s, end_s

    if move == "punch_in":
        z0 = _clamp(kf.get("from_scale", 1.0), 1.0, 2.5)
        z1 = _clamp(kf.get("to_scale", 1.16), 1.0, 2.5)
        z = f"if(lt(in/{fps:.4f},{at_s:.4f}),{z0:.3f},{z0:.3f}+({z1 - z0:.3f})*{ease_out})"
        return z, cx, cy, at_s, end_s

    if move == "head_lock":
        z_val = _clamp(kf.get("scale", 1.14), 1.02, 2.2)
        hx = _clamp(kf.get("head_x", 0.5), 0.15, 0.85)
        hy = _clamp(kf.get("head_y", 0.34), 0.15, 0.75)
        x = f"clip(iw*{hx:.3f}-iw/zoom/2,0,iw-iw/zoom)"
        y = f"clip(ih*{hy:.3f}-ih/zoom/2,0,ih-ih/zoom)"
        return f"{z_val:.3f}", x, y, at_s, end_s

    if move == "shake":
        amp_px = _clamp(kf.get("amplitude", 14.0), 1.0, 48.0)
        z_val = _clamp(kf.get("scale", 1.08), 1.04, 1.6)
        decay = f"if(between(in/{fps:.4f},{at_s:.4f},{end_s:.4f}),exp(-{t}*8.0),0)"
        # Slight horizontal/vertical harmonic shake scaled by 2x pre-upscale
        sx = f"sin(in*2.7+{seed})*{amp_px * 2.0:.2f}*{decay}"
        sy = f"cos(in*3.3+{seed * 2})*{amp_px * 2.0:.2f}*{decay}"
        x = f"clip(iw/2-iw/zoom/2+{sx},0,iw-iw/zoom)"
        y = f"clip(ih/2-ih/zoom/2+{sy},0,ih-ih/zoom)"
        return f"{z_val:.3f}", x, y, at_s, end_s

    if move == "whip":
        direction = str(kf.get("direction", "left")).lower()
        z_val = _clamp(kf.get("scale", 1.18), 1.08, 1.8)
        if direction == "right":
            x = f"clip(iw/2-iw/zoom/2-(iw-iw/zoom)*0.48*{whip_snap},0,iw-iw/zoom)"
            y = "ih/2-ih/zoom/2"
        elif direction == "up":
            x = "iw/2-iw/zoom/2"
            y = f"clip(ih/2-ih/zoom/2+(ih-ih/zoom)*0.48*{whip_snap},0,ih-ih/zoom)"
        elif direction == "down":
            x = "iw/2-iw/zoom/2"
            y = f"clip(ih/2-ih/zoom/2-(ih-ih/zoom)*0.48*{whip_snap},0,ih-ih/zoom)"
        else:  # left
            x = f"clip(iw/2-iw/zoom/2+(iw-iw/zoom)*0.48*{whip_snap},0,iw-iw/zoom)"
            y = "ih/2-ih/zoom/2"
        return f"{z_val:.3f}", x, y, at_s, end_s

    if move == "glide":
        z_val = _clamp(kf.get("scale", 1.14), 1.06, 2.0)
        x0 = _clamp(kf.get("from_x", 0.5), 0.0, 1.0)
        x1 = _clamp(kf.get("to_x", 0.5), 0.0, 1.0)
        y0 = _clamp(kf.get("from_y", 0.25), 0.0, 1.0)
        y1 = _clamp(kf.get("to_y", 0.75), 0.0, 1.0)
        px = f"({x0:.3f}+({x1 - x0:.3f})*{ease_in_out})"
        py = f"({y0:.3f}+({y1 - y0:.3f})*{ease_in_out})"
        x = f"clip((iw-iw/zoom)*{px},0,iw-iw/zoom)"
        y = f"clip((ih-ih/zoom)*{py},0,ih-ih/zoom)"
        return f"{z_val:.3f}", x, y, at_s, end_s

    # Simple static scale keyframe fallback (e.g. {"scale": 1.05})
    z_val = _clamp(kf.get("scale", 1.0), 1.0, 2.5)
    return f"{z_val:.3f}", cx, cy, at_s, end_s


def _compose_piecewise_expr(
    segments: list[tuple[float, float, str]],
    default_expr: str,
    fps: float,
) -> str:
    """Compose multiple time-ordered keyframe expressions into a single piecewise FFmpeg expression."""
    if len(segments) == 1:
        return segments[0][2]
    t_expr = f"(in/{fps:.4f})"
    expr = default_expr
    # Walk in reverse so earlier keyframes wrap later ones cleanly.
    # For the final keyframe, hold its value after its start time if it's a persistent move.
    for idx in range(len(segments) - 1, -1, -1):
        start_s, end_s, seg_expr = segments[idx]
        if idx == len(segments) - 1:
            expr = f"if(gte({t_expr},{start_s:.4f}),{seg_expr},{expr})"
        else:
            next_start = segments[idx + 1][0]
            bound_end = max(end_s, next_start)
            expr = f"if(between({t_expr},{start_s:.4f},{bound_end:.4f}),{seg_expr},{expr})"
    return expr


def extract_camera_fx_metadata(keyframes: list[dict[str, Any]]) -> dict[str, Any]:
    """Return optional motion-blur / flash / rotation metadata hints for downstream compositing."""
    meta: dict[str, Any] = {"whip_flash_ms": [], "shake_rotation": False}
    for kf in keyframes or []:
        move = str(kf.get("move") or kf.get("type") or "").lower().strip()
        if move == "whip" and kf.get("flash", False):
            meta["whip_flash_ms"].append(int(kf.get("at_ms", 0)))
        if move == "shake":
            meta["shake_rotation"] = True
    return meta


def build_camera_filters(
    keyframes: list[dict[str, Any]],
    out_w: int,
    out_h: int,
    fps_expr: str,
    fps_float: float,
) -> list[str]:
    """Compile clip ``camera_keyframes`` into a single upscaled, composed FFmpeg filter chain."""
    if not keyframes:
        return []
    active = [
        kf
        for kf in keyframes
        if (str(kf.get("move") or kf.get("type") or "").lower().strip())
        or ("scale" in kf and float(kf["scale"]) > 1.001)
    ]
    if not active:
        return []

    fps = max(1.0, float(fps_float))
    ordered = sorted(active, key=lambda k: max(0.0, float(k.get("at_ms", 0))))
    z_segs: list[tuple[float, float, str]] = []
    x_segs: list[tuple[float, float, str]] = []
    y_segs: list[tuple[float, float, str]] = []
    rot_terms: list[str] = []

    for kf in ordered:
        z_expr, x_expr, y_expr, start_s, end_s = _build_single_zoom_expr(kf, fps)
        z_segs.append((start_s, end_s, z_expr))
        x_segs.append((start_s, end_s, x_expr))
        y_segs.append((start_s, end_s, y_expr))

        move = str(kf.get("move") or kf.get("type") or "").lower().strip()
        if move == "shake":
            dur_s = max(0.08, end_s - start_s)
            seed = int(kf.get("seed", 42))
            deg = _clamp(kf.get("rotation_deg", 0.9), 0.1, 4.0)
            rad = deg * 0.017453292519943295
            t = f"(t-{start_s:.4f})"
            decay = f"if(between(t,{start_s:.4f},{start_s + dur_s:.4f}),exp(-{t}*8.0),0)"
            rot_terms.append(f"sin(t*28+{seed})*{rad:.5f}*{decay}")

    z_final = _compose_piecewise_expr(z_segs, "1.000", fps)
    x_final = _compose_piecewise_expr(x_segs, "iw/2-iw/zoom/2", fps)
    y_final = _compose_piecewise_expr(y_segs, "ih/2-ih/zoom/2", fps)

    # 2x pre-upscale eliminates integer pixel stepping jitter inside zoompan.
    up_w = max(2, out_w * 2)
    up_h = max(2, out_h * 2)
    chain = (
        f"scale={up_w}:{up_h}:flags=bicubic,"
        f"zoompan=z='{z_final}':x='{x_final}':y='{y_final}':"
        f"d=1:s={out_w}x{out_h}:fps={fps_expr}"
    )
    if rot_terms:
        angle = "+".join(rot_terms)
        chain += f",rotate='{angle}':fillcolor=black@0:ow={out_w}:oh={out_h}"
    return [chain]

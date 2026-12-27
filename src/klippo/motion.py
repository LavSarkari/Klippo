"""Deterministic closed-form damped spring physics engine for Klippo V2.

All functions are pure functions of time ``t`` (zero state accumulation) so
out-of-order and parallel frame rendering stay bit-for-bit reproducible.
Mirrored identically in ``src/klippo/runtime/motion.js`` (``window.KlippoMotion``).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

SPRING_PRESETS: dict[str, dict[str, float]] = {
    "snappy": {"stiffness": 380.0, "damping": 26.0, "mass": 1.0},
    "bouncy": {"stiffness": 260.0, "damping": 14.0, "mass": 1.0},
    "heavy": {"stiffness": 180.0, "damping": 22.0, "mass": 1.4},
    "gentle": {"stiffness": 120.0, "damping": 20.0, "mass": 1.0},
    "editorial": {"stiffness": 220.0, "damping": 28.0, "mass": 1.0},
    "whip": {"stiffness": 520.0, "damping": 32.0, "mass": 0.9},
}

VALID_REVEALS = ("masked_rise", "whip_wipe", "slam", "stamp", "fade_scale")
_CRIT_EPS = 1e-4


def resolve_spring_params(
    preset: str = "snappy",
    stiffness: float | None = None,
    damping: float | None = None,
    mass: float | None = None,
) -> tuple[float, float, float]:
    """Resolve spring ``(stiffness, damping, mass)`` from a preset and optional overrides."""
    if preset not in SPRING_PRESETS:
        valid = ", ".join(sorted(SPRING_PRESETS.keys()))
        raise ValueError(f"Unknown spring preset '{preset}'. Valid presets: {valid}")
    base = SPRING_PRESETS[preset]
    k = float(base["stiffness"] if stiffness is None else stiffness)
    c = float(base["damping"] if damping is None else damping)
    m = float(base["mass"] if mass is None else mass)
    if k <= 0.0:
        raise ValueError(f"Spring stiffness must be > 0, got {k}")
    if c < 0.0:
        raise ValueError(f"Spring damping must be >= 0, got {c}")
    if m <= 0.0:
        raise ValueError(f"Spring mass must be > 0, got {m}")
    return k, c, m


def spring_state(
    t: float,
    *,
    from_val: float = 0.0,
    to_val: float = 1.0,
    initial_velocity: float = 0.0,
    preset: str = "snappy",
    stiffness: float | None = None,
    damping: float | None = None,
    mass: float | None = None,
) -> tuple[float, float]:
    """Evaluate closed-form damped harmonic oscillator returning ``(value, velocity)``.

    Handles all three damping regimes analytically:
    - underdamped (``zeta < 1``)
    - critically damped (``|zeta - 1| < 1e-4``)
    - overdamped (``zeta > 1``)
    """
    k, c, m = resolve_spring_params(preset, stiffness, damping, mass)
    t_f = float(t)
    from_f = float(from_val)
    to_f = float(to_val)
    v0 = float(initial_velocity)

    if t_f <= 0.0:
        return (from_f, v0)

    x0 = from_f - to_f
    omega0 = math.sqrt(k / m)
    zeta = c / (2.0 * math.sqrt(k * m))

    if abs(zeta - 1.0) < _CRIT_EPS:
        # Critically damped
        b = v0 + omega0 * x0
        e = math.exp(-omega0 * t_f)
        x = to_f + e * (x0 + b * t_f)
        v = e * (b - omega0 * (x0 + b * t_f))
    elif zeta < 1.0:
        # Underdamped
        omega_d = omega0 * math.sqrt(1.0 - zeta * zeta)
        a = x0
        b = (v0 + zeta * omega0 * x0) / omega_d
        decay = zeta * omega0
        e = math.exp(-decay * t_f)
        cos_t = math.cos(omega_d * t_f)
        sin_t = math.sin(omega_d * t_f)
        x = to_f + e * (a * cos_t + b * sin_t)
        v = e * (
            (b * omega_d - a * decay) * cos_t
            - (a * omega_d + b * decay) * sin_t
        )
    else:
        # Overdamped
        gamma = omega0 * math.sqrt(zeta * zeta - 1.0)
        r1 = -zeta * omega0 + gamma
        r2 = -zeta * omega0 - gamma
        c1 = (v0 - r2 * x0) / (r1 - r2)
        c2 = x0 - c1
        e1 = math.exp(r1 * t_f)
        e2 = math.exp(r2 * t_f)
        x = to_f + c1 * e1 + c2 * e2
        v = c1 * r1 * e1 + c2 * r2 * e2

    return (x, v)


def spring_value(
    t: float,
    *,
    from_val: float = 0.0,
    to_val: float = 1.0,
    initial_velocity: float = 0.0,
    preset: str = "snappy",
    stiffness: float | None = None,
    damping: float | None = None,
    mass: float | None = None,
) -> float:
    """Return only the position ``value`` of the damped spring at time ``t``."""
    return spring_state(
        t,
        from_val=from_val,
        to_val=to_val,
        initial_velocity=initial_velocity,
        preset=preset,
        stiffness=stiffness,
        damping=damping,
        mass=mass,
    )[0]


def spring_velocity(
    t: float,
    *,
    from_val: float = 0.0,
    to_val: float = 1.0,
    initial_velocity: float = 0.0,
    preset: str = "snappy",
    stiffness: float | None = None,
    damping: float | None = None,
    mass: float | None = None,
) -> float:
    """Return only the analytic ``velocity`` of the damped spring at time ``t``."""
    return spring_state(
        t,
        from_val=from_val,
        to_val=to_val,
        initial_velocity=initial_velocity,
        preset=preset,
        stiffness=stiffness,
        damping=damping,
        mass=mass,
    )[1]


def anticipate_snap(
    t: float,
    *,
    delay: float = 0.0,
    dip_duration: float = 0.08,
    dip_amount: float = 0.07,
    preset: str = "snappy",
    stiffness: float | None = None,
    damping: float | None = None,
    mass: float | None = None,
) -> dict[str, Any]:
    """Anticipatory dip -> snap -> settle curve.

    Returns ``{"value": float, "velocity": float, "phase": str}`` where
    ``phase`` is one of ``"idle"``, ``"anticipation"``, ``"snap"``, or ``"done"``.
    """
    local_t = float(t) - float(delay)
    dip_dur = max(0.0, float(dip_duration))
    dip_amt = float(dip_amount)

    if local_t <= 0.0:
        return {"value": 0.0, "velocity": 0.0, "phase": "idle"}

    if dip_dur > 0.0 and local_t < dip_dur:
        u = local_t / dip_dur
        inv = 1.0 - u
        # Smooth quadratic wind-up reaching -dip_amount with zero velocity at u=1
        val = -dip_amt * (1.0 - inv * inv)
        vel = -dip_amt * 2.0 * inv / dip_dur
        return {"value": val, "velocity": vel, "phase": "anticipation"}

    snap_t = local_t - dip_dur
    val, vel = spring_state(
        snap_t,
        from_val=-dip_amt,
        to_val=1.0,
        initial_velocity=0.0,
        preset=preset,
        stiffness=stiffness,
        damping=damping,
        mass=mass,
    )
    phase = "done" if (abs(val - 1.0) < 1e-3 and abs(vel) < 1e-2) else "snap"
    return {"value": val, "velocity": vel, "phase": phase}


def motion_fx(
    vx: float,
    vy: float,
    dscale: float = 0.0,
    *,
    blur_scale: float = 0.012,
    max_blur_px: float = 18.0,
    blur_threshold: float = 1.0,
    squash_amount: float = 0.00018,
    max_squash: float = 0.14,
) -> dict[str, Any]:
    """Compute directional motion blur (px) and area-conserving squash/stretch."""
    vx_f = float(vx)
    vy_f = float(vy)
    ds_f = float(dscale)

    raw_bx = abs(vx_f) * float(blur_scale)
    raw_by = abs(vy_f) * float(blur_scale)
    thresh = float(blur_threshold)
    cap = float(max_blur_px)

    blur_x = min(cap, raw_bx) if raw_bx >= thresh else 0.0
    blur_y = min(cap, raw_by) if raw_by >= thresh else 0.0
    active = (blur_x > 0.0) or (blur_y > 0.0)

    raw_sq = (abs(vx_f) - abs(vy_f)) * float(squash_amount) + ds_f * float(squash_amount) * 50.0
    limit = float(max_squash)
    scale_x = max(1.0 - limit, min(1.0 + limit, 1.0 + raw_sq))
    scale_y = 1.0 / scale_x

    return {
        "blur_x": blur_x,
        "blur_y": blur_y,
        "active": active,
        "scale_x": scale_x,
        "scale_y": scale_y,
    }


def stagger_delay(
    index: int,
    *,
    base_delay: float = 0.06,
    step: float = 0.065,
    curve: str = "linear",
) -> float:
    """Compute staggered entry delay (seconds) for sibling element ``index``."""
    idx = int(index)
    base = float(base_delay)
    st = float(step)
    if idx <= 0:
        return base
    if curve == "ease_out":
        return base + st * (idx ** 0.85)
    if curve == "ease_in":
        return base + st * (idx ** 1.15)
    return base + idx * st


class MotionConfig(BaseModel):
    """Pydantic v2 motion physics profile attached to styles and SceneBeats."""

    preset: str = "snappy"
    hero_preset: str = "heavy"
    reveal: Literal["masked_rise", "whip_wipe", "slam", "stamp", "fade_scale"] = "masked_rise"
    stagger_ms: int = Field(default=65, ge=0, le=1000)
    motion_blur: bool = True
    anticipation: bool = True
    cadence_fps: int | None = Field(default=None, ge=1, le=120)

    @field_validator("preset", "hero_preset")
    @classmethod
    def _validate_preset_name(cls, v: str) -> str:
        if v not in SPRING_PRESETS:
            valid = ", ".join(sorted(SPRING_PRESETS.keys()))
            raise ValueError(f"Unknown spring preset '{v}'. Valid presets: {valid}")
        return v

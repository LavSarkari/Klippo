"""Cross-platform subject segmentation / alpha matting interface (Linux, Windows, Mac).

Avoids GPL-3.0 Robust Video Matting (RVM). Supports optional Apache-2.0
``mediapipe`` (``klippo[depth]``) when installed and provides a clean
graceful fallback when unavailable so renders never fail.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError

_DEFAULT_MODEL_CANDIDATES = (
    "selfie_segmenter.tflite",
    "selfie_multiclass_256x256.tflite",
    "selfie_segmenter.task",
    "image_segmenter.task",
)


def _find_segmenter_model(
    model_path: str | Path | None = None,
    project_dir: str | Path | None = None,
) -> Path | None:
    """Locate an actually existing local .tflite/.task segmentation model file."""
    search_roots: list[Path] = []
    if model_path:
        cand = Path(model_path).expanduser().resolve()
        if cand.is_file() and cand.suffix.lower() in (".tflite", ".task"):
            return cand
    env_model = os.environ.get("KLIPPO_SEGMENTER_MODEL")
    if env_model:
        cand = Path(env_model).expanduser().resolve()
        if cand.is_file() and cand.suffix.lower() in (".tflite", ".task"):
            return cand

    if project_dir:
        pdir = Path(project_dir).expanduser().resolve()
        search_roots.append(pdir / ".cache" / "models")
        search_roots.append(pdir / "models")

    data_dir = os.environ.get("KLIPPO_DATA_DIR")
    if data_dir:
        search_roots.append(Path(data_dir).expanduser().resolve() / "models")
    search_roots.append(Path.home() / ".klippo" / "models")

    for root in search_roots:
        if not root.is_dir():
            continue
        for name in _DEFAULT_MODEL_CANDIDATES:
            cand = root / name
            if cand.is_file():
                return cand
        for ext in ("*.tflite", "*.task"):
            hits = sorted(root.glob(ext))
            if hits:
                return hits[0]
    return None


def depth_available(
    *,
    model_path: str | Path | None = None,
    project_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Honestly report whether a runnable subject segmentation backend exists."""
    mp_ok = False
    has_solutions = False
    has_tasks_segmenter = False
    try:
        import mediapipe as mp  # type: ignore[import-not-found]

        mp_ok = True
        has_solutions = bool(
            hasattr(mp, "solutions")
            and hasattr(mp.solutions, "selfie_segmentation")
            and hasattr(mp.solutions.selfie_segmentation, "SelfieSegmentation")
        )
        try:
            vision = getattr(getattr(mp, "tasks", None), "vision", None)
            has_tasks_segmenter = bool(vision is not None and hasattr(vision, "ImageSegmenter"))
        except Exception:
            has_tasks_segmenter = False
    except ImportError:
        mp_ok = False

    try:
        import cv2  # noqa: F401

        cv_ok = True
    except ImportError:
        cv_ok = False

    found_model = _find_segmenter_model(model_path=model_path, project_dir=project_dir)

    active_backend: str | None = None
    reason: str | None = None
    if cv_ok and has_tasks_segmenter and found_model is not None:
        active_backend = "mediapipe_tasks"
    elif cv_ok and has_solutions:
        active_backend = "mediapipe_solutions"
    elif not mp_ok or not cv_ok:
        missing = []
        if not mp_ok:
            missing.append("mediapipe")
        if not cv_ok:
            missing.append("opencv")
        reason = f"Missing package(s): {', '.join(missing)}"
    elif has_tasks_segmenter and found_model is None:
        reason = (
            "mediapipe.tasks ImageSegmenter is installed (legacy mp.solutions was removed), "
            "but no local .tflite/.task segmentation model file was found. "
            "Place selfie_segmenter.tflite in ~/.klippo/models/ or set KLIPPO_SEGMENTER_MODEL."
        )
    else:
        reason = "No usable MediaPipe segmentation backend found."

    ready = active_backend is not None
    return {
        "mediapipe_installed": mp_ok,
        "opencv_installed": cv_ok,
        "has_solutions_api": has_solutions,
        "has_tasks_api": has_tasks_segmenter,
        "model_path": str(found_model) if found_model else None,
        "active_backend": active_backend,
        "ready": ready,
        "reason": reason,
        "supported_backends": [
            "mediapipe_tasks (Apache-2.0, requires .tflite/.task model)",
            "mediapipe_solutions (legacy MediaPipe < 0.10.x)",
            "foreground_fallback",
        ],
    }


def check_safe_zone_collision(
    caption_y_norm: float,
    face_bbox: dict[str, float] | None,
    *,
    safe_top: float = 0.08,
    safe_bottom: float = 0.88,
) -> list[dict[str, Any]]:
    """Zero-token QA helper: flag captions outside platform safe zones or covering face."""
    issues: list[dict[str, Any]] = []
    if caption_y_norm < safe_top or caption_y_norm > safe_bottom:
        issues.append(
            {
                "rule": "safe_zone",
                "status": "warn",
                "detail": f"Caption y={caption_y_norm:.2f} outside safe band [{safe_top:.2f}, {safe_bottom:.2f}].",
            }
        )
    if face_bbox:
        fy0 = float(face_bbox.get("y0", 0.0))
        fy1 = float(face_bbox.get("y1", 0.0))
        if fy0 <= caption_y_norm <= fy1:
            issues.append(
                {
                    "rule": "face_occlusion",
                    "status": "warn",
                    "detail": f"Caption y={caption_y_norm:.2f} overlaps detected face bbox [{fy0:.2f}, {fy1:.2f}].",
                }
            )
    return issues


def _soft_feather_mask(
    prob_mask: Any,
    prev_alpha: Any | None,
    cv2_mod: Any,
    np_mod: Any,
    *,
    ema_weight: float = 0.65,
) -> tuple[Any, Any]:
    """Convert a float probability mask [0..1] into a soft-feathered, temporally smoothed uint8 alpha matte."""
    raw = np_mod.clip(prob_mask.astype("float32"), 0.0, 1.0)
    # Soft sigmoid-like ramp avoids harsh binary cutout steps while keeping hair transitions clean.
    soft = np_mod.clip((raw - 0.25) / 0.55, 0.0, 1.0)
    # Smoothstep curve for natural edge falloff.
    soft = soft * soft * (3.0 - 2.0 * soft)

    # Edge-preserving bilateral filter suppresses halo chatter without blurring silhouette corners.
    try:
        soft = cv2_mod.bilateralFilter(soft, d=5, sigmaColor=0.12, sigmaSpace=5.0)
    except Exception:
        soft = cv2_mod.GaussianBlur(soft, (5, 5), 0)

    # Light Gaussian feather for clean anti-aliased blending against behind-head typography.
    soft = cv2_mod.GaussianBlur(soft, (5, 5), 0)

    # Temporal EMA smoothing reduces frame-to-frame mask chatter.
    if prev_alpha is not None and prev_alpha.shape == soft.shape:
        w = max(0.05, min(0.95, float(ema_weight)))
        smoothed = w * soft + (1.0 - w) * prev_alpha
    else:
        smoothed = soft

    mask_u8 = np_mod.clip(smoothed * 255.0, 0, 255).astype("uint8")
    return mask_u8, smoothed


def _load_face_cascade(cv2_mod: Any) -> Any | None:
    """Load OpenCV Haar frontal face cascade if available."""
    try:
        data_dir = getattr(cv2_mod, "data", None)
        if data_dir is None or not hasattr(data_dir, "haarcascades"):
            return None
        xml_path = Path(data_dir.haarcascades) / "haarcascade_frontalface_default.xml"
        if not xml_path.is_file():
            return None
        cascade = cv2_mod.CascadeClassifier(str(xml_path))
        return None if cascade.empty() else cascade
    except Exception:
        return None


def _update_head_stats(
    frame_bgr: Any,
    mask_u8: Any,
    face_cascade: Any | None,
    cv2_mod: Any,
    h: int,
    w: int,
) -> tuple[float, float] | None:
    """Detect face bbox via Haar cascade if available; fallback to top 35% of mask."""
    if face_cascade is not None and h > 0 and w > 0:
        try:
            gray = cv2_mod.cvtColor(frame_bgr, cv2_mod.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(40, 40))
            if len(faces) > 0:
                _, fy, _, fh = max(faces, key=lambda r: r[2] * r[3])
                return float(fy) / h, float(min(h, fy + fh)) / h
        except Exception:
            pass
    ys = (mask_u8 > 127).nonzero()[0]
    if len(ys) > 0 and h > 0:
        y0 = float(ys.min()) / h
        y1 = float(ys.min() + (ys.max() - ys.min()) * 0.35) / h
        return y0, y1
    return None


def segment_subject_matte(
    project_dir: str | Path,
    asset_id: str,
    media_path: str | Path,
    *,
    model_path: str | Path | None = None,
    ema_weight: float = 0.65,
) -> dict[str, Any]:
    """Generate a cached soft-feathered alpha matte for behind-head graphics."""
    pdir = Path(project_dir).expanduser().resolve()
    avail = depth_available(model_path=model_path, project_dir=pdir)
    if not avail["ready"]:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            avail.get("reason")
            or "Cross-platform subject segmentation requires a usable MediaPipe backend and model.",
            recoverable=True,
            hint=(
                "Provide a local Apache-2.0 selfie_segmenter.tflite model via KLIPPO_SEGMENTER_MODEL "
                "or ~/.klippo/models/selfie_segmenter.tflite (or render graphics in foreground)."
            ),
        )

    import cv2  # type: ignore[import-not-found]
    import mediapipe as mp  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    out_dir = pdir / ".cache" / "mattes"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{asset_id}_mask.mp4"

    cap = cv2.VideoCapture(str(media_path))
    if not cap.isOpened():
        raise KlippoError("NOT_FOUND", f"Could not open video for segmentation: {media_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, fps, (w, h), False)
    face_cascade = _load_face_cascade(cv2)

    frames = 0
    y0_sum = 0.0
    y1_sum = 0.0
    hits = 0
    prev_alpha = None
    backend = str(avail["active_backend"])

    try:
        if backend == "mediapipe_tasks":
            from mediapipe.tasks import python as mp_python  # type: ignore[import-not-found]
            from mediapipe.tasks.python import vision  # type: ignore[import-not-found]

            opts = vision.ImageSegmenterOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(avail["model_path"])),
                running_mode=vision.RunningMode.VIDEO,
                output_confidence_masks=True,
                output_category_mask=False,
            )
            with vision.ImageSegmenter.create_from_options(opts) as segmenter:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    ts_ms = int(round(frames * 1000.0 / max(1.0, fps)))
                    res = segmenter.segment_for_video(mp_img, ts_ms)
                    if res.confidence_masks:
                        # For multiclass models index 0 is background; for selfie 1-mask models index 0 is person.
                        if len(res.confidence_masks) > 1:
                            bg = res.confidence_masks[0].numpy_view()
                            prob = 1.0 - bg
                        else:
                            prob = res.confidence_masks[0].numpy_view()
                        if prob.ndim == 3:
                            prob = prob[:, :, 0]
                    else:
                        prob = np.zeros((h, w), dtype="float32")
                    mask_u8, prev_alpha = _soft_feather_mask(
                        prob, prev_alpha, cv2, np, ema_weight=ema_weight
                    )
                    writer.write(mask_u8)
                    bbox = _update_head_stats(frame, mask_u8, face_cascade, cv2, h, w)
                    if bbox is not None:
                        y0_sum += bbox[0]
                        y1_sum += bbox[1]
                        hits += 1
                    frames += 1
        else:
            with mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1) as seg:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    res = seg.process(rgb)
                    prob = np.asarray(res.segmentation_mask, dtype="float32")
                    mask_u8, prev_alpha = _soft_feather_mask(
                        prob, prev_alpha, cv2, np, ema_weight=ema_weight
                    )
                    writer.write(mask_u8)
                    bbox = _update_head_stats(frame, mask_u8, face_cascade, cv2, h, w)
                    if bbox is not None:
                        y0_sum += bbox[0]
                        y1_sum += bbox[1]
                        hits += 1
                    frames += 1
    finally:
        cap.release()
        writer.release()

    avg_head = {"y0": round(y0_sum / hits, 3), "y1": round(y1_sum / hits, 3)} if hits else None
    return {
        "asset_id": asset_id,
        "matte_path": f".cache/mattes/{asset_id}_mask.mp4",
        "frame_count": frames,
        "avg_head_bbox": avg_head,
        "backend": backend,
        "feathered": True,
    }

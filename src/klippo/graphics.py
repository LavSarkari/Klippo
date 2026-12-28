"""Deterministic Tier 2 HTML/CSS/SVG motion graphics renderer via headless Chromium.

Captures transparent PNG sequences using Playwright (``omitBackground=True``)
against local self-contained HTML templates implementing:

    window.renderFrame(frameIndex, timeSec, props, seed)

All external network requests are aborted so templates cannot phone home or
depend on flaky CDNs.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError

TEMPLATES_DIR = Path(__file__).parent / "templates"
FONTS_DIR = Path(__file__).parent / "fonts"
RUNTIME_DIR = Path(__file__).parent / "runtime"


def load_motion_runtime_js() -> str:
    """Read the bundled deterministic JS motion physics runtime (window.KlippoMotion)."""
    js_path = RUNTIME_DIR / "motion.js"
    if not js_path.is_file():
        raise KlippoError(
            "NOT_FOUND",
            f"Motion runtime script not found at '{js_path}'.",
        )
    return js_path.read_text(encoding="utf-8")

_KNOWN_FONT_FACES: dict[str, tuple[str, str, str]] = {
    # filename -> (font-family, font-weight, font-style)
    "Inter-Variable.ttf": ("Inter", "100 900", "normal"),
    "Inter-Italic-Variable.ttf": ("Inter", "100 900", "italic"),
    "Anton-Regular.ttf": ("Anton", "400 900", "normal"),
    "InstrumentSerif-Regular.ttf": ("Instrument Serif", "400", "normal"),
    "InstrumentSerif-Italic.ttf": ("Instrument Serif", "400", "italic"),
}

_FONT_FORMATS: dict[str, str] = {
    ".ttf": "truetype",
    ".otf": "opentype",
    ".woff2": "woff2",
    ".woff": "woff",
}


def list_templates() -> list[dict[str, Any]]:
    """Return all registered HTML/CSS/SVG Tier 2 templates."""
    if not TEMPLATES_DIR.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(TEMPLATES_DIR.glob("*.html")):
        out.append({"template_id": p.stem, "path": str(p)})
    return out


def list_bundled_fonts() -> list[dict[str, str]]:
    """List local SIL OFL font files available in src/klippo/fonts/."""
    if not FONTS_DIR.exists():
        return []
    fonts: list[dict[str, str]] = []
    for p in sorted(FONTS_DIR.iterdir()):
        if p.suffix.lower() not in _FONT_FORMATS:
            continue
        meta = _KNOWN_FONT_FACES.get(p.name)
        if meta:
            family, weight, style = meta
        else:
            family = p.stem.split("-")[0].replace("_", " ")
            style = "italic" if "italic" in p.stem.lower() else "normal"
            weight = "400 900" if "variable" in p.stem.lower() else "400"
        fonts.append({
            "file": p.name,
            "path": str(p),
            "uri": p.as_uri(),
            "format": _FONT_FORMATS[p.suffix.lower()],
            "family": family,
            "weight": weight,
            "style": style,
        })
    return fonts


def _build_font_face_css() -> str:
    """Build local file:// @font-face declarations so headless Chromium needs zero network."""
    rules: list[str] = []
    for f in list_bundled_fonts():
        rules.append(
            "@font-face { "
            f'font-family: "{f["family"]}"; '
            f'src: url("{f["uri"]}") format("{f["format"]}"); '
            f'font-weight: {f["weight"]}; '
            f'font-style: {f["style"]}; '
            "font-display: block; "
            "}"
        )
    return "\n".join(rules)


def get_template_path(template_id: str) -> Path:
    """Validate and resolve a template_id against registered templates."""
    if (
        not template_id
        or not isinstance(template_id, str)
        or "/" in template_id
        or "\\" in template_id
        or ".." in template_id
    ):
        raise KlippoError("VALIDATION_ERROR", f"Invalid template_id '{template_id}'.")
    registered = {t["template_id"]: Path(t["path"]) for t in list_templates()}
    if template_id not in registered:
        avail = ", ".join(sorted(registered.keys())) or "none"
        raise KlippoError(
            "NOT_FOUND",
            f"Template '{template_id}' not found.",
            hint=f"Available templates: {avail}",
        )
    return registered[template_id]


def _find_chromium_executable() -> str | None:
    """Discover a usable Chromium / Chrome executable on PATH or standard OS locations."""
    env_override = os.environ.get("KLIPPO_CHROME_PATH") or os.environ.get("CHROME_PATH")
    if env_override and Path(env_override).is_file():
        return env_override

    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found

    candidates = (
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/opt/google/chrome/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    )
    for c in candidates:
        if Path(c).is_file():
            return c
    return None


def motion_available() -> dict[str, Any]:
    """Check whether Playwright + Chromium and bundled OFL fonts are available."""
    try:
        import playwright  # noqa: F401
        pw_ok = True
    except ImportError:
        pw_ok = False
    chrome_path = _find_chromium_executable()
    fonts = list_bundled_fonts()
    return {
        "playwright_installed": pw_ok,
        "system_chrome": chrome_path,
        "bundled_fonts": [f["family"] for f in fonts],
        "bundled_font_count": len(fonts),
        "ready": pw_ok,
        "hint": None
        if pw_ok
        else "Install optional motion extra: uv sync --extra motion (or uv pip install 'klippo[motion]').",
    }


def render_html_template(
    template_id: str,
    out_dir: str | Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_ms: int = 2000,
    props: dict[str, Any] | None = None,
    seed: int = 42,
    transparent: bool = True,
    safe_zone: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render an HTML template to a deterministic PNG sequence (frame_00000.png...)."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "Playwright is not installed in this Python environment.",
            recoverable=True,
            hint="Install optional motion extra into the active venv: uv sync --extra motion (or uv pip install 'klippo[motion]').",
        ) from exc

    if width <= 0 or height <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid dimensions: {width}x{height}. Must be positive.")
    if fps <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid fps: {fps}. Must be positive.")
    if duration_ms <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid duration_ms: {duration_ms}. Must be positive.")

    tpl_path = get_template_path(template_id)
    target = Path(out_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)

    total_frames = max(1, int(round(duration_ms * fps / 1000.0)))
    props_payload = dict(props or {})
    props_payload.setdefault("duration_s", duration_ms / 1000.0)
    if safe_zone is not None:
        props_payload["__safe_zone"] = dict(safe_zone)
    props_json = json.dumps(props_payload)
    chrome_exe = _find_chromium_executable()
    font_css = _build_font_face_css()
    motion_js = load_motion_runtime_js()

    launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu-sandbox",
        "--no-browser-gpu",
        "--disable-setuid-sandbox",
    ]
    launch_kwargs: dict[str, Any] = {"headless": True, "args": launch_args}
    if chrome_exe:
        launch_kwargs["executable_path"] = chrome_exe

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        try:
            context = browser.new_context(
                viewport={"width": int(width), "height": int(height)},
                device_scale_factor=1,
            )
            page = context.new_page()
            # Block all external network traffic for security & determinism
            page.route(
                "**/*",
                lambda route: route.continue_()
                if route.request.url.startswith(("file://", "data:", "blob:"))
                else route.abort(),
            )
            page.goto(tpl_path.as_uri(), wait_until="load")
            if font_css:
                page.add_style_tag(content=font_css)
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            if motion_js:
                page.add_script_tag(content=motion_js)
            page.wait_for_function("typeof window.renderFrame === 'function'", timeout=5000)

            for i in range(total_frames):
                t_sec = i / float(fps)
                page.evaluate(
                    f"window.renderFrame({i}, {t_sec:.6f}, {props_json}, {int(seed)})"
                )
                frame_file = target / f"frame_{i:05d}.png"
                page.screenshot(path=str(frame_file), omit_background=transparent)
        finally:
            browser.close()

    return {
        "template_id": template_id,
        "out_dir": str(target),
        "pattern": str(target / "frame_%05d.png"),
        "frame_count": total_frames,
        "fps": int(fps),
        "width": int(width),
        "height": int(height),
        "transparent": transparent,
        "chromium_executable": chrome_exe,
        "bundled_fonts": [f["family"] for f in list_bundled_fonts()],
    }


def render_custom_html(
    html_content: str,
    out_path: str | Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_ms: int = 2000,
    props: dict[str, Any] | None = None,
    seed: int = 42,
    transparent: bool = False,
    output_mode: str = "mp4",
    capture_format: str = "png",
    jpeg_quality: int = 92,
) -> dict[str, Any]:
    """Render an agent-authored single-file HTML/CSS/SVG scene with KlippoMotion and OFL fonts injected.

    Security & determinism:
    - All external network requests (http/https/ws) are aborted.
    - Only file://, data:, and blob: URLs are permitted.
    - ``window.renderFrame(frameIndex, timeSec, props, seed)`` is called per frame.

    ``output_mode``:
    - ``"mp4"`` (default): stream frames directly into FFmpeg image2pipe (H.264 yuv420p +faststart).
    - ``"png_sequence"``: write ``frame_00000.png`` files into ``out_path`` directory.

    ``capture_format``:
    - ``"png"`` (default): lossless PNG capture.
    - ``"jpeg"``: fast high-quality JPEG capture (4-6x faster for opaque MP4 scenes).
    """
    import subprocess
    import tempfile

    if not html_content or not str(html_content).strip():
        raise KlippoError("VALIDATION_ERROR", "html_content must be non-empty.")
    if output_mode not in ("mp4", "png_sequence"):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Invalid output_mode '{output_mode}'. Use 'mp4' or 'png_sequence'.",
        )
    if capture_format not in ("png", "jpeg"):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"Invalid capture_format '{capture_format}'. Use 'png' or 'jpeg'.",
        )
    if width <= 0 or height <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid dimensions: {width}x{height}. Must be positive.")
    if fps <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid fps: {fps}. Must be positive.")
    if duration_ms <= 0:
        raise KlippoError("VALIDATION_ERROR", f"Invalid duration_ms: {duration_ms}. Must be positive.")
    if output_mode == "mp4" and (width % 2 != 0 or height % 2 != 0):
        raise KlippoError(
            "VALIDATION_ERROR",
            f"MP4 output requires even dimensions (got {width}x{height}).",
        )

    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "Playwright is not installed in this Python environment.",
            recoverable=True,
            hint="Install optional motion extra: uv sync --extra motion (or uv pip install 'klippo[motion]').",
        ) from exc

    ffmpeg_exe = shutil.which("ffmpeg")
    if output_mode == "mp4" and not ffmpeg_exe:
        raise KlippoError(
            "DEPENDENCY_MISSING",
            "ffmpeg not found on PATH.",
            hint="Install FFmpeg to encode MP4 output, or use output_mode='png_sequence'.",
        )

    target = Path(out_path).expanduser().resolve()
    total_frames = max(1, int(round(duration_ms * fps / 1000.0)))
    props_payload = dict(props or {})
    props_payload.setdefault("duration_s", duration_ms / 1000.0)
    props_json = json.dumps(props_payload)
    chrome_exe = _find_chromium_executable()
    font_css = _build_font_face_css()
    motion_js = load_motion_runtime_js()

    launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu-sandbox",
        "--no-browser-gpu",
        "--disable-setuid-sandbox",
    ]
    launch_kwargs: dict[str, Any] = {"headless": True, "args": launch_args}
    if chrome_exe:
        launch_kwargs["executable_path"] = chrome_exe

    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".html",
        encoding="utf-8",
        delete=False,
    ) as tmp:
        tmp.write(html_content)
        tmp_html = Path(tmp.name)

    ff_proc: subprocess.Popen[bytes] | None = None
    try:
        if output_mode == "mp4":
            target.parent.mkdir(parents=True, exist_ok=True)
            pipe_codec = "mjpeg" if capture_format == "jpeg" else "png"
            ff_cmd = [
                str(ffmpeg_exe),
                "-y",
                "-f",
                "image2pipe",
                "-vcodec",
                pipe_codec,
                "-framerate",
                str(int(fps)),
                "-i",
                "pipe:0",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "19",
                "-movflags",
                "+faststart",
                str(target),
            ]
            ff_proc = subprocess.Popen(
                ff_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        else:
            target.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(
                    viewport={"width": int(width), "height": int(height)},
                    device_scale_factor=1,
                )
                page = context.new_page()
                page.route(
                    "**/*",
                    lambda route: route.continue_()
                    if route.request.url.startswith(("file://", "data:", "blob:"))
                    else route.abort(),
                )
                page.goto(tmp_html.as_uri(), wait_until="load")
                if font_css:
                    page.add_style_tag(content=font_css)
                    page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                if motion_js:
                    page.add_script_tag(content=motion_js)
                page.wait_for_function("typeof window.renderFrame === 'function'", timeout=5000)

                for i in range(total_frames):
                    t_sec = i / float(fps)
                    page.evaluate(f"window.renderFrame({i}, {t_sec:.6f}, {props_json}, {int(seed)})")
                    if output_mode == "mp4":
                        if capture_format == "jpeg":
                            img_bytes = page.screenshot(type="jpeg", quality=int(jpeg_quality), omit_background=False)
                        else:
                            img_bytes = page.screenshot(omit_background=False)
                        assert ff_proc is not None and ff_proc.stdin is not None
                        ff_proc.stdin.write(img_bytes)
                    else:
                        frame_file = target / f"frame_{i:05d}.png"
                        page.screenshot(path=str(frame_file), omit_background=transparent)
            finally:
                browser.close()

        if ff_proc is not None:
            assert ff_proc.stdin is not None
            ff_proc.stdin.close()
            stderr_bytes = ff_proc.stderr.read() if ff_proc.stderr is not None else b""
            rc = ff_proc.wait(timeout=120)
            if rc != 0:
                detail = stderr_bytes.decode("utf-8", errors="replace")[-600:]
                raise KlippoError("FFMPEG_ERROR", f"FFmpeg failed encoding custom HTML scene (rc={rc}): {detail}")
    finally:
        if ff_proc is not None and ff_proc.poll() is None:
            ff_proc.kill()
        try:
            tmp_html.unlink(missing_ok=True)
        except OSError:
            pass

    result: dict[str, Any] = {
        "output_mode": output_mode,
        "artifact_path": str(target),
        "frame_count": total_frames,
        "fps": int(fps),
        "width": int(width),
        "height": int(height),
        "duration_ms": int(duration_ms),
        "transparent": transparent if output_mode == "png_sequence" else False,
        "bundled_fonts": [f["family"] for f in list_bundled_fonts()],
    }
    if output_mode == "mp4":
        result["size_bytes"] = target.stat().st_size if target.exists() else 0
    else:
        result["pattern"] = str(target / "frame_%05d.png")
    return result


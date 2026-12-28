"""Standard MCP response envelopes, error types, and safe path helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class KlippoError(Exception):
    """Domain error mapped to the standard Klippo MCP error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        recoverable: bool = True,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.recoverable = recoverable
        self.hint = hint


def ok_response(
    data: dict[str, Any],
    summary: str,
    *,
    warnings: list[str] | None = None,
    revision: int | None = None,
    next: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": True,
        "data": data,
        "summary": summary,
        "warnings": list(warnings or []),
        "revision": revision,
    }
    if next:
        payload["next"] = list(next)
    return payload


def error_response(
    code: str,
    message: str,
    *,
    recoverable: bool = True,
    hint: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "recoverable": recoverable,
    }
    if hint:
        payload["hint"] = hint
    return {"ok": False, "error": payload}


def from_exception(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, KlippoError):
        return error_response(
            exc.code,
            exc.message,
            recoverable=exc.recoverable,
            hint=exc.hint,
        )
    return error_response("VALIDATION_ERROR", str(exc))


def ensure_within(base_dir: Path, candidate: str | Path) -> Path:
    """Resolve `candidate` relative to `base_dir` and reject path traversal."""
    base = base_dir.resolve()
    raw = Path(candidate)
    if raw.is_absolute():
        resolved = raw.resolve()
    else:
        resolved = (base / raw).resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise KlippoError(
            "PATH_DENIED",
            f"Path escapes project root: {candidate}",
            hint="Use a path inside the project directory.",
        ) from exc
    return resolved


def validate_safe_rel_path(path: str | None, field_name: str = "path") -> None:
    """Reject absolute traversal or parent escapes for stored relative paths."""
    if path is None:
        return
    if "\x00" in path or "\n" in path or "\r" in path:
        raise KlippoError("PATH_DENIED", f"Invalid control characters in {field_name}.")
    p = Path(path)
    if ".." in p.parts:
        raise KlippoError("PATH_DENIED", f"Parent traversal '..' not allowed in {field_name}: {path}")

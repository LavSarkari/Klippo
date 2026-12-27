"""Disk-backed async job manifest manager for Klippo.

Persists job state atomically under ``<project>/.cache/jobs/<job_id>.json`` so
stdio MCP restarts can reconcile or clean up orphaned worker processes instead
of losing job history.
"""

from __future__ import annotations

import json
import os
import signal
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from klippo.envelope import KlippoError


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _jobs_dir(project_dir: str | Path) -> Path:
    d = Path(project_dir).expanduser().resolve() / ".cache" / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _job_path(project_dir: str | Path, job_id: str) -> Path:
    if not job_id or "/" in job_id or "\\" in job_id or ".." in job_id:
        raise KlippoError("VALIDATION_ERROR", f"Invalid job_id '{job_id}'.")
    return _jobs_dir(project_dir) / f"{job_id}.json"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".job_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def create_job(
    project_dir: str | Path,
    kind: str,
    stage: str = "queued",
    pid: int | None = None,
    temp_path: str | None = None,
) -> dict[str, Any]:
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    manifest = {
        "job_id": job_id,
        "kind": kind,
        "status": "running" if pid else "queued",
        "progress": 0.0,
        "stage": stage,
        "pid": pid,
        "temp_path": temp_path,
        "artifact_path": None,
        "error": None,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    _write_json_atomic(_job_path(project_dir, job_id), manifest)
    return manifest


def update_job(project_dir: str | Path, job_id: str, **fields: Any) -> dict[str, Any]:
    path = _job_path(project_dir, job_id)
    if not path.exists():
        raise KlippoError("JOB_NOT_FOUND", f"Job '{job_id}' not found.")
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(fields)
    data["updated_at"] = _now_iso()
    _write_json_atomic(path, data)
    return data


def get_job_status(project_dir: str | Path, job_id: str) -> dict[str, Any]:
    path = _job_path(project_dir, job_id)
    if not path.exists():
        raise KlippoError("JOB_NOT_FOUND", f"Job '{job_id}' not found.")
    data = json.loads(path.read_text(encoding="utf-8"))
    # Reconcile dead worker PID after stdio restart
    if data.get("status") == "running" and data.get("pid") and not _pid_alive(int(data["pid"])):
        data["status"] = "failed"
        data["error"] = "Worker process exited unexpectedly (reconciled on status check)."
        data["updated_at"] = _now_iso()
        _write_json_atomic(path, data)
    return data


def cancel_job(project_dir: str | Path, job_id: str) -> dict[str, Any]:
    path = _job_path(project_dir, job_id)
    if not path.exists():
        raise KlippoError("JOB_NOT_FOUND", f"Job '{job_id}' not found.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") in ("completed", "failed", "cancelled"):
        return data
    pid = data.get("pid")
    if pid and _pid_alive(int(pid)):
        try:
            os.kill(int(pid), signal.SIGTERM)
        except OSError:
            pass
    temp_path = data.get("temp_path")
    if temp_path:
        try:
            Path(temp_path).unlink(missing_ok=True)
        except OSError:
            pass
    data["status"] = "cancelled"
    data["stage"] = "cancelled"
    data["updated_at"] = _now_iso()
    _write_json_atomic(path, data)
    return data

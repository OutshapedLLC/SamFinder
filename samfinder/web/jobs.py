"""Background jobs for long tasks started from the UI (searches, bulk import, indexing)."""
from __future__ import annotations

import threading
import traceback
import uuid

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def start(kind: str, fn, *args, **kwargs) -> str:
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "kind": kind, "status": "running", "message": "Starting...", "result": None, "error": None}
    with _lock:
        _jobs[jid] = job

    def progress(msg):
        job["message"] = msg

    def runner():
        try:
            job["result"] = fn(*args, progress=progress, **kwargs)
            job["status"] = "done"
        except Exception as e:
            job["status"] = "failed"
            job["error"] = f"{e}"
            job["trace"] = traceback.format_exc()[-1500:]

    threading.Thread(target=runner, daemon=True).start()
    return jid


def get(jid: str) -> dict | None:
    return _jobs.get(jid)


def running(kind: str | None = None) -> list[dict]:
    return [j for j in _jobs.values() if j["status"] == "running" and (kind is None or j["kind"] == kind)]

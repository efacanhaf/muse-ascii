"""Background jobs with progress, for the dashboard (one serial job at a time)."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

serial_lock = threading.Lock()   # export, flash and device scans share the USB port


@dataclass
class Job:
    id: str
    kind: str
    state: str = "running"          # running | done | error
    message: str = ""
    progress: float = 0.0
    result: Any = None
    error: str | None = None
    started: float = field(default_factory=time.time)

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "kind", "state", "message", "progress", "result", "error")}


_jobs: dict[str, Job] = {}


def start(kind: str, fn: Callable[[Callable[[str, float], None]], Any], serial: bool = False) -> Job:
    job = Job(uuid.uuid4().hex[:12], kind)
    _jobs[job.id] = job

    def progress(msg: str, frac: float) -> None:
        job.message = msg
        job.progress = max(0.0, min(1.0, frac))

    def run() -> None:
        try:
            if serial:
                progress("waiting for the USB port", 0.0)
                with serial_lock:
                    job.result = fn(progress)
            else:
                job.result = fn(progress)
            job.progress = 1.0
            job.state = "done"
        except Exception as e:   # reported to the page
            job.error = str(e) or type(e).__name__
            job.state = "error"
            traceback.print_exc()

    threading.Thread(target=run, daemon=True, name=f"job-{kind}").start()
    return job


def get(job_id: str) -> Job | None:
    return _jobs.get(job_id)

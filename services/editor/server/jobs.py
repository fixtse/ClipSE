"""One-at-a-time job runner. Steps are GPU/CPU heavy, so jobs from all edits share a single FIFO worker."""
from __future__ import annotations

import os
import queue
import signal
import subprocess
import threading
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .workspace import Workspace, now


class Cancelled(Exception):
    pass


class StepFailed(Exception):
    pass


@dataclass
class Job:
    id: str
    edit: str
    step: str
    options: dict[str, Any]
    status: str = "queued"
    progress: float = 0.0
    message: str = "Waiting for the editor"
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    created: float = field(default_factory=now)
    started: float | None = None
    finished: float | None = None
    cancelled: bool = False
    proc: subprocess.Popen | None = None
    log: Path | None = None

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id, "step": self.step, "status": self.status, "progress": round(self.progress, 3),
            "message": self.message, "error": self.error, "result": self.result, "createdAt": self.created,
            "startedAt": self.started, "finishedAt": self.finished,
        }


class Context:
    """What a step function gets: run engine commands, report progress, and read/write the workspace."""

    def __init__(self, runner: "Runner", job: Job, ws: Workspace):
        self.runner = runner
        self.job = job
        self.ws = ws
        self.settings = ws.settings
        self.env: dict[str, str] = {}

    def progress(self, fraction: float, message: str | None = None) -> None:
        self.job.progress = max(0.0, min(1.0, fraction))
        if message:
            self.job.message = message
        self.runner.publish(self.job)

    def run(self, argv: list[str], label: str, *, cwd: Path | None = None, ok_codes: tuple[int, ...] = (0,),
            env: dict[str, str] | None = None, on_line: Callable[[str], float | tuple[float, str] | None] | None = None) -> int:
        """Run an engine command; `on_line` may map an output line to an overall progress fraction."""
        if self.job.cancelled:
            raise Cancelled()
        self.job.message = label
        self.runner.publish(self.job)
        full_env = {**os.environ, "PYTHONUNBUFFERED": "1", "REMOTION_GL": self.settings.remotion_gl,
                    "VCUT_PYTHON": self.settings.python,
                    "PYTHONPATH": str(self.settings.engine / "pipeline"), **self.env, **(env or {})}
        assert self.job.log is not None
        with self.job.log.open("a") as log:
            log.write(f"\n$ {' '.join(argv)}\n")
            log.flush()
            proc = subprocess.Popen(argv, cwd=cwd or self.settings.engine, env=full_env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
            self.job.proc = proc
            tail: list[str] = []
            assert proc.stdout is not None
            for line in proc.stdout:
                log.write(line)
                line = line.strip()
                if line:
                    tail = (tail + [line])[-40:]
                    self.job.message = f"{label}: {line[:180]}"
                    fraction = on_line(line) if on_line else None
                    if isinstance(fraction, tuple):  # (progress, clearer message)
                        fraction, note = fraction
                        self.job.message = f"{label}: {note}"
                    if fraction is not None:
                        self.job.progress = max(self.job.progress, min(1.0, fraction))
                    self.runner.publish(self.job, quiet=True)
            code = proc.wait()
            self.job.proc = None
        if self.job.cancelled:
            raise Cancelled()
        if code not in ok_codes:
            raise StepFailed(f"{label} failed (exit {code}):\n" + "\n".join(tail[-15:]))
        return code


StepFn = Callable[[Context], dict[str, Any] | None]


class Runner:
    def __init__(self, steps: dict[str, StepFn], on_change: Callable[[Job, Workspace], None],
                 on_finish: Callable[[Job, Workspace, Exception | None], None], settings):
        self.steps = steps
        self.on_change = on_change
        self.on_finish = on_finish
        self.settings = settings
        self.jobs: dict[str, Job] = {}
        self.queue: "queue.Queue[str]" = queue.Queue()
        self.lock = threading.Lock()
        self._published: dict[str, float] = {}
        self.thread = threading.Thread(target=self._loop, name="editor-jobs", daemon=True)
        self.thread.start()

    def active(self, edit: str) -> Job | None:
        with self.lock:
            return next((j for j in self.jobs.values() if j.edit == edit and j.status in ("queued", "running")), None)

    def submit(self, ws: Workspace, step: str, options: dict[str, Any]) -> Job:
        if step not in self.steps:
            raise KeyError(step)
        with self.lock:
            if any(j.edit == ws.id and j.status in ("queued", "running") for j in self.jobs.values()):
                raise RuntimeError("Another step is already running for this edit")
            job = Job(id=uuid.uuid4().hex, edit=ws.id, step=step, options=options)
            logs = ws.dir / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            job.log = logs / f"{now():.0f}-{step}-{job.id[:8]}.log"
            self.jobs[job.id] = job
        self.publish(job)
        self.queue.put(job.id)
        return job

    def cancel(self, edit: str) -> Job | None:
        job = self.active(edit)
        if not job:
            return None
        job.cancelled = True
        if job.status == "queued":
            job.status = "cancelled"
            job.message = "Cancelled"
            job.finished = now()
            self.publish(job)
        elif job.proc and job.proc.poll() is None:
            try:
                os.killpg(job.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        return job

    def publish(self, job: Job, quiet: bool = False) -> None:
        # Log lines arrive fast during renders; persist those progress updates at most once a second.
        if quiet:
            stamp = now()
            if stamp - self._published.get(job.id, 0.0) < 1.0:
                return
            self._published[job.id] = stamp
        try:
            self.on_change(job, Workspace(self.settings, job.edit))
        except Exception:  # state writes must never kill a running job
            if not quiet:
                traceback.print_exc()

    def _loop(self) -> None:
        while True:
            job = self.jobs[self.queue.get()]
            if job.status != "queued":
                continue
            ws = Workspace(self.settings, job.edit)
            job.status = "running"
            job.started = now()
            job.message = "Starting"
            self.publish(job)
            error: Exception | None = None
            try:
                job.result = self.steps[job.step](Context(self, job, ws)) or {}
                job.status = "completed"
                job.progress = 1.0
                job.message = "Done"
            except Cancelled as e:
                error = e
                job.status = "cancelled"
                job.message = "Cancelled"
            except Exception as e:  # noqa: BLE001 - every failure is reported to the client
                error = e
                job.status = "failed"
                job.error = str(e)[-4000:] or type(e).__name__
                job.message = job.error.splitlines()[0][:200]
                if job.log:
                    with job.log.open("a") as log:
                        log.write(traceback.format_exc())
            job.finished = now()
            try:
                self.on_finish(job, ws, error)
            except Exception:
                traceback.print_exc()
            self.publish(job)

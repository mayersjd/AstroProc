"""The run queue: jobs run one at a time, in order."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..core import queuetime, stagewatch
from ..core.discovery import Tool
from ..core.jobs import (FINISHED, SETUP_ALL, STATUS_CANCELLED, STATUS_PAUSED, STATUS_QUEUED, STATUS_RESUMED, Job,
                         setup_all_tool)
from ..core.runner import JobProcess
from ..core.state import QueueStore


def _resume_words(stopped: str | None, n: int, waiting: bool) -> str:
    """The question for picking up after AstroProc closed: the run it stopped (described), if any, and
    the n runs left waiting in a queue that was running; `waiting`: runs wait in the queue now."""
    more = f"{n} more run{'s' if n != 1 else ''}" if n else ""
    if stopped is not None:
        head = f"AstroProc was closed while “{stopped}” was running"
        head += f", with {more} waiting in the queue." if more else "."
        ask = "Run it again from the start" + (" and carry on with the queue?" if n else "?")
    else:
        head = f"AstroProc was closed while the queue was running, with {more} waiting."
        ask = "Carry on with the queue?"
    later = ["Not now: nothing starts."]
    if waiting:
        later.append("The waiting runs stay in the Queue tab.")
    if stopped is not None:
        later.append("Run again in the Queue tab runs the stopped run.")
    return f"{head}\n\n{ask}\n\n" + " ".join(later)


class _Bridge(QObject):
    """Carries callbacks from the job's reader threads into the GUI thread."""
    event = Signal(str, object)
    text = Signal(str, str, bool, int)       # job id, line, is_error, the log file's line count with it
    done = Signal(str)


class QueueController(QObject):
    changed = Signal()
    job_started = Signal(object)            # Job
    job_event = Signal(object, object)      # Job, event dict
    job_text = Signal(object, str, bool, int)    # Job, line, is_error, the log file's line count with it
    job_finished = Signal(object)           # Job
    queue_state = Signal(bool)              # running the queue?
    job_held = Signal(object, bool)         # Job, paused by the user? (#235)
    start_time_changed = Signal(object)     # datetime or None: when the queue starts by itself (#235)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.store = QueueStore()
        self.jobs: list[Job] = self.store.load()
        self.tools: dict[str, Tool] = {}
        self.current: JobProcess | None = None
        self.auto = False                    # keep starting queued jobs
        self.stop_long_stages = False        # AstroProc settings: stop a stage that runs far longer than usual
        self._one_shot: str | None = None    # id of a job started with "Run now" while the queue is stopped
        self._closed = False                 # AstroProc is quitting: nothing more starts (#941)
        self._bridge = _Bridge()
        self._bridge.event.connect(self._on_event)
        self._bridge.text.connect(self._on_text)
        self._bridge.done.connect(self._on_done)
        self.start_time: datetime | None = None    # start the queue by itself at this time (#235)
        self._clock = QTimer(self)
        self._clock.setInterval(15_000)     # the wall clock is checked, so a computer that slept still starts
        self._clock.timeout.connect(self.tick)

    # ---------------------------------------------------------------- queries
    def set_tools(self, tools: dict[str, Tool]) -> None:
        self.tools = tools

    def job(self, job_id: str) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    @property
    def running_job(self) -> Job | None:
        return self.current.job if self.current and self.current.running else None

    def queued(self) -> list[Job]:
        return [j for j in self.jobs if j.status == STATUS_QUEUED]

    def held(self, job: Job | None = None) -> bool:
        """Is the running run (or this one) paused by the user?"""
        cur = self.current
        return bool(cur and cur.running and cur.held and (job is None or cur.job is job))

    # ---------------------------------------------------------------- changes
    def _save(self):
        self.store.save(self.jobs)
        self.changed.emit()

    def job_changed(self) -> None:
        """Something kept with a run was changed from outside: saved, and shown."""
        self._save()

    def add(self, job: Job, front: bool = False, start: bool = False) -> None:
        if front:
            # in front of the other queued jobs (after finished ones and the running one)
            idx = next((i for i, j in enumerate(self.jobs) if j.status == STATUS_QUEUED), len(self.jobs))
            self.jobs.insert(idx, job)
        else:
            self.jobs.append(job)
        if start and not self.auto:
            self._one_shot = job.id
        self._save()
        self._maybe_next()

    def start_queue(self) -> None:
        if self.start_time is not None:
            self.set_start_time(None)
        self.auto = True
        self.queue_state.emit(True)
        self._maybe_next()

    def stop_queue(self) -> None:
        """Stop after the current job (the running job carries on)."""
        self.auto = False
        self.queue_state.emit(False)

    def cancel_current(self) -> None:
        if self.current and self.current.running:
            was = self.current.held
            self.current.cancel()
            if was:
                self.job_held.emit(self.current.job, False)

    def end_paused(self, job: Job) -> bool:
        """End a run that paused for review without going on: it is cancelled, what it wrote stays (#474)."""
        if job.status != STATUS_PAUSED:
            return False
        job.status = STATUS_CANCELLED
        job.resume_from = None
        self._save()
        self.changed.emit()
        return True

    # ---------------------------------------------------------------- pause, reorder, start time (#235)
    def pause_current(self) -> bool:
        """Stop the running run where it is, until resume_current(). The queue waits with it."""
        cur = self.current
        if not (cur and cur.running) or not cur.pause():
            return False
        self.job_held.emit(cur.job, True)
        self.changed.emit()
        return True

    def resume_current(self) -> bool:
        cur = self.current
        if not (cur and cur.running) or not cur.resume():
            return False
        self.job_held.emit(cur.job, False)
        self.changed.emit()
        return True

    def move_to(self, job: Job, target: Job, after: bool = False) -> bool:
        """Put a queued run just before (or after) another queued run: dragging in the Queue tab."""
        if job is target or job.status != STATUS_QUEUED or target.status != STATUS_QUEUED:
            return False
        self.jobs.remove(job)
        i = self.jobs.index(target) + (1 if after else 0)
        self.jobs.insert(i, job)
        self._save()
        return True

    def set_start_time(self, at: datetime | None) -> None:
        """Start the queue by itself at this time (None: don't). Starting the queue by hand clears it."""
        self.start_time = at
        if at is None:
            self._clock.stop()
        else:
            self._clock.start()
        self.start_time_changed.emit(at)

    def tick(self, now: datetime | None = None) -> None:
        """Start the queue once its start time has come."""
        if queuetime.due(self.start_time, now):
            self.set_start_time(None)
            if not self.auto:
                self.start_queue()

    def remove(self, job: Job) -> None:
        if self.running_job is job:
            return
        self.jobs = [j for j in self.jobs if j is not job]
        self._save()

    def move(self, job: Job, delta: int) -> None:
        if job.status != STATUS_QUEUED:
            return
        i = self.jobs.index(job)
        k = i + delta
        while 0 <= k < len(self.jobs) and self.jobs[k].status != STATUS_QUEUED:
            k += delta
        if 0 <= k < len(self.jobs):
            self.jobs[i], self.jobs[k] = self.jobs[k], self.jobs[i]
            self._save()

    def clear_finished(self) -> None:
        """Take finished runs off the list, except a run paused for review (it is waiting for Continue) and the
        earlier parts of the runs that stay."""
        keep = {j.id for j in self.jobs if j.status not in FINISHED or j.status == STATUS_PAUSED}
        by_id = {j.id: j for j in self.jobs}
        for jid in list(keep):
            part = by_id.get(by_id[jid].continues)
            while part is not None and part.id not in keep:
                keep.add(part.id)
                part = by_id.get(part.continues)
        self.jobs = [j for j in self.jobs if j.id in keep]
        self._save()

    def retry(self, job: Job, start: bool = True) -> Job:
        new = job.again()             # every choice: gear setup, site, extra command's title (they were dropped)
        self.add(new, front=True, start=start)
        return new

    def continue_job(self, job: Job, review: bool | None = None, start: bool = True) -> Job | None:
        """Queue the continuation of a job that paused for review."""
        if job.status != STATUS_PAUSED or not job.resume_from:
            return None
        nxt = job.continuation()
        if review is not None:
            nxt.review = review
        job.status = STATUS_RESUMED
        self.add(nxt, front=True, start=start)
        return nxt

    # ---------------------------------------------------------------- running
    def _maybe_next(self) -> None:
        if self._closed or (self.current and self.current.running):
            return
        nxt = None
        if self._one_shot:
            nxt = self.job(self._one_shot)
            self._one_shot = None
            if nxt and nxt.status != STATUS_QUEUED:
                nxt = None
        if nxt is None and self.auto:
            q = self.queued()
            nxt = q[0] if q else None
            if nxt is None:
                self.auto = False
                self.queue_state.emit(False)
        if nxt is not None:
            self._start(nxt)

    def _start(self, job: Job) -> None:
        tool, error = self._usable_tool(job)
        if error is not None:
            job.status = "failed"
            job.error = error
            self._save()
            self.job_finished.emit(job)
            self._maybe_next()
            return
        jid = job.id
        b = self._bridge
        history, usual = self._past_runs(job)
        self.current = JobProcess(job, tool,
                                  on_event=lambda ev: b.event.emit(jid, ev),
                                  on_line=lambda s, err, n: b.text.emit(jid, s, err, n),
                                  on_done=lambda j: b.done.emit(jid), history=history,
                                  usual=usual, stop_long=self.stop_long_stages)
        self.current.start()
        self._save()
        self.job_started.emit(job)

    def _usable_tool(self, job: Job):
        """(the tool a job runs with, None when it can; else why it can't): the tool must be there, and
        usable unless the job sets it up."""
        tool = setup_all_tool(Path(job.root)) if job.command == SETUP_ALL else self.tools.get(job.tool)
        if tool is None or (job.command not in ("setup", SETUP_ALL) and not tool.ok):
            return tool, (f"{job.tool} isn't available" if tool is None else (tool.error or "tool not usable"))
        return tool, None

    def _past_runs(self, job: Job):
        """What the other runs in the queue tell a new one: (tool, bytes in, bytes out) for its time
        guesses, and each stage's usual time for this tool."""
        history = [(j.tool, j.input_bytes, j.output_bytes) for j in self.jobs
                   if j is not job and j.input_bytes and j.output_bytes]
        usual = stagewatch.usual_times(job.tool, [(j.tool, j.stage_seconds) for j in self.jobs
                                                  if j is not job and j.stage_seconds])
        return history, usual

    def tracker(self):
        return self.current.tracker if self.current else None

    def _on_event(self, job_id: str, ev: dict) -> None:
        j = self.job(job_id)
        if j:
            self.job_event.emit(j, ev)

    def _on_text(self, job_id: str, text: str, err: bool, n: int = 0) -> None:
        j = self.job(job_id)
        if j:
            self.job_text.emit(j, text, err, n)

    def _on_done(self, job_id: str) -> None:
        j = self.job(job_id)
        self._save()
        if j:
            self.job_finished.emit(j)
        self._maybe_next()

    # ---------------------------------------------------------------- after a restart (#217)
    def resume_point(self) -> dict | None:
        """What to offer at the next start if AstroProc quits now: the run that would be stopped, and whether the
        queue was running with runs still waiting. None when nothing would be cut short."""
        j = self.running_job
        waiting = self.auto and bool(self.queued())
        if j is None and not waiting:
            return None
        return {"job": j.id if j else None, "queue": waiting}

    def crash_point(self) -> dict | None:
        """The run AstroProc found running at this start (it stopped without quitting, so there's no resume
        point): offered again, on its own, as the queue's state isn't known."""
        ids = [i for i in self.store.interrupted if self.job(i)]
        return {"job": ids[-1], "queue": False} if ids else None

    def resume_text(self, point: dict | None) -> str:
        """The question for picking up where AstroProc stopped, or "" when there's nothing left to pick up."""
        if not point:
            return ""
        j = self.job(point.get("job") or "")
        if j is not None and j.status != STATUS_CANCELLED:
            j = None
        n = len(self.queued()) if point.get("queue") else 0
        if j is None and not n:
            return ""
        return _resume_words(j.describe() if j is not None else None, n, bool(self.queued()))

    def resume(self, point: dict | None) -> Job | None:
        """Pick up where AstroProc stopped: the stopped run again, first in the queue, then the queue if it was
        running. Returns the new run, if there is one."""
        if not point:
            return None
        old = self.job(point.get("job") or "")
        new = None
        if old is not None and old.status == STATUS_CANCELLED:
            new = old.again()
            self.add(new, front=True)
        if point.get("queue") and self.queued():
            self.start_queue()
        elif new is not None:
            self._one_shot = new.id
            self._maybe_next()
        return new

    def shutdown(self) -> None:
        """AstroProc is quitting: the running run is stopped and nothing more starts, not even when the stopped
        run's end reaches the window after it closed (#941). The queue is saved as it stands."""
        self._closed = True
        if self.current and self.current.running:
            self.current.cancel()
            self.current.wait(10)
            self.current.job.status = STATUS_CANCELLED
        self.store.save(self.jobs)

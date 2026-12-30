"""A notice when a run ends, and how long the runs in the queue should take (#1228). No Qt.

The notice: when a run finishes, pauses for review or fails while AstroProc isn't the window in front. A
queue that runs by itself gives one notice at its end, not one a run; a pause or a failure always gives
one, since it waits on the person. It names the tool and the target folder's name, never a path, because
it can show on a locked screen.

The estimate: from earlier runs of the same tool that ran whole and finished (not cancelled, failed,
paused for review or continued after one, nor started at a later stage). A run's time is the sum of its
stages' times, which leave out time spent paused (core/jobs.py). With the input's size known, the time
allows for it: in proportion with one or two earlier runs of about the same size, else a straight line
fitted through them (a fixed part plus a part per byte). With no earlier run, no estimate.
"""
from __future__ import annotations

import re
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from .jobs import STATUS_DONE, STATUS_FAILED, STATUS_NOTHING, STATUS_PAUSED, TOOL_TITLES, Job

EARLIER = 20                # the newest earlier runs that count
SPREAD = 1.5                # sizes that differ by more than this: a line is fitted, not a proportion


def _title(job: Job) -> str:
    return TOOL_TITLES.get(job.tool) or job.tool


def _target(job: Job) -> str:
    """The target's name: the run's folder, with its target folder's in front when it is a night's (a date)."""
    if not job.root:
        return ""
    p = Path(job.root)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", p.name) and p.parent.name:
        return f"{p.parent.name}, {p.name}"
    return p.name


def notice(job: Job, *, enabled: bool, in_front: bool, queue_goes_on: bool, finished_in_queue: int = 1) -> dict | None:
    """The notice for a run that just ended: {"title", "text"}, or None when there should be none.

    queue_goes_on: the queue is running by itself and more runs wait, so a finished run waits for the queue's
    end. finished_in_queue: how many runs the queue finished since it was started, for the notice at its end."""
    if not enabled or in_front:
        return None
    name = _title(job) + (f" · {_target(job)}" if _target(job) else "")
    if job.status == STATUS_PAUSED:
        return {"title": "Paused for review", "text": f"{name} is waiting for you to look and continue it."}
    if job.status == STATUS_FAILED:
        return {"title": "A run failed", "text": f"{name} failed. Its log says why."}
    if job.status not in (STATUS_DONE, STATUS_NOTHING) or queue_goes_on:
        return None
    if finished_in_queue > 1:
        return {"title": "The queue has finished", "text": f"{finished_in_queue} runs ended, the last {name}."}
    what = "found nothing to process" if job.status == STATUS_NOTHING else "has finished"
    return {"title": "Run finished", "text": f"{name} {what}."}


def run_seconds(job: Job) -> float:
    """A run's own time: the sum of its stages' times (time spent paused left out)."""
    total = 0.0
    for xs in (job.stage_seconds or {}).values():
        total += sum(float(x) for x in (xs or []) if isinstance(x, (int, float)) and x > 0)
    return total


def counts(job: Job, earlier: Job) -> bool:
    """Does an earlier run tell how long `job` will take? The same tool and command, run whole and finished."""
    return (earlier is not job and earlier.tool == job.tool and earlier.command == job.command
            and earlier.status == STATUS_DONE and not earlier.continues and not earlier.parent
            and not earlier.start_stage and run_seconds(earlier) > 0
            and bool(earlier.options.get("--no-finish")) == bool(job.options.get("--no-finish")))


def estimate(job: Job, history: list[Job], input_bytes: int | None = None) -> float | None:
    """How long `job` should take, in seconds, from the earlier runs in `history` (oldest first); None with
    none to go by. input_bytes: the size of its input, when known (else job.input_bytes)."""
    if job.start_stage or job.continues:
        return None                  # a run from a later stage, or the rest of a paused one: nothing like it
    past = [j for j in history if counts(job, j)][-EARLIER:]
    if not past:
        return None
    size = input_bytes if input_bytes is not None else job.input_bytes
    sized = [(float(j.input_bytes), run_seconds(j)) for j in past if j.input_bytes and j.input_bytes > 0]
    if not size or not sized:
        return statistics.median(run_seconds(j) for j in past)
    bs = [b for b, _ in sized]
    if len(sized) >= 3 and max(bs) / min(bs) > SPREAD:
        line = _line(sized)
        if line is not None:
            return max(line[0] + line[1] * size, 1.0)
    return statistics.median(t * size / b for b, t in sized)


def _line(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Least squares t = a + k * bytes, when both parts come out positive; else None."""
    n = len(points)
    mb = sum(b for b, _ in points) / n
    mt = sum(t for _, t in points) / n
    sbb = sum((b - mb) ** 2 for b, _ in points)
    if sbb <= 0:
        return None
    k = sum((b - mb) * (t - mt) for b, t in points) / sbb
    a = mt - k * mb
    return (a, k) if k > 0 and a >= 0 else None


def left(total: float | None, elapsed: float) -> float | None:
    """What is left of a running run's estimate; 0 once it has run past it."""
    return None if total is None else max(total - elapsed, 0.0)


def about(seconds: float) -> str:
    """A rough time for people: "about a minute", "about 7 min", "about 40 min", "about 1 h 20 min"."""
    m = seconds / 60
    if m < 1.5:
        return "about a minute"
    if m < 10:
        return f"about {round(m)} min"
    if m < 57.5:
        return f"about {5 * round(m / 5)} min"
    tens = 10 * round(m / 10)
    h, mm = divmod(int(tens), 60)
    return f"about {h} h" + (f" {mm} min" if mm else "")


def queue_end(running_left: float | None, waiting: list[float | None], now: datetime | None = None,
              running: bool = True) -> datetime | None:
    """When the queue should end: the running run's time left and every waiting run's estimate, from now;
    None when any of them has none (a guess for one would make the end a guess)."""
    parts = ([running_left] if running else []) + list(waiting)
    if not parts or any(p is None for p in parts):
        return None
    return (now or datetime.now()) + timedelta(seconds=sum(parts))


def end_text(at: datetime, now: datetime | None = None) -> str:
    """"about 23:40" (to five minutes), or with "tomorrow" or the date when it's later."""
    now = now or datetime.now()
    at = at + timedelta(minutes=2.5)
    at = at.replace(minute=at.minute - at.minute % 5, second=0, microsecond=0)
    days = (at.date() - now.date()).days
    clock = at.strftime("%H:%M")
    if days == 0:
        return f"about {clock}"
    if days == 1:
        return f"about {clock} tomorrow"
    return f"about {clock} on {at.strftime('%Y-%m-%d')}"

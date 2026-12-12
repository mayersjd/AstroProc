"""Flag a stage that runs far longer than usual (#229). Qt-free.

A stage's usual time is the median of its earlier times for the same tool: each finished stage of a run
keeps its time (`Job.stage_seconds`, from the stage_done event's `seconds`, else as AstroProc measured it).
When a stage has run for more than MULTIPLE times that, and at least MIN_SECONDS, the run gets one warning
in its log and status; AstroProc stops it only when its settings ask (off by default).
"""
from __future__ import annotations

import statistics

from .runs import duration_text

MULTIPLE = 3.0              # flagged past this many times the usual time
MIN_SECONDS = 120.0         # never before this: a stage that usually takes seconds may just have more to do
EARLIER = 20                # the newest times of a stage that count


def usual_times(tool: str, history) -> dict[str, float]:
    """Each stage's usual time for `tool`, in seconds. `history` holds (tool, stage_seconds) of earlier
    runs, oldest first, where stage_seconds maps a stage to its times (one a session)."""
    per: dict[str, list[float]] = {}
    for t, times in history:
        if t != tool or not isinstance(times, dict):
            continue
        for stage, xs in times.items():
            per.setdefault(stage, []).extend(float(x) for x in (xs or []) if isinstance(x, (int, float)) and x > 0)
    return {stage: statistics.median(xs[-EARLIER:]) for stage, xs in per.items() if xs}


def limit(usual: float) -> float:
    """How long a stage may run before it is flagged."""
    return max(usual * MULTIPLE, MIN_SECONDS)


def is_long(elapsed: float, usual: float | None) -> bool:
    return bool(usual) and elapsed > limit(usual)


def long_text(stage: str, elapsed: float, usual: float, stopping: bool) -> str:
    """The warning for a stage that has run far longer than usual."""
    head = (f"The {stage} stage has run for {duration_text(elapsed)}, more than {MULTIPLE:g} times its usual "
            f"{duration_text(usual)} from earlier runs.")
    if stopping:
        return head + " AstroProc is stopping the run, as its settings ask (Runs: stop a stage that runs far " \
                      "longer than usual)."
    return head + " It may be stuck, or have far more to do this time: Cancel run stops it."

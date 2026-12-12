"""The duplicate-run guard (#224). Qt-free.

A run is fingerprinted when it starts: its tool and command, the tool's and astrocore's versions, the folder
it processes and what is in it (how many files, their bytes and the newest one's time), and every choice that
changes its results (options, settings, start stage, gear setup, site, extra arguments, environment). The
fingerprint is kept with the run in the queue's history. Queuing a run whose fingerprint matches an earlier
finished run that still has its results asks first and names that run's folder; it can still be started.

`key` is the same without the folder's contents, so a new run is only measured when an earlier one could
match. Choices that don't change results (workers, pausing for review, the profile's name, the title) are
left out.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import diskspace

VERSION = 1      # raised when what goes into a fingerprint changes, so older ones no longer match


def _digest(data) -> str:
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _choices(job, tool_version: str, core_version: str) -> dict:
    return {"v": VERSION, "tool": job.tool, "command": job.command, "tool_version": tool_version or "",
            "astrocore": core_version or "", "root": os.path.normcase(os.path.abspath(job.root)) if job.root else "",
            "start": job.start_stage or "", "options": job.options or {}, "config": job.config or {},
            "extra": (job.extra or "").strip(), "gear": job.gear_setup or "", "site": job.site_name or "",
            "env": job.env or {}}


def key(job, tool_version: str, core_version: str = "") -> str:
    """The run's choices and versions, without the folder's contents."""
    return _digest(_choices(job, tool_version, core_version))


def fingerprint(job, tool_version: str, core_version: str = "", inputs: dict | None = None) -> str:
    """The run's choices, versions and the folder's contents (diskspace.tree_stats of job.root), or "" when the
    folder couldn't be measured (no guard then)."""
    if job.root and inputs is None:
        return ""
    return _digest({**_choices(job, tool_version, core_version), "inputs": inputs or {}})


def earlier_match(job, earlier: list, tool_version: str, core_version: str = "", time_limit: float = 5.0):
    """The newest finished run in `earlier` with the same fingerprint as `job`, whose results folder is still
    there: (that run, its folder), or None. Measures job.root only when an earlier run has the same key."""
    k = key(job, tool_version, core_version)
    same = [j for j in earlier if j.status == "done" and j.run_key == k and j.fingerprint and _folder(j)]
    if not same:
        return None
    inputs = diskspace.tree_stats(job.root, time_limit) if job.root else None
    fp = fingerprint(job, tool_version, core_version, inputs)
    if not fp:
        return None
    for j in sorted(same, key=lambda j: j.finished or "", reverse=True):
        if j.fingerprint == fp:
            return j, _folder(j)
    return None


def _folder(j) -> str | None:
    """The run's results folder, if it is still there (the progress panel's result_folder, Qt-free)."""
    for out in reversed(list(j.sessions.values())):
        if out and Path(out).exists():
            return out
    for p in reversed(j.outputs):
        q = Path(p)
        if q.exists():
            return str(q if q.is_dir() else q.parent)
    return None

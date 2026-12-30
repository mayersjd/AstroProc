"""The free-space check before a run (#222). Qt-free.

A run's output is estimated from its input folder's size: times the median output-to-input ratio of the
tool's earlier finished runs (they keep `input_bytes` and `output_bytes`), or, before there are any, times a
rough rule per tool. When the disk the output goes to has less free space than that, the run starts with a
warning that names both; nothing is stopped.
"""
from __future__ import annotations

import os
import shutil
import statistics
import time
from pathlib import Path

from . import unpacked
from .resultslink import leads_to_results
from .runs import RUN_RE, human_size

# output bytes per input byte, before a tool has earlier runs to go by: rough, and on the generous side
RULES = {
    "deepskyproc": 3.0,      # calibrated and registered frames in 32-bit FITS, then the stacks
    "cometproc": 3.0,        # the same, twice: on the stars and on the comet
    "eclipseproc": 1.5,      # converted and aligned frames, HDR composites
    "lunarproc": 0.5,
    "solarproc": 0.5,
    "planetproc": 0.3,       # stacks and sharpened images of big SER captures
    "astroplan": 0.0,        # plans and charts: nothing worth checking
}
DEFAULT_RULE = 1.0
MIN_INPUT = 1 << 20          # an earlier run with less input than this says little about the ratio
EARLIER_RUNS = 5             # the median of the newest few
TIME_LIMIT = 5.0             # seconds to spend measuring a folder before giving up
SKIP_DIRS = ("_processed", "_tmp")


def _skipped_dir(name: str, skip_outputs: bool) -> bool:
    """A hidden folder, or with skip_outputs a tool's output or old run folder."""
    return name.startswith(".") or (skip_outputs and bool(name.startswith(SKIP_DIRS) or RUN_RE.match(name)))


def tree_stats(path, time_limit: float = TIME_LIMIT, skip_outputs: bool = True) -> dict | None:
    """The files under `path`, not following symbolic links: {"files", "bytes", "newest"} (the newest
    modification time, whole seconds). Skips hidden folders and, with skip_outputs, the tools' `_processed`
    output folders, links to them and old run folders. A zip counts with the size its files have unpacked, since the
    tools take it for a folder; "in_zips", when there are any, is how much of the bytes that is (#1511). A Windows junction counts as a folder here, as it does
    for the tools, so AstroProc's `Results` needs leaving out (#1208). None when it can't be read or takes
    longer than time_limit seconds."""
    t_end = time.monotonic() + time_limit
    files = total = newest = in_zips = 0
    stack = [Path(path)]
    try:
        if not stack[0].is_dir():
            if not stack[0].is_file():
                return None
            st, inside = stack[0].stat(), _inside(stack[0], skip_outputs)
            return {"files": 1, "bytes": inside or st.st_size, "newest": int(st.st_mtime), **({"in_zips": inside} if inside else {})}
    except OSError:
        return None
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not _skipped_dir(e.name, skip_outputs) and not leads_to_results(e.path):
                                stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat(follow_symlinks=False)
                            inside = _inside(e.path, skip_outputs)
                            in_zips += inside
                            files += 1
                            total += inside or st.st_size
                            newest = max(newest, int(st.st_mtime))
                    except OSError:
                        continue
        except OSError:
            if d == Path(path):
                return None
        if time.monotonic() > t_end:
            return None
    return {"files": files, "bytes": total, "newest": newest, **({"in_zips": in_zips} if in_zips else {})}


def _inside(path, photos: bool) -> int:
    """The unpacked size of a zip among the photos, 0 for any other file and among the results."""
    return unpacked.size(path) if photos and str(path).lower().endswith(".zip") else 0


def tree_size(path, time_limit: float = TIME_LIMIT, skip_outputs: bool = True) -> int | None:
    """The bytes in the files under `path` (tree_stats), or None."""
    st = tree_stats(path, time_limit, skip_outputs)
    return None if st is None else st["bytes"]


def output_bytes(sessions: dict, time_limit: float = TIME_LIMIT) -> int | None:
    """What a finished run wrote: the size of its run folders (only stamped run folders, so a target's
    folder full of older runs isn't counted). None when there is none to measure."""
    total, seen = 0, set()
    for out in sessions.values():
        p = Path(str(out))
        if not RUN_RE.match(p.name) or os.path.normcase(str(p)) in seen:
            continue
        seen.add(os.path.normcase(str(p)))
        n = tree_size(p, time_limit, skip_outputs=False)
        if n is None:
            return None
        total += n
    return total if seen else None


def ratio(tool: str, history) -> tuple[float, int]:
    """Output per input byte for `tool`: (ratio, how many earlier runs it comes from; 0 = the rule).
    `history` holds (tool, input_bytes, output_bytes), oldest first."""
    ratios = [o / i for t, i, o in history if t == tool and i and i >= MIN_INPUT and o]
    ratios = ratios[-EARLIER_RUNS:]
    if ratios:
        return statistics.median(ratios), len(ratios)
    return RULES.get(tool, DEFAULT_RULE), 0


def free_bytes(where) -> int | None:
    """Free space on the disk that holds `where`, or the nearest folder above it that exists."""
    p = Path(where)
    for q in (p, *p.parents):
        try:
            if q.exists():
                return shutil.disk_usage(q).free
        except OSError:
            return None
    return None


def output_place(root: str, options: dict) -> str:
    """Where the run writes: its --out folder when it has one, else beside its input."""
    out = options.get("--out") if isinstance(options, dict) else None
    return str(out) if isinstance(out, str) and out.strip() else root


def warning(tool: str, input_size: int | None, history, free: int | None, in_zips: int = 0) -> str | None:
    """The warning to start the run with, or None when there is room (or nothing to go by). in_zips: the bytes of the input
    that are in zip files, and are unpacked beside the results while the run needs them."""
    if not input_size or free is None:
        return None
    r, n = ratio(tool, history)
    needed = int(input_size * r) + in_zips
    if needed <= 0 or free >= needed:
        return None
    basis = (f"from {n} earlier run{'s' if n != 1 else ''} of {tool}" if n
             else f"a rough guess for {tool}, before it has earlier runs to go by")
    zipped = f", with {human_size(in_zips)} of photos to unpack from zip files" if in_zips else ""
    return (f"This run may need about {human_size(needed)} of disk space ({basis}{zipped}), but only "
            f"{human_size(free)} is free where it writes. It is going ahead: free some space if it stops "
            f"on a full disk.")

"""Photos in zip files: how much room they need, and tidying up after a run that was stopped (#1511). Qt-free.

A zip in the photo library counts as a folder with the same photos in it. A tool unpacks what it needs into a folder of
its own, `_processed/_unpacked/<tool>-<date>-<time>-<process>`, and takes it away when it is done. A run that Cancel stops
can't, so the window does. The interface page describes the folder (*Photos in zip files*); the tools have the same rules, in
astrocore's zips.py, which the window doesn't import.
"""
from __future__ import annotations

import json
import os
import re
import time
import zipfile
from pathlib import Path

FOLDER = "_unpacked"
OWNER, LOCK = "owner.json", "lock"
_RUN = re.compile(r".+-\d{8}-\d{6}-\d+$")
_COPY = re.compile(r"[0-9a-f]{24}(\.[a-z0-9.]*)?(\.\d+-\d+\.part)?$")


def size(path) -> int:
    """The bytes that a zip's files have once unpacked; 0 when it can't be read."""
    try:
        with zipfile.ZipFile(path) as z:
            return sum(i.file_size for i in z.infolist())
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError):
        return 0


def places(root: str, out: str = "") -> list[Path]:
    """Where a run on `root` keeps its copies: under the results folder nearest to it, or under `out`, the folder that the
    run said it writes to."""
    p = Path(root) if root else None
    near = next((q / "_processed" for q in (p, *p.parents) if (q / "_processed").is_dir()), None) if p else None
    return [d / FOLDER for d in dict.fromkeys(x for x in (near, Path(out) if out else None) if x) if (d / FOLDER).is_dir()]


def tidy(folder: Path) -> int:
    """Take away the copies of runs that have ended without doing it themselves; how many files went. A run that is still
    going holds a lock, and one that is paused for review says so: those stay."""
    gone = 0
    try:
        runs = [d for d in folder.iterdir() if d.is_dir() and _RUN.match(d.name)]
    except OSError:
        return 0
    for d in runs:
        try:
            if _ended(d):
                gone += _remove(d)
        except OSError:
            continue
    try:
        folder.rmdir()                       # (only when it is empty)
    except OSError:
        pass
    return gone


def _ended(run: Path) -> bool:
    with open(run / LOCK, "a+b") as fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False                     # still running, or a disk without locks
    try:
        return json.loads((run / OWNER).read_text(encoding="utf-8")).get("state") != "paused"
    except (OSError, ValueError, AttributeError):
        return False


def _remove(run: Path) -> int:
    n = 0
    for f in [f for f in run.iterdir() if _COPY.match(f.name)]:
        for wait in (0, 0.2, 1.0):           # a worker that is just ending, or a virus scanner, may still hold it
            time.sleep(wait)
            try:
                f.unlink()
                n += 1
                break
            except OSError:
                continue
    if all(f.name in (OWNER, LOCK) for f in run.iterdir()):
        for name in (OWNER, LOCK):
            (run / name).unlink(missing_ok=True)
        run.rmdir()
    return n

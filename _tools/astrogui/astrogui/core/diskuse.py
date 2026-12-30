"""Tools ▸ Disk use… (#1252): how much space the photo library's `_processed` takes, by target, by tool and by run,
largest first, with the free space on its disk. Qt-free, reading only: AstroProc removes nothing, and the view only
shows where to look.

Links are never followed: a symbolic link, a Windows junction and AstroProc's own `Results` link are left out, so
nothing is counted twice (#1189, #1208); a folder or a hard-linked file reached twice is counted once. A folder that
can't be read, a measuring stopped by Cancel and one past the time limit each leave the figures short, and the
result says so.
"""
from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import gallery, runs
from .resultslink import leads_to_results

OTHER = {"_plans": "Plans (astroplan)", "_calibration": "Calibration library and downloads",
         "_unpacked": "Photos unpacked from zip files, for a run"}
TIME_LIMIT = 300.0           # seconds before the measuring stops, with what it has so far


@dataclass
class RunUse:
    path: Path
    target: str
    tool: str
    bytes: int = 0
    files: int = 0
    starred: bool = False
    newest: bool = False         # the newest run of its session (a target on one night, or one capture)
    label: str = ""


@dataclass
class TargetUse:
    name: str
    path: Path
    bytes: int = 0               # everything under the folder, runs included
    files: int = 0
    runs: list = field(default_factory=list)

    @property
    def tools(self) -> list[str]:
        return sorted({r.tool for r in self.runs if r.tool})


@dataclass
class Usage:
    processed: Path
    targets: list = field(default_factory=list)        # TargetUse, largest first
    other: list = field(default_factory=list)          # (label, path, bytes), the `_` folders, largest first
    by_tool: dict = field(default_factory=dict)        # tool -> bytes of its runs, largest first
    total: int = 0
    free: int | None = None
    short: list = field(default_factory=list)          # why a figure may be short: folders not read, cancelled, ...
    cancelled: bool = False

    @property
    def complete(self) -> bool:
        return not self.short


class _Walk:
    """Sizes, never following a link, and counting each folder and each hard-linked file once."""

    def __init__(self, cancel=None, deadline: float | None = None):
        self.cancel = cancel or (lambda: False)
        self.deadline = deadline
        self.seen_dirs: set = set()
        self.seen_files: set = set()
        self.unread: list[str] = []
        self.stopped = ""

    def _stop(self) -> bool:
        if self.stopped:
            return True
        if self.cancel():
            self.stopped = "cancelled"
        elif self.deadline is not None and time.monotonic() > self.deadline:
            self.stopped = "time"
        return bool(self.stopped)

    def _first_visit(self, path: str) -> bool:
        try:
            st = os.stat(path, follow_symlinks=False)
        except OSError:
            return True
        key = (st.st_dev, st.st_ino)
        if st.st_ino == 0:                  # a file system that gives no inode: go by the path
            key = os.path.normcase(os.path.abspath(path))
        if key in self.seen_dirs:
            return False
        self.seen_dirs.add(key)
        return True

    def size(self, folder: Path) -> tuple[int, int]:
        """(bytes, files) under folder."""
        total = files = 0
        stack = [str(folder)]
        while stack and not self._stop():
            d = stack.pop()
            if not self._first_visit(d):
                continue
            try:
                it = os.scandir(d)
            except OSError:
                self.unread.append(d)
                continue
            with it:
                for e in it:
                    try:
                        if _is_link(e):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat(follow_symlinks=False)
                            if st.st_ino == 0:          # Windows: a listing gives no inode and no link count (#1427)
                                st = os.stat(e.path, follow_symlinks=False)
                            if st.st_nlink > 1:
                                k = (st.st_dev, st.st_ino)
                                if k in self.seen_files:
                                    continue
                                self.seen_files.add(k)
                            total += st.st_size
                            files += 1
                    except OSError:
                        continue
        return total, files


def _is_link(e) -> bool:
    """A symbolic link, a Windows junction, or a link to results (AstroProc's Results, or a link to a `_` folder)."""
    try:
        if e.is_symlink():
            return True
        junction = getattr(e, "is_junction", None)
        if junction is not None and junction():
            return True
        if os.name == "nt":
            st = e.stat(follow_symlinks=False)
            if getattr(st, "st_file_attributes", 0) & 0x400:          # FILE_ATTRIBUTE_REPARSE_POINT
                return True
    except OSError:
        return True
    return leads_to_results(e.path)


def _runs_in(target: Path, processed: Path) -> list[runs.Run]:
    """The run folders under a target's folder (a night's, a combined one, one deeper for a capture)."""
    found: list[runs.Run] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            try:
                if _is_link(e) or not e.is_dir(follow_symlinks=False) or e.name.startswith("."):
                    continue
            except OSError:
                continue
            r = runs.parse_run(Path(e.path), processed)
            if r is not None:
                found.append(r)
            elif depth < runs.MAX_DEPTH:
                walk(Path(e.path), depth + 1)
    walk(target, 2)
    return found


def _measure_tops(tops: list, processed: Path, use: Usage, walk: _Walk, progress) -> int:
    """Each top-level folder of _processed measured into `use`; the bytes of loose files at the top."""
    loose = 0
    for k, e in enumerate(tops):
        if walk._stop():
            break
        try:
            if _is_link(e):
                continue
            if not e.is_dir(follow_symlinks=False):
                loose += e.stat(follow_symlinks=False).st_size
                continue
        except OSError:
            continue
        p = Path(e.path)
        if e.name.startswith("_"):
            b, _ = walk.size(p)
            use.other.append((OTHER.get(e.name, e.name), p, b))
        else:
            use.targets.append(_target(p, processed, walk))
        if progress is not None:
            progress(k + 1, len(tops), e.name)
    return loose


def _sort_and_total(use: Usage) -> None:
    for t in use.targets:
        t.runs.sort(key=lambda r: -r.bytes)
        for r in t.runs:
            use.by_tool[r.tool or "unknown"] = use.by_tool.get(r.tool or "unknown", 0) + r.bytes
    use.targets.sort(key=lambda t: -t.bytes)
    use.other.sort(key=lambda o: -o[2])
    use.by_tool = dict(sorted(use.by_tool.items(), key=lambda kv: -kv[1]))
    use.total = sum(t.bytes for t in use.targets) + sum(o[2] for o in use.other)


def _note_short(use: Usage, walk: _Walk, time_limit: float) -> None:
    """What kept the figures from being whole: unreadable folders, a cancel or the time limit."""
    if walk.unread:
        n = len(walk.unread)
        use.short.append(f"{n} folder{'s' if n != 1 else ''} couldn't be read, such as {walk.unread[0]}")
    if walk.stopped == "cancelled":
        use.cancelled = True
        use.short.append("measuring was cancelled")
    elif walk.stopped == "time":
        use.short.append(f"measuring stopped after {time_limit:.0f} s")


def measure(processed, cancel=None, progress=None, time_limit: float = TIME_LIMIT) -> Usage:
    """The space `processed` takes, by target (with its runs), by tool and in its `_` folders. progress(done, total,
    name) is told after each top-level folder."""
    processed = Path(processed)
    use = Usage(processed=processed, free=free_bytes(processed))
    if not processed.is_dir():
        use.short.append(f"{processed} isn't there")
        return use
    walk = _Walk(cancel, time.monotonic() + time_limit if time_limit else None)
    try:
        tops = sorted(os.scandir(processed), key=lambda e: e.name.lower())
    except OSError:
        use.short.append(f"couldn't read {processed}")
        return use
    tops = [e for e in tops if not e.name.startswith(".")]
    loose = _measure_tops(tops, processed, use, walk, progress)
    if loose:
        use.other.append(("Files at the top of _processed", processed, loose))
    _mark_newest(use, processed)
    _sort_and_total(use)
    _note_short(use, walk, time_limit)
    return use


def _target(p: Path, processed: Path, walk: _Walk) -> TargetUse:
    """One target's folder: its runs measured one by one, then what else is in the folder."""
    t = TargetUse(name=p.name, path=p)
    for r in _runs_in(p, processed):
        b, f = walk.size(r.path)
        t.runs.append(RunUse(path=r.path, target=p.name, tool=gallery.tool_of(r.path), bytes=b, files=f,
                             starred=runs.is_starred(r.path), label=_run_label(r, p)))
    b, f = walk.size(p)                    # the rest: the runs' folders are seen already and not counted again
    t.bytes = b + sum(r.bytes for r in t.runs)
    t.files = f + sum(r.files for r in t.runs)
    return t


def _run_label(r: runs.Run, target: Path) -> str:
    try:
        rel = r.path.parent.relative_to(target).as_posix()
    except ValueError:
        rel = ""
    where = f"{rel}/" if rel and rel != "." else ""
    return f"{where}{r.base} · {r.when:%Y-%m-%d %H:%M} · v{r.version}"


def _mark_newest(use: Usage, processed: Path) -> None:
    """Each session's newest run (a target's night or capture, as the gallery groups them)."""
    best: dict[str, tuple] = {}
    for t in use.targets:
        for ru in t.runs:
            r = runs.parse_run(ru.path, processed)
            if r is None:
                continue
            key = gallery.session_key(r, processed)
            stamp = (r.when, r.n)
            if key not in best or stamp > best[key][0]:
                best[key] = (stamp, ru)
    for _stamp, ru in best.values():
        ru.newest = True


def free_bytes(where) -> int | None:
    p = Path(where)
    for q in (p, *p.parents):
        try:
            if q.exists():
                return shutil.disk_usage(q).free
        except OSError:
            return None
    return None


def note(r: RunUse) -> str:
    marks = []
    if r.starred:
        marks.append("starred")
    if r.newest:
        marks.append("newest of its night")
    return ", ".join(marks)

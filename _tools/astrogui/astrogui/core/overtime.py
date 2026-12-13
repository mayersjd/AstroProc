"""One target's results from different nights, in date order (#232). Qt-free.

A target's runs are under `_processed/<Object>/`. Each run of one night carries the night it was taken in its
session.json ("date", written by astrocore.sessions), or in its folder name (`2024-01-15_processed-
...`). For each night the newest run stands for it (an earlier run of the same night is usually one processed
again with other settings), with the picture the tool named as the run's cover, or the first finished picture.
Runs that combine nights (`combined`) have no one date and are left out.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .runs import IMAGE_EXT, Run, cover_of, parse_run

DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
MAX_DEPTH = 3                      # `<Object>/<date>/<run>`, a tool's own folder one more
PICTURE_DIRS = ("finished", "")    # where a run with no cover has its pictures, in this order


@dataclass
class Night:
    night: str                     # YYYY-MM-DD, the evening the photos were taken
    run: Run                       # the newest run of that night
    tool: str
    picture: Path | None
    earlier: int = 0               # other runs of the same night

    @property
    def caption(self) -> str:
        what = f"{self.tool} v{self.run.version}" if self.tool else f"v{self.run.version}"
        again = f", {self.earlier} earlier run{'s' if self.earlier != 1 else ''}" if self.earlier else ""
        return f"{self.night}\n{what}{again}"


def _session(run: Path) -> dict:
    try:
        d = json.loads((run / "session.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def night_of(run: Run, session: dict | None = None) -> str:
    """The night a run's photos were taken, "" when it has none (a run combining nights)."""
    s = _session(run.path) if session is None else session
    for v in (s.get("date"), s.get("night"), run.base, run.path.parent.name):
        m = DATE_RE.match(str(v or ""))
        if m:
            return m.group(1)
    return ""


def picture_of(run: Path, processed: Path | None = None) -> Path | None:
    """The run's cover picture, else its first finished picture, else its first picture at the top."""
    cover = cover_of(run, processed)
    if cover is not None:
        return cover
    for sub in PICTURE_DIRS:
        d = run / sub if sub else run
        try:
            pics = sorted(e.path for e in os.scandir(d) if e.is_file() and Path(e.name).suffix.lower() in IMAGE_EXT)
        except OSError:
            continue
        if pics:
            return Path(pics[0])
    return None


def _runs_under(folder: Path, processed: Path) -> list[Run]:
    found: list[Run] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False) or e.name.startswith((".", "_tmp")):
                    continue
            except OSError:
                continue
            p = Path(e.path)
            run = parse_run(p, processed)
            if run:
                found.append(run)
            elif depth < MAX_DEPTH:
                walk(p, depth + 1)

    walk(folder, 1)
    return found


def nights_of(processed, obj: str) -> list[Night]:
    """The target's nights, oldest first, each with its newest run."""
    processed = Path(processed)
    if not obj:
        return []
    by_night: dict[str, list[tuple[Run, dict]]] = {}
    for run in _runs_under(processed / obj, processed):
        s = _session(run.path)
        night = night_of(run, s)
        if night:
            by_night.setdefault(night, []).append((run, s))
    out = []
    for night, rs in sorted(by_night.items()):
        rs.sort(key=lambda rs_: (rs_[0].when, rs_[0].n))
        run, s = rs[-1]
        out.append(Night(night=night, run=run, tool=str(s.get("tool") or ""), picture=picture_of(run.path, processed),
                         earlier=len(rs) - 1))
    return out


def targets(processed) -> list[str]:
    """The targets with results, by name: the folders under `_processed` that hold runs."""
    processed = Path(processed)
    try:
        names = sorted(e.name for e in os.scandir(processed) if e.is_dir() and not e.name.startswith((".", "_")))
    except OSError:
        return []
    return [n for n in names if _runs_under(processed / n, processed)]

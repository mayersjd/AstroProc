"""The Results tab's gallery (#80): the runs in `_processed` as one tile per session, each with a cover picture.
Qt-free.

A session is one target on one night, or one capture: the runs in one folder with the same base name
(`<base>_processed-<stamp>_v<version>`). Its tile shows the newest run; the earlier runs are listed with it.

A tile's cover is, the first that gives a picture:

1. the picture you chose with "Use as cover" (kept in AstroProc's settings, by its path relative to the
   photo library, so it survives a moved library or another drive letter);
2. the picture the tool named as the run's cover (its `cover.json`: `runs.cover_of`);
3. a rule for runs written before the tools named one (RULES): the tool's usual main picture, else the
   largest JPEG in a `finished` folder, else the largest picture in the run.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import outputs, runs

COVERS_KEY = "gallery_covers"        # AstroProc's settings: {session key: picture, both relative to the library}
# The tool's usual main picture, by name without its extension, best first (for runs with no cover.json);
# a tool's own cover.pick() choices since #212
RULES: dict[str, tuple[str, ...]] = {
    "deepskyproc": ("natural", "eye", "hdr", "preview"),
    "cometproc": ("composite", "comet", "preview"),
    "eclipseproc": ("corona_natural_black-moon", "corona_hdr", "ring_natural", "moon_totality_natural",
                    "moon_partial_natural"),
    "planetproc": ("final", "stack"),
    "solarproc": ("final", "stack"),
    "lunarproc": ("final", "stack"),
    "astroplan": ("best_night",),
}
TOOL_FILES = (runs.COVER_FILE, runs.STAGE_TIMES, runs.STAGES_FILE, "report.json")   # each says its "tool"
TOOL_NAMES = {"deepskyproc": "deep sky", "cometproc": "comet", "eclipseproc": "eclipse", "planetproc": "planets",
              "solarproc": "Sun", "lunarproc": "Moon", "astroplan": "planner"}
MAX_PICTURES = 2000                  # the rule's search stops after this many pictures in one run


@dataclass
class Session:
    """One target on one night (or one capture): its runs, newest first."""
    key: str                         # its folder and base name, relative to _processed, with "/"
    obj: str
    base: str
    runs: list[runs.Run] = field(default_factory=list)
    tool: str = ""
    sample: runs.Sample | None = None        # of the sample library, or a set of real sample photos

    @property
    def newest(self) -> runs.Run:
        return self.runs[0]

    @property
    def when(self) -> datetime:
        return self.newest.when

    @property
    def date(self) -> str:
        """The night or capture the session is of: its base name when that is a date, else the newest run's day."""
        b = self.base
        if len(b) >= 10 and b[4] == "-" and b[7] == "-" and b[:4].isdigit():
            return b[:10]
        return f"{self.when:%Y-%m-%d}"

    @property
    def label(self) -> str:
        """The tile's caption: the target, then the date and the tool."""
        tool = TOOL_NAMES.get(self.tool, self.tool)
        return (f"{self.obj}\n{self.date}" + (f" · {tool}" if tool else "")
                + (f"\n{self.sample.mark}" if self.sample else ""))


def tool_of(run_folder: Path) -> str:
    """Which tool made the run: the "tool" its cover, stage times, stage gallery or report names, else ""."""
    for name in TOOL_FILES:
        try:
            rec = json.loads(outputs.find(run_folder, name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tool = rec.get("tool") if isinstance(rec, dict) else None
        if isinstance(tool, str) and tool:
            return tool
    return ""


def session_key(run: runs.Run, processed: Path) -> str:
    """The session a run belongs to: its folder and base name, relative to _processed."""
    try:
        rel = run.path.parent.relative_to(processed).as_posix()
    except ValueError:
        rel = run.path.parent.as_posix()
    return f"{rel}/{run.base}"


def sessions(processed: Path) -> list[Session]:
    """Every session under `processed`, the one with the newest run first."""
    out: dict[str, Session] = {}
    sample = runs.sample_of(Path(processed))
    for r in runs.find_runs(processed, None):           # newest first, so a session's runs stay in that order
        key = session_key(r, Path(processed))
        s = out.get(key)
        if s is None:
            s = out[key] = Session(key=key, obj=r.obj, base=r.base, sample=sample)
        s.runs.append(r)
    for s in out.values():
        s.tool = next((t for t in (tool_of(r.path) for r in s.runs) if t), "")
    return sorted(out.values(), key=lambda s: (s.when, s.key), reverse=True)


def pictures(folder: Path) -> list[tuple[Path, int, bool]]:
    """The pictures in a run: (path, size, in a `finished` folder), up to MAX_PICTURES, hidden folders left out."""
    found: list[tuple[Path, int, bool]] = []

    def walk(d: Path, depth: int, finished: bool) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            if len(found) >= MAX_PICTURES:
                return
            try:
                if e.is_dir(follow_symlinks=False):
                    if depth < runs.MAX_DEPTH and not e.name.startswith((".", "_tmp")):
                        walk(Path(e.path), depth + 1, finished or e.name.lower() == "finished")
                elif os.path.splitext(e.name)[1].lower() in runs.IMAGE_EXT:
                    found.append((Path(e.path), e.stat().st_size, finished))
            except OSError:
                continue

    walk(Path(folder), 0, False)
    return found


def rule_cover(run_folder: Path, tool: str = "") -> Path | None:
    """The cover by rule (layer 3): the tool's usual main picture, a finished one first; else the largest
    JPEG in a `finished` folder; else the largest picture in the run; None when it has none."""
    pics = pictures(run_folder)
    if not pics:
        return None
    named = _named(pics, RULES.get(tool, ()))
    if named:
        return named
    jpegs = [p for p in pics if p[2] and _jpeg(p[0])]
    return max(jpegs or pics, key=lambda p: p[1])[0]


def _jpeg(p: Path) -> bool:
    return p.suffix.lower() in (".jpg", ".jpeg")


def _named(pics: list[tuple[Path, int, bool]], stems) -> Path | None:
    """The picture named the first of `stems` that any has (also `<stem>_...`): a finished one, a JPEG, the largest."""
    for stem in stems:
        named = [p for p in pics if p[0].stem == stem or p[0].stem.startswith(stem + "_")]
        if named:
            return max(named, key=lambda p: (p[2], _jpeg(p[0]), p[1]))[0]
    return None


def _rel(path: Path, library: Path | None) -> str:
    try:
        return Path(path).resolve().relative_to(Path(library).resolve()).as_posix() if library else ""
    except (OSError, ValueError):
        return ""


def run_cover(run_folder: Path, processed: Path | None = None) -> Path | None:
    """A single run's main picture: the one its tool named (cover.json), else the rule's."""
    return runs.cover_of(Path(run_folder), processed) or rule_cover(Path(run_folder), tool_of(run_folder))


def chosen_cover(session: Session, library: Path | None, covers: dict) -> Path | None:
    """The picture you chose for the session (layer 1), when it is still there."""
    rel = (covers or {}).get(session.key)
    if not (library and isinstance(rel, str) and rel):
        return None
    pic = Path(library).joinpath(*rel.split("/"))
    return pic if pic.is_file() else None


def cover(session: Session, processed: Path, library: Path | None = None, covers: dict | None = None) -> Path | None:
    """The session's cover: your choice, else the tool's, else the rule's, from its newest run."""
    return (chosen_cover(session, library, covers or {})
            or runs.cover_of(session.newest.path, processed)
            or rule_cover(session.newest.path, session.tool))


def choose_cover(covers: dict, session: Session, picture: Path, library: Path) -> dict:
    """`covers` with `picture` as the session's cover (it must be inside the photo library), a new dict."""
    rel = _rel(picture, library)
    if not rel:
        raise ValueError(f"{picture} is not inside the photo library {library}")
    return {**(covers or {}), session.key: rel}


def reset_cover(covers: dict, session: Session) -> dict:
    """`covers` without your choice for the session (back to automatic), a new dict."""
    return {k: v for k, v in (covers or {}).items() if k != session.key}


def session_of(sessions_: list[Session], folder: Path) -> Session | None:
    """The session that the run `folder` is, or is inside of, belongs to."""
    folder = Path(folder)
    for s in sessions_:
        for r in s.runs:
            if folder == r.path or r.path in folder.parents:
                return s
    return None


def matches(session: Session, tool: str = "", target: str = "", date: str = "") -> bool:
    """Does the session pass the gallery's filters (each empty for any): the tool, a part of the target's
    name (any case), and the start of the date (2026, 2026-11, 2026-11-12)?"""
    return ((not tool or session.tool == tool)
            and (not target or target.casefold() in session.obj.casefold())
            and (not date or session.date.startswith(date.strip())))

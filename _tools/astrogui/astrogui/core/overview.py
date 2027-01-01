"""The library overview (#1248): each photo folder a tool would process, and whether it was never processed,
processed, made by an older version whose results have changed since, or started and not finished. No Qt.

What a tool would process comes from its own `list` command (core/choose.py): an `items` tree whose leaves name
the newest run folder with results (`done`). The run folders themselves are found under `_processed` without
going through the `Results` link (core/runs.py), and matched to a folder by what the run recorded in its
`session.json` (its source folder, object and date), not by the run folder's name.

A result is older only when a changelog entry after its version is labelled `**Results change:**`, in the
tool's changelog or in astrocore's, from the astrocore version the run recorded. A higher version alone isn't
enough: nearly every release would mark everything. A changelog section from before every section had to say
whether results change (neither `**Results change:**` nor `Results are unchanged` in it) can't be judged, and
a run that didn't record its astrocore can't be judged for astrocore's changes: the overview says so instead of
guessing.

Nothing here writes anything.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import outputs
from .runs import COVER_FILE as COVER, Run, find_runs

NEW, DONE, OLDER, UNFINISHED = "new", "processed", "older", "unfinished"
STATE_TEXT = {NEW: "never processed", DONE: "processed", OLDER: "made by an older version",
              UNFINISHED: "started, not finished"}
CHANGE = "**Results change:**"
SAME = "Results are unchanged"
_HEAD = re.compile(r"^## +v?(\d+(?:\.\d+)*)\b", re.M)


def _ver(v: str) -> tuple:
    """A version for comparing: 1.6.0+dev counts as 1.6.0."""
    out = []
    for part in str(v).split("+")[0].split("."):
        m = re.match(r"\d+", part)
        out.append(int(m.group()) if m else 0)
    return tuple(out)


def changelog_sections(text: str) -> list[tuple[str, str]]:
    """(version, its text) for each `## <version>` section, newest first as the file has them."""
    heads = list(_HEAD.finditer(text or ""))
    return [(m.group(1), text[m.end():(heads[i + 1].start() if i + 1 < len(heads) else len(text))])
            for i, m in enumerate(heads)]


@dataclass
class Changes:
    """What a changelog says changed in results after one version, up to another."""
    changed: list[str] = field(default_factory=list)      # versions labelled **Results change:**
    unknown: list[str] = field(default_factory=list)      # sections that don't say either way


def changes_since(text: str, since: str, upto: str | None = None) -> Changes:
    """The sections after `since` (and up to `upto`, when given) that change results, or can't be judged."""
    out = Changes()
    lo, hi = _ver(since), (_ver(upto) if upto else None)
    for v, body in changelog_sections(text):
        if _ver(v) <= lo or (hi is not None and _ver(v) > hi):
            continue
        if CHANGE in body:
            out.changed.append(v)
        elif SAME not in body:
            out.unknown.append(v)
    return out


@dataclass
class Entry:
    tool: str
    id: str                        # the tool's --only id
    label: str                     # what the folder is called in the tree (a night, a capture)
    parent: str                    # its target (or "")
    state: str
    run: Path | None = None        # the newest run folder with results, or the unfinished one
    why: str = ""                  # for OLDER: the versions whose results changed; else a note

    @property
    def state_text(self) -> str:
        return STATE_TEXT[self.state]


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _runs_by_key(processed: Path, library: Path) -> dict[tuple[str, str], list[tuple[Run, dict]]]:
    """Every run folder, by (tool, what it ran on) for each of the ways a run names that: its source folder
    relative to the library ("M42/2026-01-10"), and its object and date ("M42/2026-01-10")."""
    out: dict[tuple[str, str], list] = {}
    for run in find_runs(processed, limit=None):
        info = _read_json(run.path / "session.json")
        tool = str(info.get("tool") or "")
        if not tool:
            continue
        keys = set()
        src = info.get("source")
        if src:
            try:
                keys.add(Path(src).resolve().relative_to(Path(library).resolve()).as_posix().lower())
            except (OSError, ValueError):
                pass
        if info.get("object") and info.get("date"):
            keys.add(f"{info['object']}/{info['date']}".lower())
        for k in keys:
            out.setdefault((tool, k), []).append((run, info))
    for v in out.values():
        v.sort(key=lambda ri: ri[0].when, reverse=True)
    return out


def _older(tool_log: str, core_log: str, run_version: str, tool_now: str, info: dict, core_now: str) -> tuple:
    """(older?, why): whether results changed since the run, by the tool's changelog and astrocore's."""
    own = changes_since(tool_log, run_version, tool_now)
    notes = []
    changed = [f"{info.get('tool')} {v}" for v in own.changed]
    core_then = info.get("astrocore")
    if core_then:
        core = changes_since(core_log, str(core_then), core_now)
        changed += [f"astrocore {v}" for v in core.changed]
        if core.unknown:
            notes.append("some astrocore releases since don't say")
    elif core_log:
        notes.append("the run didn't record its astrocore, so astrocore's changes can't be checked")
    if own.unknown:
        notes.append(f"{len(own.unknown)} of {info.get('tool')}'s releases since don't say")
    if changed:
        return True, "results changed in " + ", ".join(changed) + (f" ({'; '.join(notes)})" if notes else "")
    return False, "; ".join(notes)


def _entry(tool: str, it: dict, mine: list, found: dict, versions: dict[str, str],
           changelogs: dict[str, str]) -> Entry:
    """One folder of a tool's list: new, unfinished, done or done with an older version."""
    iid = str(it.get("id") or "")
    label, parent = str(it.get("label") or iid), str(it.get("parent") or "")
    done = it.get("done")
    note = ""
    if not done:                         # the tool found no results; a run it no longer finds may have
        kept = [(r, i) for r, i in mine if outputs.find(r.path, COVER).is_file()]    # some (a moved folder)
        if kept:
            done, note = kept[0][0].path.name, "found by what its run recorded"
        elif mine:
            return Entry(tool, iid, label, parent, UNFINISHED, mine[0][0].path,
                         "a run started here has no results: it failed, was stopped or waits for review")
        else:
            return Entry(tool, iid, label, parent, NEW)
    run = next((r for r, _i in mine if r.path.name == done), None) or found.get(done)
    info = dict(next((i for r, i in mine if r.path.name == done), {}))
    if run is None:
        return Entry(tool, iid, label, parent, DONE, None, "its run folder wasn't found")
    info.setdefault("tool", tool)
    older, why = _older(changelogs.get(tool, ""), changelogs.get("astrocore", ""), run.version,
                        versions.get(tool, ""), info, versions.get("astrocore", ""))
    return Entry(tool, iid, label, parent, OLDER if older else DONE, run.path,
                 "; ".join(x for x in (why, note) if x))


def overview(items_by_tool: dict[str, list[dict]], processed: Path, library: Path, versions: dict[str, str],
             changelogs: dict[str, str]) -> list[Entry]:
    """An Entry for each folder a tool's list names (its leaves). versions: {tool: its version now, "astrocore":
    astrocore's}; changelogs: {tool: its CHANGELOG.md text, "astrocore": astrocore's}."""
    runs = _runs_by_key(Path(processed), Path(library))
    found = {Path(r.path).name: r for rs in runs.values() for r, _i in rs}
    out = []
    for tool, items in sorted(items_by_tool.items()):
        parents = {it.get("parent") for it in items}
        for it in items:
            if it.get("id") not in parents:          # a target: its nights are the folders
                out.append(_entry(tool, it, runs.get((tool, str(it.get("id") or "").lower()), []), found,
                                  versions, changelogs))
    return out


def to_queue(entries: list[Entry], older: set[tuple[str, str]] = frozenset()) -> dict[str, list[str]]:
    """{tool: the --only ids to run}: every never-processed folder, and the older ones chosen ((tool, id))."""
    out: dict[str, list[str]] = {}
    for e in entries:
        if e.state == NEW or (e.state == OLDER and (e.tool, e.id) in older):
            out.setdefault(e.tool, []).append(e.id)
    return out


def counts(entries: list[Entry]) -> dict[str, int]:
    out = dict.fromkeys(STATE_TEXT, 0)
    for e in entries:
        out[e.state] += 1
    return out

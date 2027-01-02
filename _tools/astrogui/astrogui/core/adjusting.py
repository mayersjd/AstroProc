"""What the Finish tab needs to know: which of a run's finished pictures can be drawn again with other
settings, by which tool, and which settings differ from the run's. Qt-free. (The tool's `adjust` command, protocol
"adjust/1", does the drawing: astro-pipeline-interface.md, *Changing a finished look*.)"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import outputs, runs
from .jobs import Job
from .live import interactive

PROTOCOL = "adjust/1"
KEPT = "adjust.npz"              # the half-size copy that a finish keeps with its records (astrocore.keep)
FINISHED = "finished"            # the folder of finished pictures, in every tool that can draw them again
DEPTH = 3                        # <run>/<optics>/finished is 2 deep; a run of several nights or panels one more


def _folders(run_folder: Path, wanted) -> list[Path]:
    """The folders in a run that `wanted` says yes to, in name order."""
    found = []

    def look(d: Path, depth: int) -> None:
        try:
            subs = sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
        except OSError:
            return
        if wanted(d):
            found.append(d)
        if depth < DEPTH:
            for s in subs:
                look(s, depth + 1)
    look(Path(run_folder), 0)
    return found


def kept_folders(run_folder: Path) -> list[Path]:
    """The folders of finished pictures in a run that can be drawn again, in name order: those with a kept copy, in the folder itself (a run
    from before AstroProc 2.0) or in the details beside it."""
    return _folders(run_folder, lambda d: d.name != "finish" and (d / KEPT).is_file() or d.name == FINISHED and outputs.find_finish(d, KEPT).is_file())


def _finished(run_folder: Path) -> bool:
    """Whether a run holds finished pictures at all. A deep-sky night's own run doesn't: they are in the target's combined
    run. One with --no-finish doesn't either (#1659)."""
    return bool(_folders(run_folder, lambda d: d.name == FINISHED and any(d.glob("*.jpg"))))


def tool_of(run_folder: Path) -> str:
    """The tool that made the run (its session.json), "" when it doesn't say."""
    try:
        info = json.loads((Path(run_folder) / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(info.get("tool") or "") if isinstance(info, dict) else ""


def can_adjust(tool) -> bool:
    d = interactive(tool)
    return bool(d and d["protocol"] == PROTOCOL and tool.ok)


def why_not(run_folder: Path, tools: dict) -> str:
    """Why the run's pictures can't be adjusted, "" when they can."""
    name = tool_of(run_folder)
    tool = tools.get(name)
    if tool is not None and not tool.ok:
        return f"{tool.title} can't run here yet: Check setup says what it needs."
    if not can_adjust(tool):
        return "Only deep-sky and comet pictures can be adjusted so far."
    if not kept_folders(run_folder):
        if not _finished(run_folder):
            return "This run has no finished pictures. A deep-sky target's are in its combined run."
        return ("These pictures were finished without the copy that this needs. Run the tool again from its finish stage, "
                "with its setting “Finish: Adjustable” on.")
    return ""


def runs_to_adjust(processed: Path, tools: dict) -> tuple[list[runs.Run], int]:
    """(the runs whose pictures can be adjusted, newest first; how many deep-sky and comet runs can't, because their
    finish kept no copy)."""
    ready, without = [], 0
    for r in runs.find_runs(Path(processed), None):
        if can_adjust(tools.get(tool_of(r.path))):
            if kept_folders(r.path):
                ready.append(r)
            elif _finished(r.path):
                without += 1
    return ready, without


AGAIN = "refinish"               # the tool's command that finishes an earlier run again, with changes


@lru_cache(maxsize=8)
def _says_settings(session: Path, _changed: int, _size: int) -> bool:
    """Whether a run's session.json has its finish settings. Read once for each state of the file: the sliders ask often."""
    try:
        return isinstance(json.loads(session.read_text(encoding="utf-8"))["settings"]["finish"], dict)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def why_not_again(run_folder: Path, tool) -> str:
    """Why the run can't be finished again with other settings, "" when it can."""
    if not tool.supports(AGAIN, "--set"):
        return "This tool can't finish an earlier run again: update it."
    session = Path(run_folder) / "session.json"
    try:
        st = session.stat()
        known = _says_settings(session, st.st_mtime_ns, st.st_size)
    except OSError:
        known = False
    return "" if known else ("This run doesn't say which settings it was finished with. Run the tool once more from its finish stage.")


def again_job(tool, folder: Path, changes: dict, what: str) -> Job:
    """The run that finishes `folder` again with the changes: a run's folder, or one of its folders of finished pictures for
    that one alone. what: what it does, for the queue."""
    return Job(tool=tool.name, command=AGAIN, title=f"{tool.title}: {what}",
               options={"--run": str(folder), "--set": [f"{k}={json.dumps(v)}" for k, v in changes.items()]})


def with_look(changes: dict, look: str, opened: dict) -> dict:
    """The changes, and the look on show when the run didn't make that one."""
    made = {lk["name"] for lk in opened.get("looks", []) if lk["made"]}
    own = opened.get("settings", {}).get("finish.looks")
    return changes if look in made or not isinstance(own, list) else {**changes, "finish.looks": [*own, look]}


def in_words(changes: dict, edits: list[dict]) -> list[str]:
    """The changed settings as the page names them: "Colour strength 1.5"."""
    by_key = {e["key"]: e for e in edits}

    def value(e, v) -> str:
        if isinstance(v, bool):
            return "on" if v else "off"
        if isinstance(v, float):
            return f"{v:.{decimals(v)}f}"
        return str((e.get("words") or {}).get(str(v), v))
    return [f"{by_key[k]['label'] if k in by_key else k.partition('.')[2].replace('_', ' ').capitalize()} {value(by_key.get(k, {}), v)}"
            for k, v in changes.items()]


def name_of(folder: Path, run_folder: Path) -> str:
    """What to call one of a run's picture folders: its place in the run, without the `finished` that they all end in."""
    parts = [p for p in Path(folder).relative_to(run_folder).parts if p != "finished"]
    return " / ".join(parts) or "Finished pictures"


def changes(values: dict, start: dict) -> dict:
    """The settings whose value isn't the run's."""
    return {k: v for k, v in values.items() if v != start.get(k)}


def steps(edit: dict) -> tuple[float, float, float]:
    """(lowest, highest, step) of a number's slider: its usual range, widened to hold the run's own value."""
    v = edit.get("value")
    lo, hi = float(edit.get("min", 0)), float(edit.get("max", 1))
    step = float(edit.get("step") or (hi - lo) / 100 or 0.01)
    if isinstance(v, (int, float)):
        lo, hi = min(lo, float(v)), max(hi, float(v))
    return lo, hi, step


def decimals(*numbers: float, most: int = 4) -> int:
    """How many decimals show every one of these (a step, a value), at most `most`."""
    return max(len(f"{x:.{most}f}".rstrip("0").partition(".")[2]) for x in numbers)


class History:
    """The changes to a picture's settings, step by step, for Undo and Redo. A state is the settings that differ from
    the run's (changes()), so the first one is {}: undoing every step gives the picture that was opened."""

    def __init__(self, state: dict | None = None):
        self.states = [dict(state or {})]
        self.at = 0

    @property
    def now(self) -> dict:
        return dict(self.states[self.at])

    def record(self, state: dict, join: bool = False) -> bool:
        """A new state. join: it goes on with the last step (the same slider, still moving). True when it is a new step."""
        if state == self.states[self.at]:
            return False
        del self.states[self.at + 1:]
        if join and self.at:
            if state == self.states[self.at - 1]:       # moved back to where it began: no step at all
                del self.states[self.at]
                self.at -= 1
            else:
                self.states[self.at] = dict(state)
            return False
        self.states.append(dict(state))
        self.at += 1
        return True

    def can_undo(self) -> bool:
        return self.at > 0

    def can_redo(self) -> bool:
        return self.at < len(self.states) - 1

    def undo(self) -> dict:
        self.at = max(0, self.at - 1)
        return self.now

    def redo(self) -> dict:
        self.at = min(len(self.states) - 1, self.at + 1)
        return self.now

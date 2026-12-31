"""What the Results tab's Adjust page needs to know: which of a run's finished pictures can be drawn again with other
settings, by which tool, and which settings differ from the run's. Qt-free. (The tool's `adjust` command, protocol
"adjust/1", does the drawing: astro-pipeline-interface.md, *Changing a finished look*.)"""
from __future__ import annotations

import json
from pathlib import Path

from .live import interactive

PROTOCOL = "adjust/1"
KEPT = "adjust.npz"              # the half-size copy that a finish keeps beside its pictures (astrocore.keep)
DEPTH = 3                        # <run>/<optics>/finished is 2 deep; a run of several nights or panels one more


def kept_folders(run_folder: Path) -> list[Path]:
    """The folders of finished pictures in a run that can be drawn again, in name order."""
    found = []

    def look(d: Path, depth: int) -> None:
        try:
            subs = sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
        except OSError:
            return
        if (d / KEPT).is_file():
            found.append(d)
        if depth < DEPTH:
            for s in subs:
                look(s, depth + 1)
    look(Path(run_folder), 0)
    return found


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
        return ("These pictures were finished without the copy that this needs. Run the tool again from its finish stage, "
                "with its setting “Finish: Adjustable” on.")
    return ""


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

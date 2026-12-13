"""The options a run recorded, and the ones that differ between two runs of one target (#199).

Every tool's report.json records what it was run with: a finish report lists its look options under
"options" (deep-sky), and the lucky-imaging tools and the planner list the settings that differ from
their defaults under "settings". This reads them back as flat "section.key" names, so AstroProc can
say what changed between two runs, beside their pictures.

Standard library only: AstroProc loads this file straight from the tools folder.
"""
from __future__ import annotations

import json
from pathlib import Path

REPORT = "report.json"
MAX_DEPTH = 4                    # a combined deep-sky run keeps its finish report at <run>/<optics>/finished


def options_of(report: dict) -> dict:
    """The options a report records, as {"section.key": value}: "options" (a finish's look options,
    under finish.) and "settings" (the settings changed from the defaults, by section)."""
    out: dict = {}
    if not isinstance(report, dict):
        return out
    opts = report.get("options")
    if isinstance(opts, dict):
        for k, v in opts.items():
            out[f"finish.{k}"] = v
    sets = report.get("settings")
    if isinstance(sets, dict):
        for sec, items in sets.items():
            if str(sec).startswith("_"):
                continue
            if isinstance(items, dict):
                for k, v in items.items():
                    if not str(k).startswith("_"):
                        out[f"{sec}.{k}"] = v
            else:
                out[str(sec)] = items
    return out


def _reports(folder: Path) -> list[Path]:
    found: list[Path] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for p in entries:
            if p.is_file() and p.name == REPORT:
                found.append(p)
            elif p.is_dir() and depth < MAX_DEPTH and not p.name.startswith("."):
                walk(p, depth + 1)
    walk(Path(folder), 0)
    return found


def run_options(folder: str | Path) -> tuple[dict, list[Path]]:
    """Every option the run in `folder` recorded, from each report.json in it that records any: (options,
    the reports read). When two reports record one option, the one nearer the run's folder wins, then
    the first by path."""
    folder = Path(folder)
    out: dict = {}
    used: list[Path] = []
    for rp in sorted(_reports(folder), key=lambda p: (len(p.relative_to(folder).parts), str(p))):
        try:
            opts = options_of(json.loads(rp.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if opts:
            used.append(rp)
            for k, v in opts.items():
                out.setdefault(k, v)
    return out, used


def differences(a: dict, b: dict) -> list[dict]:
    """The options two runs recorded differently, by name: [{"key", "a", "b", "in_a", "in_b"}]. An option
    only one run recorded has in_* False on the other side (a tool that records only its changed settings
    then ran that one with the default)."""
    out = []
    for k in sorted(set(a) | set(b)):
        if k in a and k in b and _same(a[k], b[k]):
            continue
        out.append({"key": k, "a": a.get(k), "b": b.get(k), "in_a": k in a, "in_b": k in b})
    return out


def _same(x, y) -> bool:
    if isinstance(x, bool) or isinstance(y, bool):
        return x is y
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return float(x) == float(y)
    return x == y


def compare(run_a: str | Path, run_b: str | Path) -> dict:
    """What two runs recorded, and how it differs: {"a": [reports], "b": [reports], "differences": [...],
    "same": how many options both recorded alike}."""
    oa, ra = run_options(run_a)
    ob, rb = run_options(run_b)
    diff = differences(oa, ob)
    same = len(set(oa) & set(ob)) - sum(1 for d in diff if d["in_a"] and d["in_b"])
    return {"a": [str(p) for p in ra], "b": [str(p) for p in rb], "differences": diff, "same": same}


def shown(value, recorded: bool = True) -> str:
    """A value as a person reads it: lists joined, None as worked out by the tool."""
    if not recorded:
        return "default (not recorded)"
    if value is None:
        return "auto"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, list):
        return ", ".join(shown(v) for v in value) or "none"
    if isinstance(value, dict):
        return json.dumps(value, separators=(", ", ": "))
    return str(value)

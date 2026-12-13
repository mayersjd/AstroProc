"""The settings two runs of one target used, and which differ (#199), through astrocore's own
runsettings module, loaded straight from the tools folder as the gear, site and history files are."""
from __future__ import annotations

from pathlib import Path

# runsettings.py's own imports, named here so the frozen AstroProc.exe bundles them
import json  # noqa: F401

from . import runs
from .helpers import SourceModule


class SettingsDiffUnavailable(Exception):
    pass


_SOURCE = SourceModule("runsettings", SettingsDiffUnavailable, "1.17.0")


def load_module(tools_dir: str | Path):
    return _SOURCE.load(tools_dir)


def compare(tools_dir: str | Path, run_a: str | Path, run_b: str | Path) -> dict:
    """astrocore.runsettings.compare, with each difference's values in words ("a_text", "b_text")."""
    mod = load_module(tools_dir)
    res = mod.compare(run_a, run_b)
    for d in res["differences"]:
        d["a_text"] = mod.shown(d["a"], d["in_a"])
        d["b_text"] = mod.shown(d["b"], d["in_b"])
    return res


def other_runs(processed: str | Path, run: runs.Run, limit: int = 200) -> list[runs.Run]:
    """The other runs of the same object, newest first."""
    return [r for r in runs.find_runs(Path(processed), limit) if r.obj == run.obj and r.path != run.path]

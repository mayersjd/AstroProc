"""One earlier run's pictures finished again with other finish settings: the tools' `refinish` command (#1265).

AstroProc's Finish tab saves a changed look with it. Unlike a run from the finish stage, which finishes a target's
newest stack with the settings of the day, it goes back to the stack that this run was finished from and starts from the settings
that the run used, so with nothing changed it makes the same pictures. They go in a new run folder. The photo library isn't
searched, so nothing waits for that.

Standard library only: `info` and `--help` load it.
"""
from __future__ import annotations

import json
from pathlib import Path

INFO = "session.json"
NOT_ITS_LOOK = ("workers", "review", "review_points", "output_dirname")          # how a run goes, not how its pictures look

COMMAND = {"name": "refinish", "title": "Finish a run again",
           "description": "Makes an earlier run's finished pictures again with its own settings and the changes you give, in a "
                          "new run folder. AstroProc's Finish tab saves a picture with it.",
           "root": "none", "outputs": "a new run folder beside the run's"}


def add_parser(sub, presets: bool = False):
    from . import clitools
    sp = sub.add_parser("refinish", help="finish an earlier run's pictures again, with its settings and your changes")
    sp.add_argument("--run", type=Path, required=True, metavar="DIR",
                    help="the run's folder, or one of its folders of finished pictures for those alone")
    clitools.add_set_arg(sp, "change one setting, e.g. --set finish.saturation=1.5 (repeatable; the value is JSON, else text)")
    if presets:
        clitools.add_preset_arg(sp)
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    return sp


def usable(sets: list[str], stages: list[str], rep) -> list[str]:
    """The --set changes that finishing again can use. The settings of the stages before the finish change nothing, because the
    run's stack stays as it is: they are left out, also of the new run's record, with a warning."""
    earlier = {s: stage for s in sets for stage in [s.split(".")[0].strip()] if stage in stages and stage != "finish"}
    if earlier:
        first = min(earlier.values(), key=stages.index)
        rep.warning(f"not used: {', '.join(earlier)}. refinish keeps the run's stack and only finishes it again. "
                    f"For {'this' if len(earlier) == 1 else 'these'}, use run --from {first}")
    return [s for s in sets if s not in earlier]


def recorded(settings: dict, defaults: dict) -> dict:
    """What session.json keeps of a run's settings: the finish's own in full, so that a later version's defaults don't change
    them, and what differs from the defaults in the rest. The observing site stays out: it is private, and the shared site file has it."""
    out = {"finish": dict(settings["finish"])}
    for sec, items in settings.items():
        if sec in ("finish", "site") or not isinstance(items, dict):
            continue
        own = {k: v for k, v in items.items() if k not in NOT_ITS_LOOK and v != defaults.get(sec, {}).get(k)}
        if own:
            out[sec] = own
    return out


class Earlier:
    """An earlier run, by its folder or by one of its picture folders. ValueError when it is neither."""

    def __init__(self, folder: str | Path, tool: str):
        folder = Path(folder).resolve()
        self.folder = next((d for d in (folder, *folder.parents[:4]) if (d / INFO).is_file()), None)
        if self.folder is None:
            raise ValueError(f"{folder}: no run of {tool} (there is no {INFO} in it or above it)")
        self.info = json.loads((self.folder / INFO).read_text(encoding="utf-8"))
        if self.info.get("tool") != tool:
            raise ValueError(f"{self.folder}: a run of {self.info.get('tool') or 'another tool'}, not of {tool}")
        self.within = folder.relative_to(self.folder).parts           # () for the whole run
        self.settings = self.info.get("settings") or {}
        if "finish" not in self.settings:
            raise ValueError(f"{self.folder.name}: it doesn't say which settings its pictures were finished with. Runs do since "
                             f"AstroProc 2.0: run {tool} once more from its finish stage")
        self.base = self.folder.parent / self.folder.name.split("_processed-")[0]
        self.object = str(self.info.get("object") or self.folder.parent.name)

    def library(self, output_dirname: str) -> Path:
        """The photo library: the folder that holds _processed."""
        return next((d.parent for d in self.folder.parents if d.name == output_dirname), self.folder.parent)

    def again(self, out: Path) -> "Again":
        return Again(self, out)


class Again:
    """The new run, as sessions.write_session_info and the finish stage take one: the earlier run's object and nights."""

    def __init__(self, run: Earlier, out: Path):
        self.object, self.out, self.base = run.object, Path(out), run.base
        self.name = str(run.info.get("name") or run.folder.name)
        self.target = self.source = Path(run.info.get("source") or run.folder)
        self.date = str(run.info.get("date") or "")
        self._info = {k: v for k, v in run.info.items() if k in ("source", "name", "object", "date", "nights", "nights_chosen", "files",
                                                                "gear", "target_altitude")}

    def as_dict(self) -> dict:
        return {**self._info, "out": str(self.out)}

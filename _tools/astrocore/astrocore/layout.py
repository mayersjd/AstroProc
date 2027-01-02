"""Where a run's files are: in three folders, so that what you keep, what you finish by hand and what is only there for checking stay
apart (#1757).

    <result folder>/
        finished/     the pictures and videos to keep and share
        linear/       the stacks, not stretched, to finish by hand
        details/      previews, plots, calibration, reports, and the tool's own records
        session.json  what the run is

A result folder is a run's own folder, or one inside it for each part that has pictures of its own: a focal length (`200mm`), or a
night's stack (`stacks/200mm_ISO800_120s`). What a stage writes besides pictures is in `details/<stage>` where two stages
would use the same name (`report.json`).

Runs made before AstroProc 2.0 have their files without these folders. They are never moved: `at` finds a file in either place.

Standard library only, so AstroProc can load it without the tools' packages.
"""
from __future__ import annotations

import re
from pathlib import Path

FINISHED, LINEAR, DETAILS = GROUPS = ("finished", "linear", "details")
TOP = {"session.json", "note.txt", "starred.txt"}           # what a run is, and what you said about it
STAGES = ("finish", "hdr", "ring", "lunar", "composite", "timelapse")    # a stage's own pictures go into finished and linear without its name
OLD = {"finish": "finished"}                                # what a stage's folder was called before AstroProc 2.0, where that differs

_LINEAR = re.compile(r"(stack|combined|linear_(prepared|calibrated))(_float32)?\.(tif|fits|xisf)"      # stacks, and the finish's own
                     r"|(stack|map|earthshine)_linear\.tif|.*_linear(_float32)?\.tif|.*_(stack|flattened)_float32\.tif|.*\.(fits|xisf)|best_frames\.ser")
_NOT_LINEAR = re.compile(r"noise_linear\.tif")              # a map of the noise, not a picture
_FINISHED = re.compile(r"(natural|hdr|enhanced|eye|hoo|starless|stars|composite|comet|structure_\w+|tail|tail_sun_right)\.(jpg|tif)"     # deep sky, comets
                       r"|(animation|tail_series|tail_changes)\.(mp4|gif)|lightcurve\.png"
                       r"|(final|final_inverted|earthshine)\.(jpg|png|tif)|map\.png|timelapse\.gif"                     # planets, Sun, Moon
                       r"|(corona|diamond_ring|ring|beads|contact|phases|moon)_[^/]*\.(jpg|tif)"                                    # eclipses
                       r"|(eclipse|lunar)_(timelapse_[^/]*|realtime)\.(mp4|gif)"
                       r"|(contacts|phases)/.*\.(jpg|tif)")


def _split(name: str) -> tuple[str, str]:
    """("hdr", "contacts/C2_best.jpg") for "hdr/contacts/C2_best.jpg"; ("", name) for a file that isn't a stage's."""
    first, _, rest = name.partition("/")
    return (first, rest) if rest and first in STAGES else ("", name)


def group(name: str) -> str:
    """The folder that a file belongs in, by its name in the result folder ("hdr/report.json"); "" for one that stays at the top."""
    _, own = _split(name)
    if name in TOP:
        return ""
    if _LINEAR.fullmatch(own) and not _NOT_LINEAR.fullmatch(own):
        return LINEAR
    return FINISHED if _FINISHED.fullmatch(own) else DETAILS


def _stacks(folder, name: str) -> tuple[Path, str]:
    """A file of a night's `stacks` folder ("stacks/stacks.csv"), which is a result folder of its own."""
    return (Path(folder, "stacks"), name[7:]) if name.startswith("stacks/") else (Path(folder), name)


def new(folder, name: str, kind: str | None = None) -> Path:
    """Where a new run writes the file. kind: its folder, for a name that doesn't say it (a look that someone named)."""
    folder, name = _stacks(folder, name)
    kind = group(name) if kind is None else kind
    own = _split(name)[1] if kind in (FINISHED, LINEAR) else name
    return Path(folder, *([kind] if kind else []), *own.split("/"))


def old(folder, name: str) -> Path:
    """Where a run before AstroProc 2.0 wrote it."""
    folder, name = _stacks(folder, name)
    stage, own = _split(name)
    return Path(folder, *([OLD.get(stage, stage)] if stage else []), *own.split("/"))


def at(folder, name: str, kind: str | None = None) -> Path:
    """The file (or the folder in details, as "calibration") of this name in a result folder: where it is, in a new run or in one from
    before AstroProc 2.0, else where a new run writes it."""
    there = new(folder, name, kind)
    if there.exists():
        return there
    before = old(folder, name)
    return before if before.exists() else there


def to(folder, name: str, kind: str | None = None) -> Path:
    """Where to write the file: `at`, with its folder made."""
    path = at(folder, name, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def beside(stage, name: str, make: bool = False) -> Path:
    """A file of a stage that has a folder of its own, by that folder (`details/hdr`, or `hdr` before AstroProc 2.0): `at`, or with make `to`.
    Any other folder holds its files itself."""
    stage = Path(stage)
    if stage.name not in STAGES:
        folder = stage / name
        if make:
            folder.parent.mkdir(parents=True, exist_ok=True)
        return folder
    folder = stage.parent.parent if stage.parent.name == DETAILS else stage.parent
    return (to if make else at)(folder, f"{stage.name}/{name}")


def result_of(path) -> Path:
    """The result folder that a file is in, or that one of its three folders belongs to."""
    path = Path(path)
    for p in (path, *path.parents[:2]):
        if p.name in GROUPS:
            return p.parent
    return path if path.is_dir() else path.parent


def key(rel: str) -> str:
    """A name for a file of a run that is the same in both layouts, from its path inside the run ("300mm/details/finish/report.json" and
    "300mm/finished/report.json" are both "300mm/finish/report.json"), to compare a run from before AstroProc 2.0 with a new one."""
    *folders, file = rel.split("/")
    own = f"{folders[-1]}/{file}" if folders and folders[-1] in ("contacts", "phases") else file
    keep = group(own) == DETAILS
    out = []
    for d in folders:
        stage = next((s for s, was in OLD.items() if was == d), d)
        if d not in (LINEAR, DETAILS) and not (stage in STAGES and not keep):
            out.append(stage)
    return "/".join([*out, file])


def reports(stacks) -> list[Path]:
    """The report.json of each stack in a night's `stacks` folder."""
    stacks = Path(stacks)
    folders = sorted(d for d in stacks.iterdir() if d.is_dir() and d.name not in GROUPS) if stacks.is_dir() else []
    return [p for d in folders if (p := at(d, "report.json")).is_file()]

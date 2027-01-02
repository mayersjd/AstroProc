"""Where a run's files are, and what each one is, for the Results tab (#1757). Qt-free.

A run's files are in three folders (`astro-pipeline-interface.md`, *Output*): `finished`, `linear` and `details`. Runs made before the tools
did that keep their files where they were: `find` looks in both places, and `grouped` sorts an older run's files by their names, by the
rules the tools use themselves (astrocore's layout.py, loaded from the tools folder as the gear module is).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .helpers import SourceModule

PLANS = "_plans"                 # astroplan's results, which aren't sorted
FINISHED, LINEAR, DETAILS = NAMES = ("finished", "linear", "details")


@dataclass(frozen=True)
class Group:
    name: str                    # the folder's
    title: str
    about: str


GROUPS = (Group(FINISHED, "Finished", "The pictures and videos to keep and share"),
          Group(LINEAR, "Linear", "The stacks before any stretch, to finish yourself in another program"),
          Group(DETAILS, "Details", "Previews, plots, calibration, reports and the run's own records: for checking how it went"))


class LayoutUnavailable(Exception):
    pass


_SOURCE = SourceModule("layout", LayoutUnavailable, "2.0")


def find(folder, name: str) -> Path:
    """A record of the run or the result in `folder` ("cover.json", "calibration/calibration.json"): in its details folder, or where a run
    from before had it."""
    there = Path(folder, DETAILS, name)
    return there if there.exists() else Path(folder, name)


def find_finish(folder, name: str) -> Path:
    """A record of the finish ("report.json") of the result in `folder`, or of the one whose finished, linear or details folder it is."""
    top = result_of(folder)
    there = top / DETAILS / "finish" / name
    return there if there.exists() else Path(folder, name)


def result_of(folder) -> Path:
    """The result that a finished, linear or details folder belongs to; any other folder itself."""
    folder = Path(folder)
    return folder.parent if folder.name in NAMES else folder


@lru_cache(maxsize=512)
def _sorted_by_tool(result: str, _changed: int) -> bool:
    return Path(result, DETAILS).is_dir()


def _by_folder(path: Path, top: Path) -> str:
    """The group of a file that a tool put in one of the three folders; "" for a file of an older run, whose `finished` folder had its stacks
    and records too."""
    for d in path.parents:
        if d.name in (LINEAR, DETAILS):
            return d.name
        if d.name == FINISHED:
            try:
                return FINISHED if _sorted_by_tool(str(d.parent), d.parent.stat().st_mtime_ns) else ""
            except OSError:
                return ""
        if d == top:
            break
    return ""


def _by_name(path: Path, layout) -> str:
    """The group of an older run's file, from its name."""
    own = f"{path.parent.name}/{path.name}" if path.parent.name in ("contacts", "phases") else path.name
    return layout.group(own) if layout is not None and PLANS not in path.parts else DETAILS


def grouped(paths: list[str], folder, tools_dir) -> dict[str, list[str]]:
    """{group: its files, in their order} for the files found under `folder`. Empty when there is nothing to tell apart: one group only, or
    a tool that doesn't sort its files (the planner)."""
    try:
        layout = _SOURCE.load(tools_dir) if tools_dir else None
    except (LayoutUnavailable, OSError):
        layout = None
    out: dict[str, list[str]] = {n: [] for n in NAMES}
    for p in paths:
        path = Path(p)
        out[_by_folder(path, Path(folder)) or _by_name(path, layout) or DETAILS].append(p)
    return {n: v for n, v in out.items() if v} if (out[FINISHED] or out[LINEAR]) and sum(map(bool, out.values())) > 1 else {}


_WORDS = [(re.compile(rx), text) for rx, text in (
    # deep sky and comets
    (r"natural", "Natural look"), (r"enhanced", "Enhanced look"), (r"hdr", "HDR look"), (r"eye", "As the eye sees it"),
    (r"hoo", "The gas in two colours (HOO)"), (r"starless", "Without the stars"), (r"stars", "The stars alone"),
    (r"composite", "Sharp stars and a sharp comet"), (r"comet", "The comet without stars"),
    (r"structure_(ls|rho|radial)", "The coma's structure"), (r"tail", "The faint tail"), (r"tail_sun_right", "The tail, turned away from the Sun"),
    (r"animation", "The comet moving"), (r"tail_series", "The tail through the night"), (r"tail_changes", "Changes in the tail"),
    (r"tail_model", "Dust-tail lines"), (r"(composite_)?chart", "Labelled sky chart"), (r"lightcurve", "The comet's light curve"),
    (r"compare", "Before and after the finish"), (r"background_model", "The sky gradient taken out"),
    (r"background_samples", "Where the sky was measured"), (r"colour_calibration", "Colour calibration"),
    (r"contribution", "Which night counts where"), (r"flatness", "Star sharpness across the field"),
    (r"flatness_corners", "Corners, edges and centre"), (r"track", "Where the comet was"), (r"preview", "Quick preview"),
    (r"preview_hdr", "Quick preview, HDR"), (r"session_health_focus", "Focus through the night"),
    # planets, the Sun and the Moon
    (r"final", "Finished picture"), (r"final_inverted", "Finished picture, inverted"), (r"quality", "Each frame's sharpness"),
    (r"reliable_detail", "Which detail to trust"), (r"moons_labelled", "The moons by name"), (r"(final_)?labels", "Labelled picture"),
    (r"spots", "Sunspot groups, numbered"), (r"map", "Map of the planet"), (r"earthshine", "Earthshine"), (r"timelapse", "Time-lapse"),
    # eclipses
    (r"corona_natural_.*", "The corona, natural"), (r"corona_enhanced_.*", "The corona, enhanced"),
    (r"corona_streamers_.*", "The corona's streamers"), (r"corona_hdr.*", "The corona, HDR"), (r"diamond_ring.*", "Diamond ring"),
    (r"ring_natural", "Ring of fire, natural"), (r"ring_enhanced", "Ring of fire, enhanced"), (r"beads_.*", "Baily's beads"),
    (r"C([1-4])_.*_best", "Contact {0}: the best frame"), (r"C([1-4])_.*_sequence", "Contact {0}: in sequence"),
    (r"phases_sky", "The phases across the sky"), (r"phases_arc", "The phases on an arc"), (r"phases_shadow", "The Moon in Earth's shadow"),
    (r"phase_(\d+)_.*", "Phase {0}"), (r"moon_(\w+?)_natural", "The Moon ({0}), natural"), (r"moon_(\w+?)_enhanced", "The Moon ({0}), enhanced"),
    (r"(?:eclipse|lunar)_timelapse_smooth", "Time-lapse, even clock"), (r"(?:eclipse|lunar)_timelapse_stepping", "Time-lapse, photographs only"),
    (r"eclipse_realtime", "The eclipse, totality in real time"), (r"brightness_matching", "Brightness of each exposure run"),
    # linear
    (r"(stack|combined)(_float32|_linear)?", "The stack"), (r"linear_prepared", "Ready for noise reduction"),
    (r"linear_calibrated(_float32)?", "Ready to stretch"), (r"noise_linear", "The stack's noise"),
    (r"(composite|comet|stars)_linear_float32", "Ready to stretch ({0})"), (r"corona_linear_float32", "The corona, not stretched"),
    (r"earthshine_(stack|flattened)_float32", "Earthshine, not stretched"),
    # records
    (r"report", "What was done, in numbers"), (r"manifest", "The frames and their grades"), (r"session", "What the run is"),
    (r"session_health", "How the session went"), (r"capture_advice", "Advice for next time"), (r"diagnosis", "Why the picture looks like this"),
    (r"focal_lengths", "Measured focal lengths"), (r"stacks", "The stacks made"), (r"gear", "The gear used"),
    (r"calibration_plan", "Which calibration goes with which lights"), (r"crash", "The error that stopped the run"),
)]
_SHEETS = {"light": "the lights", "bias": "bias frames", "dark": "darks", "flat": "flats", "totality": "totality", "partial": "partial phases",
           "contact": "contacts", "reject": "rejected frames"}


def title(path) -> str:
    """What a file is, in a few words; "" when it isn't a known one."""
    path = Path(path)
    stem, folder = path.stem, path.parent.name
    if folder == "contact_sheets":
        return f"Contact sheet: {_SHEETS.get(stem.partition('_')[0], stem)}"
    if folder == "stages" and (m := re.fullmatch(r"\d+_(.+)", stem)):
        return f"After the {m[1]} stage"
    if folder == "previews":
        return f"Master {stem.partition('_')[0]}"
    for rx, text in _WORDS:
        if m := rx.fullmatch(stem):
            return text.format(*m.groups()) if "{" in text else text
    return ""


def parts_of(path, folder) -> list[str]:
    """Which part of what is shown a file is from (["300mm"]): the folders between them that say more than the file's title does."""
    try:
        inside = Path(os.path.relpath(path, folder)).parts[:-1]
    except ValueError:                     # another drive on Windows
        return []
    return [p for p in inside if p not in (*NAMES, "stacks", "finish", "hdr", "ring", "lunar", "composite", "timelapse", "stages",
                                                     "contact_sheets", "contacts", "phases", "calibration", "previews")]

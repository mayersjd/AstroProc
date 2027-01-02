"""Calibration frames: the shared library and per-night sets, and matching them to lights.

The library is any folder named in general.calibration_dirs (default
"Cameras") inside the photo library, laid out like

    Cameras\\<camera>\\Bias|Darks|Flats|Dark Flats\\<description>\\[<sub>]\\*.CR2

The kind comes from the folder names. ISO, exposure, date and camera come
from each file's EXIF, so folder descriptions don't have to be exact. Words in
the description are kept as tags (focal length "200mm"/"1250mm", "FocRed",
"Lpro", temperature "13C", dates) and shown in the plan; flats are matched to
lights by optics (EXIF focal length: a lens reports it, a telescope doesn't)
and then ranked by how well they explain the lights' vignetting.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import frames as _frames
from . import zips
from .folders import walk

CAL_KINDS = ("bias", "dark", "flat", "darkflat")
MIN_SET_FRAMES = 3          # smaller calibration sets are used only when nothing else fits
ASSUMED_COMBINED = 16       # a ready-made master that doesn't say how many frames are in it counts as this many


def kind_from_text(text: str) -> str:
    """Calibration kind named in a path ('' if none)."""
    t = text.lower().replace("_", " ").replace("-", " ")
    if re.search(r"dark\s*flat|flat\s*dark", t):
        return "darkflat"
    if "bias" in t or "offset" in t:
        return "bias"
    if "dark" in t:
        return "dark"
    if "flat" in t:
        return "flat"
    return ""


def tags_from_text(text: str) -> dict:
    """Descriptive tags from folder names: focal length, reducer, filter, temperature, date."""
    t = text.replace("\\", "/")
    tags: dict = {}
    m = re.search(r"(\d{2,4})\s*mm", t, re.I)
    if m:
        tags["focal_mm"] = int(m[1])
    if re.search(r"foc\s*red|reducer|\bfr\b|\b0\.\d+x\b", t, re.I):
        tags["reducer"] = True
    m = re.search(r"\b(l[\s-]?pro|uhc|cls|l[\s-]?enhance|l[\s-]?extreme|h[\s-]?alpha|oiii|ir[\s-]?cut|lpr)\b", t, re.I)
    if m:
        tags["filter"] = m[1]
    m = re.search(r"(?:^|[_\s/-])(-?\d{1,2})\s*C(?:$|[_\s/-])", t)
    if m:
        tags["temp_c"] = int(m[1])
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", t)
    if m:
        tags["date"] = f"{m[1]}-{m[2]}-{m[3]}"
    else:
        m = re.search(r"(?:^|[/_\s-])(\d\d)(\d\d)(\d\d)(?:$|[/_\s-])", t)      # yymmdd
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31:
            tags["date"] = f"20{m[1]}-{m[2]}-{m[3]}"
    return tags


def exposure_slug(t: float) -> str:
    if t is None or not math.isfinite(t) or t <= 0:
        return "unknown"
    if t < 0.25:
        return f"1-{round(1 / t)}s"
    return f"{t:g}s".replace(".", "p")


def fmt_exposure(t: float) -> str:
    if t is None or not math.isfinite(t) or t <= 0:
        return "?"
    if t < 0.25:
        return f"1/{round(1 / t)}"
    return f"{t:g}s"


@dataclass
class CalSet:
    id: str
    kind: str                       # bias | dark | flat | darkflat
    camera: str
    iso: int
    exposure_s: float
    files: list[str] = field(default_factory=list)
    date: str = ""                  # median capture date (YYYY-MM-DD)
    first: str = ""
    last: str = ""
    optics: str = ""                # from EXIF focal length (flats)
    tags: dict = field(default_factory=dict)
    source: str = "library"         # session (the night's own) | target (in its folder, of another date) | library
    folder: str = ""
    master: dict | None = None      # a ready-made master's readers.master_info: its one file is used as it is

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def averaged(self) -> int:
        """How many frames its master averages."""
        return (self.master.get("combined") or ASSUMED_COMBINED) if self.master else len(self.files)

    @property
    def unsaid(self) -> list[str]:
        """What a ready-made master's header doesn't give, of what sets are matched by."""
        return list(self.master.get("missing") or []) if self.master else []

    @property
    def label(self) -> str:
        what = "ready-made master" if self.master else f"{len(self.files)} frames"
        return f"{self.kind} ISO{self.iso} {fmt_exposure(self.exposure_s)} ({what}, {self.date or 'undated'})"


def _median_time(ts: list[str]) -> tuple[str, str, str]:
    times = sorted(t for t in ts if t)
    if not times:
        return "", "", ""
    return times[len(times) // 2][:10], times[0], times[-1]


def cluster_exposures(values: list[float], tol: float = 0.05) -> dict[float, int]:
    """Cluster index per exposure: sorted, a new cluster starts more than tol above the
    cluster's first value (no rounding boundaries that split equal settings)."""
    out: dict[float, int] = {}
    k, first = -1, None
    for v in sorted(set(x for x in values if x is not None and math.isfinite(x) and x > 0)):
        if first is None or v > first * (1 + tol):
            k, first = k + 1, v
        out[v] = k
    return out


def _exp_bucket(t: float, clusters: dict[float, int]) -> int:
    if t is None or not math.isfinite(t) or t <= 0:
        return -1
    return clusters.get(t, -1)


def _calibration_bases(library: Path, gen: dict) -> list[str]:
    """The calibration folders to look in: the configured ones, then (unless turned off) the library's
    top-level folders whose names say calibration."""
    bases = list(gen["calibration_dirs"])
    if gen.get("calibration_auto_dirs", True) and library.is_dir():
        from .sessions import is_calibration_name, is_target_name
        for d in sorted(os.listdir(library)):
            if (not d.startswith(("_", ".")) and zips.is_dir(library / d) and is_calibration_name(d)
                    and not is_target_name(d, gen) and d.lower() not in {b.lower() for b in bases}):
                bases.append(d)
    return bases


def _frame_folders(library: Path, bases: list[str]) -> dict[Path, list[Path]]:
    """Every folder under the calibration folders, with the frames in it."""
    folders: dict[Path, list[Path]] = defaultdict(list)
    for name in bases:
        base = library / name
        if not zips.is_dir(base) and zips.is_zip(library / f"{name}.zip"):
            base = library / f"{name}.zip"
        if not zips.is_dir(base):
            continue
        for dirpath, dirs, files in walk(base):
            dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
            for f in files:
                if Path(f).suffix.lower() in _frames.FRAME_EXTS:
                    folders[Path(dirpath)].append(Path(dirpath) / f)
    return folders


def _folder_kinds(rel: str, files: list[Path], exif: dict, warnings: list[str]) -> dict[str, list[Path]]:
    """A folder's frames by kind of calibration frame. The folder's path gives one kind to them all; else each
    frame's own type counts, so one folder can hold several kinds (#1387), and the frames without a type are
    judged by their pixels (with a warning, also when those don't tell)."""
    kind = kind_from_text(rel)
    if kind:
        return {kind: files}
    kinds: dict[str, list[Path]] = defaultdict(list)
    for p in files:
        declared = _frames.declared_frame_type(p)
        kinds[declared if declared in CAL_KINDS else ""].append(p)
    rest = kinds.pop("", [])
    if not rest:
        return kinds
    which = f"{len(rest)} of its {len(files)} frames, which don't say their type," if kinds else "its frames"
    kind = kind_from_pixels(rest, exif)
    if not kind:
        warnings.append(f"calibration folder without bias/dark/flat in its path, and {which} "
                        f"don't look like either, skipped: {rel}")
        return kinds
    warnings.append("calibration folder without bias/dark/flat in its path: "
                    + (f"{which} taken as {kind} from their pixels: {rel}" if kinds else
                       f"taken as {kind} from its frames: {rel}"))
    kinds[kind] += rest
    return kinds


def _exposure_groups(files: list[Path], exif: dict, by_filter: bool = False) -> dict[tuple, list[Path]]:
    """A folder's readable frames grouped by camera, ISO and exposure; with by_filter also by a mono camera's filter."""
    groups: dict[tuple, list[Path]] = defaultdict(list)
    clusters = cluster_exposures([exif.get(str(p), {}).get("exposure_s") for p in files])
    for p in sorted(files):
        ex = exif.get(str(p), {})
        if "error" in ex:
            continue
        groups[(ex.get("camera", ""), int(ex.get("iso", 0) or 0),
                _exp_bucket(ex.get("exposure_s", float("nan")), clusters),
                ex.get("filter", "") if by_filter else "")].append(p)
    return groups


def _median_exposure(infos: list[dict]) -> float:
    """The median of the frames' exposures that are known (NaN when none is)."""
    exps = [i.get("exposure_s", float("nan")) for i in infos]
    exps = [e for e in exps if e is not None and math.isfinite(e)]
    return statistics.median(exps) if exps else float("nan")


def _master_set(p: Path, sid: str, kind: str, ex: dict, telescope_label: str, tags: dict, source: str,
                night: str = "") -> CalSet:
    """The set of one ready-made master: what its header leaves out stays empty, and `unsaid` names it."""
    m = ex["master"]
    exp = ex.get("exposure_s", float("nan"))
    stamp = ex.get("timestamp", "")
    return CalSet(id=sid, kind=kind, camera="" if "camera" in m["missing"] else ex.get("camera", ""),
                  iso=int(ex.get("iso", 0) or 0), exposure_s=exp, files=[str(p)],
                  date=stamp[:10] or tags.get("date", "") or night, first=stamp, last=stamp,
                  optics=_frames.optics_label(ex.get("focal_mm", 0.0), telescope_label if "focal length" not in m["missing"]
                                              else "", ex.get("filter", "") if kind == "flat" else ""),
                  tags=tags, source=source, folder=str(p.parent), master=m)


def _folder_sets(folder: Path, rel: str, kind: str, files: list[Path], exif: dict, gen: dict,
                 mixed: bool = False) -> list[CalSet]:
    """A folder's calibration sets of one kind: one, or one per camera, ISO and exposure when it holds several.
    mixed: the folder has frames of other kinds too, so the set's id names its kind."""
    ready = [p for p in files if exif.get(str(p), {}).get("master")]
    sets = [_master_set(p, f"{rel}#{p.name}", kind, exif[str(p)], gen["telescope_label"], tags_from_text(f"{rel}/{p.stem}"),
                        "library") for p in sorted(ready)]
    files = [p for p in files if p not in set(ready)]
    tags = tags_from_text(rel)
    groups = _exposure_groups(files, exif, by_filter=kind == "flat")
    multi = len(groups) > 1
    for (camera, iso, _, band), ps in sorted(groups.items(), key=lambda kv: kv[0]):
        exp = _median_exposure([exif[str(p)] for p in ps])
        date, first, last = _median_time([exif[str(p)].get("timestamp", "") for p in ps])
        focal = statistics.median([exif[str(p)].get("focal_mm", 0.0) or 0.0 for p in ps])
        parts = ([kind] if mixed else []) + ([*([band] if band else []), f"ISO{iso}_{exposure_slug(exp)}"] if multi else [])
        sid = "#".join([rel, "_".join(parts)] if parts else [rel])
        sets.append(CalSet(id=sid, kind=kind, camera=camera or _camera_from_path(rel), iso=iso,
                           exposure_s=exp, files=[str(p) for p in ps], date=date or tags.get("date", ""),
                           first=first, last=last, optics=_frames.optics_label(focal, gen["telescope_label"], band),
                           tags=tags, source="library", folder=str(folder)))
    return sets


def scan_library(library: Path, gen: dict, cache, progress=None) -> tuple[list[CalSet], list[str]]:
    """All calibration sets in the library's calibration folders. Returns (sets, warnings)."""
    sets: list[CalSet] = []
    warnings: list[str] = []
    folders = _frame_folders(library, _calibration_bases(library, gen))
    all_files = [p for fs in folders.values() for p in fs]
    exif = cache.get_many(all_files, progress) if all_files else {}
    for folder, files in sorted(folders.items()):
        rel = folder.relative_to(library).as_posix()
        kinds = _folder_kinds(rel, files, exif, warnings)
        for kind, fs in sorted(kinds.items()):
            sets += _folder_sets(folder, rel, kind, fs, exif, gen, mixed=len(kinds) > 1)
    return sets, warnings


def kind_from_pixels(files: list[Path], exif: dict, bias_max_exposure: float = 0.001,
                     flat_level: float = 0.05) -> str:
    """Bias, dark or flat for a folder whose name doesn't say: from the exposure and how much
    light the first readable frame caught ('' if it can't tell)."""
    for p in files[:3]:
        ex = exif.get(str(p), {})
        if "error" in ex:
            continue
        try:
            img, meta = _frames.read_mosaic(Path(p))
        except Exception:  # noqa: BLE001
            continue
        black = float(sum(meta["black"]) / len(meta["black"]))
        level = (float(_median_sample(img)) - black) / max(meta["clip"] - black, 1.0)
        if level >= flat_level:
            return "flat"
        exp = ex.get("exposure_s")
        if exp is not None and math.isfinite(exp) and exp <= bias_max_exposure:
            return "bias"
        return "dark"
    return ""


def _median_sample(img) -> float:
    import numpy as np
    return float(np.median(img[::7, ::7]))


def _camera_from_path(rel: str) -> str:
    parts = rel.split("/")
    return parts[1] if len(parts) > 2 else ""


def session_sets(frames: list, night: str) -> list[CalSet]:
    """Calibration sets from frames classified bias/dark/flat among one night's own. Those of another date, which their
    place in the target's folder gives to this night (sessions._share_calibration), are sets of their own, of source
    "target"."""
    from . import readers
    frames = [f for f in frames if f.cls in CAL_KINDS]
    out, ready = [], set()
    for f in frames:
        if (m := readers.master_info(Path(f.path))) is not None:
            ready.add(f.path)
            s = _master_set(Path(f.path), "", f.cls, {**_frames.read_exif(Path(f.path)), "master": m}, "", tags_from_text(f.path), "")
            s.source = "session" if _days(s.date, night) <= 1 else "target"
            s.id = _own_name(f"night {night}" if s.source == "session" else "target", Path(f.path), {o.id for o in out})
            if "focal length" not in m["missing"]:
                s.optics = f.optics                      # else _master_set's, which still has a flat's filter
            out.append(s)
    frames = [f for f in frames if f.path not in ready]
    other = [f for f in frames if _dated(f) != night]
    return out + _frame_sets([f for f in frames if _dated(f) == night], night) + _sets_of_other_dates(other)


def _dated(f) -> str:
    """The night a frame is sorted into by its time, else by a date in its folders' names (sessions.split_nights)."""
    from .sessions import date_from_name
    return f.night or next((d for d in map(date_from_name, reversed(Path(f.path).parts[:-1])) if d), "undated")


BATCH_GAP_H = 12.0          # calibration frames further apart than this were shot at two times: flats then differ by dust


def _sets_of_other_dates(frames: list) -> list[CalSet]:
    """The sets of a target's darks, flats and bias frames that were shot on other dates than the lights: one for each
    time they were shot and, for flats, each optics."""
    out: list[CalSet] = []
    for optics in sorted({f.optics if f.cls == "flat" else "" for f in frames}):
        batch: list = []
        mine = sorted((f for f in frames if (f.optics if f.cls == "flat" else "") == optics), key=lambda f: (f.timestamp, f.path))
        for f, after in zip(mine, [*mine[1:], None], strict=True):
            batch.append(f)
            if after is None or _hours(f, after) > BATCH_GAP_H:
                for s in _frame_sets(batch, ""):
                    s.id, s.source = _free_id(f"target/{s.id}_{s.date or 'undated'}", {o.id for o in out}), "target"
                    out.append(s)
                batch = []
    return out


def _hours(a, b) -> float:
    """The hours from one frame to the next; none when a frame has no time."""
    return (b.time - a.time).total_seconds() / 3600 if a.time and b.time else 0.0


def _free_id(sid: str, taken: set[str]) -> str:
    """An id that isn't taken: with a number behind it when it is."""
    return next(i for i in (sid, *(f"{sid}#{n}" for n in range(2, len(taken) + 3))) if i not in taken)


def _frame_sets(frames: list, night: str) -> list[CalSet]:
    """The sets in calibration frames that were shot together: one for each kind, camera, ISO, exposure and, for flats,
    filter. night: the one they are of, for the ids and as the date of frames without one; "" for none."""
    out = []
    groups: dict[tuple, list] = defaultdict(list)
    clusters = cluster_exposures([f.exposure_s for f in frames])
    for f in frames:
        band = f.filter if f.cls == "flat" else ""          # a dark or bias is the same behind any filter
        groups[(f.cls, f.camera, f.iso, _exp_bucket(f.exposure_s, clusters), band)].append(f)
    for (kind, camera, iso, _, band), fs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        exp = statistics.median(f.exposure_s for f in fs)
        date, first, last = _median_time([f.timestamp for f in fs])
        folders = sorted({str(Path(f.path).parent) for f in fs})
        name = "_".join([kind, *([band] if band else []), f"ISO{iso}", exposure_slug(exp)])
        out.append(CalSet(id=f"night {night}/{name}" if night else name, kind=kind, camera=camera,
                          iso=iso, exposure_s=exp, files=sorted(f.path for f in fs), date=date or night,
                          first=first, last=last, optics=fs[0].optics,
                          tags=tags_from_text(" ".join(folders)), source="session", folder=folders[0]))
    return out


def _own_name(where: str, p: Path, taken: set[str]) -> str:
    """A master's id: where it comes from and its file name, with its folder's name too when another has that id."""
    sid = f"{where}/{p.name}"
    return _free_id(f"{where}/{p.parent.name}/{p.name}", taken) if sid in taken else sid


# --------------------------------------------------------------------------- matching

def nearness(s: CalSet) -> int:
    """Which sets come first when several fit: the night's own, then those in the target's folder, then the library's."""
    return {"session": 0, "target": 1}.get(s.source, 2)



def _days(a: str, b: str) -> float:
    try:
        return abs((dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days)
    except (TypeError, ValueError):
        return 9999.0


def _same_camera(a: str, b: str) -> bool:
    return not a or not b or a.strip().lower() == b.strip().lower()


def _camera_fits(s: CalSet, camera: str, size) -> bool:
    """Whether a set is this camera's. A ready-made master's camera may be written a little differently (cut
    short, or longer): one name has to begin with the other, and the pictures have to be the same size."""
    if _same_camera(s.camera, camera):
        return True
    a, b = s.camera.strip().lower(), camera.strip().lower()
    return bool(s.master and size and list(s.master["size"]) == list(size) and min(len(a), len(b)) >= 4
                and (a.startswith(b) or b.startswith(a)))


ROLE_KINDS = {"bias": ("bias",), "dark": ("dark",), "flat": ("flat",), "flat_dark": ("darkflat", "dark")}


def why_not(s: CalSet, role: str, camera: str, iso: int, exposure_s: float, optics: str = "", tol: float = 0.15,
            size=None) -> str:
    """Why a set of the right kind can't serve as this role, '' when it can. What a ready-made master's header
    doesn't give (`unsaid`) doesn't count against it. size: the lights' (width, height), if known."""
    if s.master and size and list(s.master["size"]) != list(size):
        return "{} x {} px, not {} x {}".format(*s.master["size"], *size)
    if not _camera_fits(s, camera, size):
        return f"from another camera, {s.camera}"
    if role != "flat" and s.iso != iso and "gain" not in s.unsaid:
        return f"ISO or gain {s.iso}, not {iso}"
    if role in ("dark", "flat_dark") and not (math.isfinite(s.exposure_s)
                                              and abs(s.exposure_s - exposure_s) <= tol * exposure_s):
        return f"{fmt_exposure(s.exposure_s)}, not {fmt_exposure(exposure_s)}"
    if role == "flat" and optics and s.optics != optics and (why := _other_optics(s, optics)):
        return why
    return ""


def _other_optics(s: CalSet, optics: str) -> str:
    """Why a flat of other optics, or through another filter of a mono camera, can't serve; '' when it can. When the
    flat or the lights don't say their filter, it can't be told from the right one, so it may (guessed_filter)."""
    (base, band), (own, mine) = _frames.split_optics(s.optics), _frames.split_optics(optics)
    if base != own and "focal length" not in s.unsaid:
        return f"optics '{base}', not '{own}'"
    return f"through {band}, not {mine}" if band and mine and band != mine else ""


def guessed_filter(s: CalSet, optics: str) -> bool:
    """Whether only one of a mono camera's lights and this flat says which filter it was taken through."""
    return bool(_frames.split_optics(optics)[1]) != bool(_frames.split_optics(s.optics)[1])


def candidates(sets: list[CalSet], role: str, camera: str, iso: int, exposure_s: float, night: str,
               optics: str = "", tol: float = 0.15, size=None) -> list[CalSet]:
    """Calibration sets usable for one role, best first (same night, then nearest date).

    role: bias (same ISO) | dark (same ISO and exposure) | flat (same optics) |
    flat_dark (dark or dark flat with the flat's ISO and exposure). size: the lights' (width, height).
    """
    out = [s for s in sets if s.kind in ROLE_KINDS[role]
           and not why_not(s, role, camera, iso, exposure_s, optics, tol, size)]

    def key(s: CalSet):
        exp_diff = 0.0
        if role in ("dark", "flat_dark") and math.isfinite(s.exposure_s) and exposure_s > 0:
            exp_diff = abs(math.log(max(s.exposure_s, 1e-6) / exposure_s))
        # a set of only one or two frames makes a noisy master: last resort; then a master that says less
        return (role == "flat" and guessed_filter(s, optics), s.averaged < MIN_SET_FRAMES, len(s.unsaid), nearness(s), _days(s.date, night), exp_diff,
                -s.averaged)

    return sorted(out, key=key)


def turned_down(sets: list[CalSet], role: str, camera: str, iso: int, exposure_s: float, optics: str = "",
                tol: float = 0.15, size=None, most: int = 3) -> str:
    """The ready-made masters of this kind that don't fit, each with the reason: ' (name: why; ...)', '' for none."""
    found = [f"{Path(s.files[0]).name}: {why}" for s in sets if s.master and s.kind in ROLE_KINDS[role]
             and (why := why_not(s, role, camera, iso, exposure_s, optics, tol, size))]
    if len(found) > most:
        found[most:] = [f"and {len(found) - most} more"]
    return f" (ready-made masters that don't fit: {'; '.join(found)})" if found else ""


MAX_SCALED_NOISE = 1.0       # a dark may add at most one light's read noise when scaled to the light's exposure
LOW_SCALED_NOISE = 0.5       # below this a dark is quiet enough, and tonight's own is preferred
MASTER_FRAMES = 64           # a master is made from at most this many frames (calibrate.max_frames)


def scaled_noise(s: CalSet, exposure_s: float) -> float:
    """The noise that a dark set's master brings into a light when its dark current is scaled to the light's
    exposure, in units of one frame's read noise: scaling up multiplies it, more frames average it down."""
    return exposure_s / s.exposure_s / math.sqrt(max(1, min(s.averaged, MASTER_FRAMES)))


def darks_to_scale(sets: list[CalSet], camera: str, iso: int, size=None) -> list[CalSet]:
    """The dark sets of this camera and ISO that are long enough (1 s) to hold some dark current."""
    return [s for s in sets if s.kind == "dark" and math.isfinite(s.exposure_s) and s.exposure_s >= 1.0
            and not why_not(s, "bias", camera, iso, s.exposure_s, size=size)]


def nearest_dark_for_scaling(sets: list[CalSet], camera: str, iso: int, exposure_s: float, night: str,
                             min_frames: int = MIN_SET_FRAMES, size=None) -> CalSet | None:
    """The dark set to scale to a light's exposure: one that adds little noise (scaled_noise), then this
    session's, then the nearest exposure and date. None when every set would add more noise than a light's own
    read noise: such a dark does more harm than the dark current it takes off."""
    def key(s: CalSet):
        noise = scaled_noise(s, exposure_s)
        return (s.averaged < max(min_frames, MIN_SET_FRAMES), noise if noise > LOW_SCALED_NOISE else 0.0,
                nearness(s), abs(math.log(s.exposure_s / exposure_s)), _days(s.date, night))
    return min((s for s in darks_to_scale(sets, camera, iso, size) if scaled_noise(s, exposure_s) <= MAX_SCALED_NOISE),
               key=key, default=None)

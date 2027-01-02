"""Finding targets and nights, and where their results go.

Matches the shared library layout used by planetproc and eclipseproc:

    <library>\\_processed\\<Object>\\<YYYY-MM-DD>\\...        one night (a session)
    <library>\\_processed\\<Object>\\combined\\<optics>\\...  all nights together

A target is a folder whose name starts with a catalogue designation
("M42 - Great Orion Nebula", "NGC 7000", ...), or with general.target_mode
"any" every top-level folder of the library with raw files. Its raw files are split into
nights by their EXIF time, whatever subfolders they are in: frames before
noon (general.night_split_hour) belong to the night that began the evening
before. `--root` may be the whole photo library or one target folder.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import frames as _frames
from . import layout
from . import zips
from .folders import is_results_link, walk

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


@dataclass
class Session:
    target: Path            # target folder (read only)
    object: str             # object name used for the output folder
    night: str              # YYYY-MM-DD (evening the night began), or "undated"
    files: list[str] = field(default_factory=list)
    out: Path = Path()      # the folder this run writes (a stamped run folder)
    base: Path = Path()     # <library>\_processed\<object>\<night>: the run folders sit next to it
    small: bool = False     # fewer frames than a normal night: processed with relaxed minimums
    fixed_out: bool = False  # --out named the folder: the first run writes there, unstamped

    @property
    def name(self) -> str:
        return f"{self.object} {self.night}"

    @property
    def date(self) -> str:
        return self.night

    @property
    def source(self) -> Path:
        return self.target

    def as_dict(self) -> dict:
        return {"source": str(self.target), "name": self.name, "object": self.object, "date": self.night,
                "files": len(self.files), "out": str(self.out)}


@dataclass
class Combined:
    """All nights of one target together (the integrate stage)."""
    target: Path
    object: str
    sessions: list[Session]
    out: Path = Path()
    base: Path = Path()
    fixed_out: bool = False
    chosen: bool = False    # --only picked some of the target's nights: combined from those alone

    @property
    def name(self) -> str:
        return f"{self.object} combined"

    @property
    def date(self) -> str:
        return "combined"

    @property
    def source(self) -> Path:
        return self.target

    def as_dict(self) -> dict:
        d = {"source": str(self.target), "name": self.name, "object": self.object, "date": "combined",
             "nights": [s.night for s in self.sessions], "out": str(self.out)}
        if self.chosen:
            d["nights_chosen"] = True          # only the nights picked with --only, not every night
        return d


# --------------------------------------------------------------------------- targets

def is_target_name(name: str, gen: dict) -> bool:
    low = name.lower()
    if any(low == x.lower() for x in gen["target_include"]):
        return True
    if any(re.search(x, name, re.I) for x in gen["target_exclude"]):
        return False
    return any(re.search(x, name, re.I) for x in gen["target_match"])


def is_calibration_name(name: str) -> bool:
    from .calib_library import kind_from_text
    return bool(kind_from_text(name)) or "calib" in name.lower()


def _skip_dir(d: str, gen: dict) -> bool:
    return (d.startswith(("_", ".")) or d.lower() in {c.lower() for c in gen["calibration_dirs"]}
            or any(re.search(x, d, re.I) for x in gen.get("skip_folders", [])))


# Extra places frames come from (video frames, a JPEG-only folder ...): functions
# fn(folder, found, limit, exclude) -> list of paths, run in order after the normal search.
_FILE_SOURCES: list = []


def register_file_source(fn) -> None:
    if fn not in _FILE_SOURCES:
        _FILE_SOURCES.append(fn)


def raw_files(folder: Path, limit: int | None = None, exclude: Path | None = None) -> list[Path]:
    """Frames under a folder: every registered frame format (frames.FRAME_EXTS), then
    whatever the registered file sources add."""
    out = _frame_files(folder, limit, exclude)
    for src in _FILE_SOURCES:
        if limit and len(out) >= limit:
            break
        out = src(folder, out, limit, exclude)
    return out


def _frame_files(folder: Path, limit: int | None, exclude: Path | None) -> list[Path]:
    out = []
    for dirpath, dirs, files in walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        if exclude is not None and Path(dirpath).resolve() == exclude:
            dirs[:] = []
            continue
        for f in sorted(files):
            if Path(f).suffix.lower() in _frames.FRAME_EXTS:
                out.append(Path(dirpath) / f)
                if limit and len(out) >= limit:
                    return out
    return out


def _has_raw_here(folder: Path) -> bool:
    try:
        return any(Path(n).suffix.lower() in _frames.FRAME_EXTS and zips.is_file(Path(folder) / n) for n in zips.listdir(folder))
    except OSError:
        return False


def _looks_like_library(p: Path, gen: dict) -> bool:
    return (p / gen["output_dirname"]).is_dir() or any((p / c).is_dir() for c in gen["calibration_dirs"])


def _excluded(name: str, gen: dict) -> bool:
    if any(name.lower() == x.lower() for x in gen["target_include"]):
        return False
    return any(re.search(x, name, re.I) for x in gen["target_exclude"])


def _designated(name: str, gen: dict) -> bool:
    """Whether the name has a target's number in it ("C2022 E3"), and not only a word such as "comet"."""
    return any(re.search(r"\d", m[0]) for x in gen["target_match"] if (m := re.search(x, name, re.I))) and not _excluded(name, gen)


def _holds_targets(folder: Path, gen: dict) -> bool:
    """Whether a folder that is named like a target is only the place for some (#1679): "Comet photos", with "C2022 E3" in it.
    Its own name has no target's number, no frame lies in it directly, and one of its folders is named as a target and holds frames."""
    name = zips.name_of(folder)
    if _designated(name, gen) or any(name.lower() == x.lower() for x in gen["target_include"]) or _has_raw_here(folder):
        return False
    try:
        names = sorted(zips.listdir(folder))
    except OSError:
        return False
    return any(_designated(d, gen) and not _skip_dir(d, gen) and zips.is_dir(folder / d) and raw_files(folder / d, 1) for d in names)


def is_target_folder(folder: Path, gen: dict) -> bool:
    """Whether a folder is one target's, by its name and by what is in it."""
    return is_target_name(zips.name_of(folder), gen) and not _holds_targets(folder, gen)


def is_target_root(root: Path, gen: dict) -> bool:
    """Whether --root is one target folder (rather than the library)."""
    if is_target_folder(root, gen):
        return True
    if gen.get("target_mode", "catalogue") != "any":
        return False
    if _looks_like_library(root, gen):
        return False
    # raw files right in the folder, or a library above it: a target
    return _has_raw_here(root) or any(_looks_like_library(p, gen) for p in root.parents)


def find_targets(root: Path, gen: dict) -> list[Path]:
    """Top-most folders under root whose names are targets and that hold raw files
    (general.target_mode "any": every top-level folder with raw files)."""
    if is_target_root(root, gen):
        return [root] if raw_files(root, 1) else []
    if gen.get("target_mode", "catalogue") == "any":
        return _any_targets(root, gen)
    return _named_targets(root, gen)


def _any_targets(root: Path, gen: dict) -> list[Path]:
    """target_mode "any": every top-level folder with raw files, except calibration folders that aren't
    also named as targets."""
    found = []
    for d in sorted(os.listdir(root)):
        p = root / d
        if not zips.is_dir(p) or _skip_dir(d, gen) or _excluded(d, gen) or is_results_link(p):
            continue
        if is_calibration_name(d) and gen.get("calibration_auto_dirs", True) and not is_target_name(d, gen):
            continue
        if raw_files(p, 1):
            found.append(p)
    return found


def _named_targets(root: Path, gen: dict) -> list[Path]:
    """The top-most folders under root named as targets that hold raw files (not looking inside them)."""
    found = []
    for dirpath, dirs, _ in walk(root):
        keep = []
        for d in sorted(dirs):
            if _skip_dir(d, gen):
                continue
            p = Path(dirpath) / d
            if is_target_folder(p, gen):
                if raw_files(p, 1):
                    found.append(p)             # don't descend into a target
                continue
            keep.append(d)
        dirs[:] = keep
    return found


OTHERS = re.compile(r"solar|lunar|calib", re.I)             # the other tools' folders, which target_exclude has no name for


def passed_over(root: Path, gen: dict, targets: list[Path]) -> list[Path]:
    """The folders under a library that hold frames and that no target name makes one of `targets` (#1510): the top-most
    folder of each that has no target in it. Calibration folders, and names that target_exclude or skip_folders leave out
    on purpose, don't count."""
    if gen.get("target_mode", "catalogue") == "any" or is_target_root(root, gen):
        return []
    inside = {p for t in targets for p in (t, *t.parents)}
    found = []
    for dirpath, dirs, _ in walk(root):
        here = Path(dirpath)
        dirs[:] = sorted(d for d in dirs if not (_skip_dir(d, gen) or _excluded(d, gen) or is_calibration_name(d) or OTHERS.search(d)
                                                 or is_target_folder(here / d, gen)))
        if here != root and _has_raw_here(here):
            top = here
            while top.parent != root and top.parent not in inside:
                top = top.parent
            if top not in inside and top not in found:
                found.append(top)
    return found


def library_root(root: Path, gen: dict) -> Path:
    """The photo library: --root itself, unless --root is a target folder inside it."""
    if not is_target_root(root, gen):
        return root if zips.split(root) is None else Path(zips.split(root)[0]).parent
    for parent in [root.parent, *root.parent.parents]:
        if (parent / gen["output_dirname"]).is_dir() or any((parent / c).is_dir() for c in gen["calibration_dirs"]):
            return parent
    return root.parent


def date_from_name(name: str) -> str | None:
    m = re.search(r"(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})", name)
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*([A-Za-z]{3})\s*(\d{2,4})", name)       # 08DEC21
    if m and m[2].upper() in MONTHS:
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        try:
            return dt.date(year, MONTHS[m[2].upper()], int(m[1])).isoformat()
        except ValueError:
            pass
    return None


def split_nights(files: list[Path], exif: dict[str, dict], split_hour: int) -> dict[str, list[str]]:
    nights: dict[str, list[str]] = defaultdict(list)
    for p in files:
        ts = exif.get(str(p), {}).get("timestamp", "")
        night = _frames.night_of(ts, split_hour) if ts else ""
        if not night:
            night = next((d for d in (date_from_name(x) for x in reversed(p.parts[:-1])) if d), "undated")
        nights[night].append(str(p))
    return dict(nights)


def _pick_targets(root: Path, gen: dict, only_targets, picked) -> list[Path]:
    """The target folders to look at: the ones given, or every one under root, narrowed to --only."""
    targets = [Path(p) for p in only_targets] if only_targets else find_targets(root, gen)
    if picked is None:
        return targets
    missing = sorted(set(picked) - {zips.name_of(t).lower() for t in targets})
    if missing:
        raise ValueError("--only: no target folder called " + ", ".join(f"'{m}'" for m in missing)
                         + " in " + str(root))
    return [t for t in targets if zips.name_of(t).lower() in picked]


def _unique_targets(targets: list[Path], warn) -> list[Path]:
    """Keep one folder per name: two folders with the same name would write to the same output
    folders, so keep the one nearest the top of the library and say so."""
    by_name: dict[str, Path] = {}
    for t in sorted(targets, key=lambda p: (len(p.parts), str(p))):
        name = zips.name_of(t).lower()
        if name in by_name:
            if warn:
                warn(f"two target folders named '{zips.name_of(t)}': using {by_name[name]}, leaving out {t} "
                     "(rename one, or add its folder to general.skip_folders)")
            continue
        by_name[name] = t
    return [t for t in targets if by_name.get(zips.name_of(t).lower()) == t]


def _named_calibration(p: Path, t: Path, by_folder: bool = True) -> bool:
    """Whether a frame is a dark, flat or bias by its folders' names below the target (by_folder:
    inventory.folder_hints), or by what it says itself."""
    from .calib_library import CAL_KINDS, kind_from_text
    return bool(by_folder and kind_from_text(" / ".join(p.relative_to(t).parts[:-1]))) or _frames.declared_frame_type(p) in CAL_KINDS


def _with_files(nights: dict[str, list[str]]) -> dict[str, list[str]]:
    return {n: fs for n, fs in nights.items() if fs}


def _without_photos(own: dict[str, list[str]], calibration) -> set[str]:
    """The nights, among a target's, that hold nothing but darks, flats and bias frames. None when there is only one night."""
    return {n for n, fs in own.items() if fs and all(calibration(f) for f in fs)} if len(own) > 1 else set()


def _nights_near(t: Path, files: list[str], nights: dict[str, list[str]], calibration) -> dict[str, list[str]]:
    """The nights that each calibration file in a target's folder is for: those of the photos lying nearest to it.
    That is its own folder's, else the one above's, and so on up to the target's, which has every night. So
    `<target>/Masters.zip` and `<target>/Darks` serve the whole target, and `<target>/2026-01-10/Darks` that folder's
    night. nights: the nights with photos. calibration(file): whether a file among them is a dark, flat or bias."""
    below: dict[Path, list[str]] = {}

    def lit(folder: Path) -> list[str]:
        """The nights with a photo somewhere under a folder."""
        if folder not in below:
            below[folder] = [n for n, fs in sorted(nights.items())
                             if any(folder in Path(f).parents and not calibration(f) for f in fs)]
        return below[folder]
    near: dict[Path, list[str]] = {}
    for d in {Path(f).parent for f in files}:
        up = [x for x in (d, *d.parents) if x == t or t in x.parents]
        near[d] = next((ns for x in up if (ns := lit(x))), [])
    return {f: near[Path(f).parent] for f in files}


def _share_calibration(t: Path, nights: dict[str, list[str]], exif: dict[str, dict], by_folder: bool = True) -> dict[str, list[str]]:
    """The nights of a target with the calibration files that have no photos of their own date, in each night that
    they are for (_nights_near): ready-made masters (#1734), often made months before, and the frames of a date with
    nothing but darks, flats and bias frames (#1743), which so isn't a night. A night's own darks and flats stay that
    night's. What no photo is near stays where its date puts it."""
    known: dict[str, bool] = {}

    def calibration(f: str) -> bool:
        if f not in known:
            known[f] = _named_calibration(Path(f), t, by_folder)
        return known[f]
    made = {f for fs in nights.values() for f in fs if exif.get(f, {}).get("master")}
    own = {n: [f for f in fs if f not in made] for n, fs in nights.items()}
    apart = _without_photos(own, calibration)
    moving = {f: n for n, fs in nights.items() for f in fs if f in made or n in apart}
    if not moving:
        return nights
    serve = _nights_near(t, list(moving), {n: fs for n, fs in _with_files(own).items() if n not in apart}, calibration)
    out = {n: [] if n in apart else list(fs) for n, fs in own.items()}
    for f, date in moving.items():
        for n in serve[f] or [date]:
            out[n].append(f)
    return _with_files(out)


def _target_sessions(t: Path, gen: dict, out_base: Path, cache, progress, by_folder: bool = True) -> list[Session]:
    """Every night of one target that is big enough to process, as sessions."""
    files = raw_files(t, exclude=out_base.resolve())
    exif = cache.get_many(files, progress)
    dated = split_nights(files, exif, gen["night_split_hour"])
    nights = _share_calibration(t, dated, exif, by_folder)
    size = {n: len(dated[n]) for n in nights}                # a night isn't bigger for calibration files of another date
    # a target with no full-size night (a handful of frames, or one quick shot) is still
    # processed when general.small_sets is on: every night it has, with relaxed minimums
    small = (bool(nights) and gen.get("small_sets", True)
             and all(k < gen["min_session_files"] for k in size.values()))
    every, name = [], zips.name_of(t)
    for night, fs in sorted(nights.items()):
        if size[night] < gen["min_session_files"] and not small:
            continue
        s = Session(target=t, object=name, night=night, files=sorted(fs), small=small)
        s.out = s.base = out_base / name / night
        every.append(s)
    return every


def _chosen_sessions(t: Path, every: list[Session], mine: list[Session], chosen) -> list[Session]:
    """Narrow a target's sessions to the nights --only named for it (None: no narrowing)."""
    if chosen is None:
        return mine
    gone = sorted(chosen - {s.night for s in every})
    if gone:
        raise ValueError(f"--only: {zips.name_of(t)} has no night " + ", ".join(gone)
                         + (f" (its nights: {', '.join(s.night for s in every)})" if every else ""))
    return [s for s in mine if s.night in chosen]


def _missing_nights(only_nights: list[str], found: list[tuple[str, list[str]]], most: int = 4, near: int = 5) -> str | None:
    """What to say about nights asked for (--night) that no target has: which, and the nights nearest to the
    first of them, target by target (at most `most` targets, `near` nights each). None when all are there."""
    have = {n for _, nights in found for n in nights}
    gone = [n for n in only_nights if n not in have]
    found = [(name, nights) for name, nights in found if nights]
    if not gone or not found:
        return None

    def away(night: str) -> int:
        try:
            return abs((dt.date.fromisoformat(night) - dt.date.fromisoformat(gone[0])).days)
        except ValueError:                                   # not a date
            return 0
    found.sort(key=lambda f: min(map(away, f[1])))
    parts = []
    for name, nights in found[:most]:
        close = sorted(sorted(nights, key=away)[:near])
        more = len(nights) - len(close)
        parts.append(f"{name} has {', '.join(close)}" + (f" and {more} more" if more else ""))
    if len(found) > most:
        parts.append(f"and {len(found) - most} other targets")
    return (f"no night {', '.join(gone)}: {'; '.join(parts)} "
            "(a night is named by the date of its evening, also after midnight)")


def _fix_output(sessions: list[Session], combined: list[Combined], out_override, gen: dict) -> None:
    """Point the one session (and its target's combined image) at the --out folder."""
    if len(sessions) != 1:
        raise ValueError("--out can only be used with a single night (add --night YYYY-MM-DD)")
    for c in combined:
        c.sessions = [sessions[0] if x.night == sessions[0].night else x for x in c.sessions]
    sessions[0].out = sessions[0].base = Path(out_override)
    sessions[0].fixed_out = True
    for c in combined:
        c.out = c.base = Path(out_override) / gen["combined_dirname"]
        c.fixed_out = True


def resolve_sessions(root: Path, settings: dict, cache, out_override: Path | None = None,
                     only_targets: list[Path] | None = None, only_nights: list[str] | None = None,
                     progress=None, warn=None, only: list[str] | None = None, general_of=None
                     ) -> tuple[Path, list[Session], list[Combined]]:
    """Return (library folder, sessions (one per target and night), combined units (one per target)).

    only: --only ids (astrocore.choose): "Target" for every night of a target, "Target/YYYY-MM-DD"
    for one night. Exactly what's named is processed, and a target with some of its nights named
    is combined from those nights alone (Combined.chosen). An id that matches nothing is a
    ValueError. A night in only_nights that no target has is said through warn, with the nights there are.
    general_of(target): the general settings that one target's photos are sorted into nights with, where they differ
    from the run's (None: they don't)."""
    from .choose import parse_only
    gen = settings["general"]
    lib = library_root(root, gen)
    picked = parse_only(only)
    targets = _unique_targets(_pick_targets(root, gen, only_targets, picked), warn)
    out_base = lib / gen["output_dirname"]
    sessions, combined, found = [], [], []
    for t in targets:
        every = _target_sessions(t, (general_of(t) if general_of else None) or gen, out_base, cache, progress,
                                 settings.get("inventory", {}).get("folder_hints", True))
        name = zips.name_of(t)
        found.append((name, [s.night for s in every]))
        chosen = picked.get(name.lower()) if picked is not None else None
        mine = _chosen_sessions(t, every, [s for s in every if not only_nights or s.night in only_nights], chosen)
        sessions += mine
        if mine:
            # the combined image uses every night of the target that has stacks (--night only limits
            # which nights are (re)processed); with some nights picked by --only, those nights alone
            cb = out_base / name / gen["combined_dirname"]
            combined.append(Combined(target=t, object=name, sessions=mine if chosen is not None else every,
                                     out=cb, base=cb, chosen=chosen is not None))
    if only_nights and warn and (said := _missing_nights(only_nights, found)):
        warn(said)
    if out_override:
        _fix_output(sessions, combined, out_override, gen)
    return lib, sessions, combined


def write_session_info(s, tool: str, version: str, reused: dict | None = None,
                       stages: list[str] | None = None, gear: dict | None = None,
                       target_altitude: dict | None = None, settings: dict | None = None) -> None:
    """session.json of a run folder. gear: the gear check (setup, how it was matched, expected and
    measured image scale, what disagreed, whether it was confirmed); target_altitude: how high the target
    stood, per light group (astrocore.targetheight; the key's name keeps it out of bug reports); settings: what the
    pictures are finished with (refinish.recorded). All three are kept on later writes."""
    s.out.mkdir(parents=True, exist_ok=True)
    prev = {}
    if (s.out / "session.json").exists():
        try:
            prev = json.loads((s.out / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    from . import __version__ as core_version
    info = {**s.as_dict(), "tool": tool, "version": version, "astrocore": core_version,     # (#1248)
            "updated": dt.datetime.now().isoformat(timespec="seconds"),
            "reused": {**prev.get("reused", {}), **(reused or {})},
            "stages_run": sorted(set(prev.get("stages_run", [])) | set(stages or []))}
    if gear is not None or prev.get("gear") is not None:
        info["gear"] = gear if gear is not None else prev["gear"]
    if target_altitude or prev.get("target_altitude"):
        info["target_altitude"] = target_altitude or prev["target_altitude"]
    if settings or prev.get("settings"):
        info["settings"] = settings or prev["settings"]
    from .events import write_json
    write_json(s.out / "session.json", info)


# --------------------------------------------------------------------------- run folders (archival)

STAGE_MARKERS = {"inventory": "manifest.csv", "calibrate": "calibration/calibration.json",
                 "stack": "stacks/stacks.csv", "integrate": "integrate.json", "finish": "finish.json"}


def run_folders(base: Path) -> list[Path]:
    """The session's run folders, oldest first: the plain base folder (results from before every run
    was stamped, or a folder named with --out) and its stamped runs."""
    found = []
    if base.is_dir():
        found.append(base)
    if base.parent.is_dir():
        pat = re.compile(re.escape(base.name) + r"_processed-(\d{8}-\d{4})(?:-(\d+))?_v")

        def order(p: Path):
            m = pat.match(p.name)
            return (m[1], int(m[2] or 1)) if m else ("", 0)
        found += sorted((p for p in base.parent.iterdir()
                         if p.is_dir() and pat.match(p.name)), key=order)
    return found


def has_outputs(folder: Path, stage: str, markers: dict | None = None) -> bool:
    """Whether a run folder has a stage's results: its marker file exists (one of them, when a
    stage has several). `markers`: a tool's own {stage: file or (files...)}, default deepskyproc's."""
    m = (markers or STAGE_MARKERS)[stage]
    return any(layout.at(folder, x).exists() for x in ((m,) if isinstance(m, str) else m))


def stamped_folder(base: Path, version: str, now: dt.datetime | None = None) -> Path:
    """A new run folder next to `base`: <base>_processed-YYYYMMDD-HHMM_v<version> (-2, -3 ... when one of
    that minute exists)."""
    stamp = (now or dt.datetime.now()).strftime("%Y%m%d-%H%M")
    new = base.parent / f"{base.name}_processed-{stamp}_v{version}"
    k = 2
    while new.exists():
        new = base.parent / f"{base.name}_processed-{stamp}-{k}_v{version}"
        k += 1
    return new


def plan_run_folder(base: Path, stages: list[str], version: str, overwrite: bool = False,
                    now: dt.datetime | None = None, stamp_first: bool = True,
                    outputs=None, later: list[str] | tuple = ()) -> tuple[Path, Path | None]:
    """Where this run writes, and which earlier run folder supplies earlier stages.

    Every run writes to its own folder stamped with the processing date and time and the tool
    version, <base>_processed-YYYYMMDD-HHMM_v<version>, the first one too, so earlier results are
    never overwritten and each folder says when and with what it was made. A run that only adds
    missing stages (e.g. resuming after --review) continues in the newest folder, unless that one has
    results of a `later` stage, which were made from something else. `overwrite`
    writes into the newest folder instead. `stamp_first=False` (a folder named with --out): the
    first run writes to `base` itself. `outputs(folder, stage)` says whether a folder has a stage's
    results (default: this module's stage markers).
    """
    has = outputs or has_outputs
    folders = run_folders(base)
    latest = folders[-1] if folders else None
    if latest is None:
        return (stamped_folder(base, version, now) if stamp_first else base), None
    if overwrite:
        return latest, (latest if latest != base else None)
    if not any(has(latest, st) for st in (*stages, *later)):
        return latest, None
    return stamped_folder(base, version, now), latest


INVENTORY_FILES = ("manifest.csv", "summary.json", "calibration_plan.csv", "calibration_sets.json", "gear.json")


def _same_file(src: Path, dst: Path) -> bool:
    """True when both paths name one file: a rerun with --overwrite reuses its own folder, and
    copying a file onto itself raises SameFileError."""
    return dst.exists() and os.path.samefile(src, dst)


def reuse_earlier_stages(out: Path, source: Path, stages: list[str], all_stages: list[str],
                         files=INVENTORY_FILES, has_inventory=None, resolvers=None) -> dict:
    """Bring in what earlier stages produced, without repeating them.

    Small records (manifest, plan, summary) are copied so each run folder
    documents what it used, and hand edits carry over; the large calibration
    masters and stacks are referenced by path.

    A tool's own stages (eclipseproc's): `files`, the inventory's records copied; has_inventory(folder),
    whether a folder has them; `resolvers`, (stage, key, resolve(folder)) for what later stages made.
    """
    has_inventory = has_inventory or (lambda folder: has_outputs(folder, "inventory"))
    resolvers = resolvers or (("calibrate", "calibration", resolve_calibration), ("stack", "stacks", resolve_stacks))
    out.mkdir(parents=True, exist_ok=True)
    first = all_stages.index(stages[0])
    earlier = all_stages[:first]
    reused = {}
    if "inventory" in earlier and has_inventory(source):
        for name in files:
            src, dst = layout.at(source, name), layout.to(out, name)
            if src.exists() and not _same_file(src, dst):
                shutil.copy2(src, dst)
        reused["inventory"] = str(source)
    for stage, key, resolve in resolvers:
        if stage in earlier:
            found = resolve(source)
            if found is not None:
                reused[key] = str(found)
    return reused


def reuse_note(out: Path, source: Path) -> str:
    """The log line for reused earlier stages: a new run folder, or (--overwrite) the same one again.

    `out` and `source` are plan_run_folder's two answers; with --overwrite they are the same folder.
    """
    if out == source:
        return f"continuing in {out}; reusing its earlier stages"
    return f"new run folder; reusing earlier stages from {source}"

def _resolve(folder: Path, sub: str, marker: str, key: str) -> Path | None:
    own = folder / sub if sub == "stacks" else layout.at(folder, sub)
    if layout.at(own, marker).exists():
        return own
    info = folder / "session.json"
    if info.exists():
        try:
            ref = json.loads(info.read_text(encoding="utf-8")).get("reused", {}).get(key)
            if ref and layout.at(ref, marker).exists():
                return Path(ref)
        except (OSError, ValueError):
            pass
    return None


def resolve_output(folder: Path, sub: str, marker: str, key: str) -> Path | None:
    """A stage's results folder for a run folder: its own `sub`, or the earlier run it reused
    (session.json's `key`). Public name of _resolve, for the tools' own stages."""
    return _resolve(folder, sub, marker, key)


def resolve_calibration(folder: Path) -> Path | None:
    """The calibration folder this run folder uses (its own, or a reused one)."""
    return _resolve(folder, "calibration", "calibration.json", "calibration")


def resolve_stacks(folder: Path) -> Path | None:
    """The stacks folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "stacks", "stacks.csv", "stacks")


def resolve_integrated(folder: Path) -> Path | None:
    """The integration a combined run folder uses (its own, or the one a finish-only re-run refers to)."""
    if layout.at(folder, "integrate.json").exists():
        return folder
    info = folder / "session.json"
    if info.exists():
        try:
            ref = json.loads(info.read_text(encoding="utf-8")).get("reused", {}).get("integrate")
            if ref and layout.at(ref, "integrate.json").exists():
                return Path(ref)
        except (OSError, ValueError):
            pass
    return None


def newest_integrated(base: Path, nights: list[str] | None = None) -> Path | None:
    """A target's newest integration (in the combined folder or one of its re-runs). With `nights`,
    the newest one made from exactly those nights (an integration that doesn't list its nights
    counts as made from all of them)."""
    for folder in reversed(run_folders(base)):
        it = resolve_integrated(folder)
        if it is None:
            continue
        if nights is not None:
            try:
                made = json.loads(layout.at(it, "integrate.json").read_text(encoding="utf-8")).get("nights")
            except (OSError, ValueError, AttributeError):
                made = None
            if made is not None and sorted(made) != sorted(nights):
                continue
        return it
    return None


def night_has(folder: Path, stage: str) -> bool:
    """Whether a night's run folder has (or reuses) the results of a stage."""
    if stage == "inventory":
        return has_outputs(folder, "inventory")
    if stage == "calibrate":
        return resolve_calibration(folder) is not None
    if stage == "stack":
        return resolve_stacks(folder) is not None
    return has_outputs(folder, stage)


def newest_stacks(base: Path) -> Path | None:
    """Stacks of a night: from its newest run folder that has (or reuses) them."""
    for folder in reversed(run_folders(base)):
        st = resolve_stacks(folder)
        if st is not None:
            return st
    return None

"""The shared gear file: the cameras, optics, accessories and mounts you own, named setups built
from them, and which setup each capture used.

One file serves every tool: astro_gear.json in the tools folder (next to astrocore), or the file
named by the ASTRO_GEAR environment variable. AstroProc's Gear tab edits it; tools only read it.

    gear = load()                          # {} parts when there is no file yet
    for s in setups(gear): print(s.describe())
    m = match(gear, "Canon EOS 4000D", exif_focal_mm=None, folder=r"D:\\Astrophotography\\M 42\\2026-01-05")
    if m and m.setup: m.setup.focal_mm, m.setup.pixel_um, m.how   # m.candidates when m.by_scale

Matching a capture (match): a folder override (the capture folder or one above it), else a lens
setup for this camera whose focal length agrees with the EXIF focal length (5 %, or inside a
zoom's range), else a telescope setup whose focal length agrees with it (5 %, with or without
its accessories: the FOCALLEN a capture program such as NINA, ASIAIR or SharpCap writes in a FITS
header is the telescope's), else, for frames with no focal length (a telescope on a T-ring), the
camera's locked setup, else its only telescope setup. A focal length that fits none of the
camera's setups matches nothing, even with a locked setup: it may be a lens's. A camera with two or more telescope setups
and none of them locked (a Mak with and without a reducer) gives a Match with no setup yet and
the camera's telescope setups as its candidates (how = BY_SCALE): the tool measures its image
scale and pick_by_scale chooses among them. Nothing found -> None, and the
tool uses EXIF and its own settings.

pick_by_scale(candidates, measured): the candidate whose image scale is nearest the measured one,
within PICK_TOLERANCE (35 %). When it is not clearly nearer than the next one (by PICK_MARGIN,
10 %) it is still taken, as a tie (ScalePick.tied; the first listed when the scales are equal),
and the log and the record say so. None within PICK_TOLERANCE chooses nothing, with the runner-up
and every candidate's scale for the message. When the scale can't be measured at all, first_listed
takes the first of the camera's setups, in the Gear tab's order.

Retired gear ("retired": true on a setup, camera, telescope or lens, accessory, filter or mount) stays
in the file, so old results still name it, but is left out of the pick lists and of automatic
matching: setups(gear) skips a setup that is retired or uses a retired camera or optic (pass
retired=True for every setup), and match() never picks one, except through a folder assigned to it.
resolve() by name still finds it, so a tool's --gear-setup NAME can use it.

Filters are a part of their own ("filters"). A setup lists the ones always in the light path
("filters": a solar film, a continuum filter, an IR-pass, ND plus polariser) and, for a camera
behind a filter wheel, the ones you choose between ("wheel"). The setup works out what the light
is (setup.light: "white-light", "h-alpha", "ca-k", "ir-pass", ...), how much gets through
(setup.transmission) and whether a solar filter is in front (setup.solar_filter), so a tool takes
its processing path from the setup. setup.with_wheel_filter(text) picks the wheel filter a frame's
FILTER header names.

The built-in list of popular gear (database(), find()) is data/gear_db.json; every entry names the
spec page its numbers came from.

This module uses the standard library only, so AstroProc can load it straight from the file.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

FILE_NAME = "astro_gear.json"
VERSION = 1
PARTS = ("cameras", "optics", "accessories", "filters", "mounts")
OPTIC_KINDS = ("telescope", "lens")
ACCESSORY_KINDS = ("reducer", "barlow", "teleconverter", "flattener", "corrector", "diagonal", "adc",
                   "filter_wheel", "extension", "other")
# What a filter does to the light. The first group is for the Sun (a solar filter or the narrow
# line a solar telescope isolates), the rest for the Moon, planets and deep sky.
FILTER_KINDS = ("white-light", "continuum", "h-alpha", "ca-k", "nd", "polarizer", "ir-pass", "uv-pass",
                "uv-ir-cut", "colour", "narrowband", "light-pollution", "other")
SOLAR_FILTER_KINDS = ("white-light", "h-alpha", "ca-k")   # these make looking at the Sun possible
FILTER_MEDIA = ("film", "glass", "herschel wedge", "etalon", "interference", "other")
COLOUR_BANDS = ("L", "R", "G", "B")
KIND_CENTRE_NM = {"h-alpha": 656.28, "ca-k": 393.37}      # used when a filter gives no centre
MOUNT_KINDS = ("equatorial", "tracker", "altaz", "fixed")
FOCAL_TOLERANCE = 0.05
DB_PATH = Path(__file__).resolve().parent / "data" / "gear_db.json"


# --------------------------------------------------------------------------- the file

def default_path() -> Path:
    """ASTRO_GEAR if set, else <tools folder>/astro_gear.json (the folder holding astrocore)."""
    env = os.environ.get("ASTRO_GEAR")
    if env:
        return Path(env)
    # <tools>/astrocore/astrocore/gear.py
    return Path(__file__).resolve().parents[2] / FILE_NAME


def empty() -> dict:
    return {"version": VERSION, "cameras": [], "optics": [], "accessories": [], "filters": [],
            "mounts": [], "setups": [], "folders": {}}


def load(path: str | Path | None = None) -> dict:
    """The gear file, normalised (missing parts added). No file -> empty(). A file that cannot be
    read raises ValueError with the reason."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return empty()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{p}: not a gear file")
    return normalise(data)


def _is_locked(s: dict) -> bool:
    """A setup locked to its camera: "locked", or "default" in an older gear file."""
    return bool(s["locked"] if "locked" in s else s.get("default"))


def is_retired(gear: dict, setup: str | dict) -> bool:
    """A setup that is retired itself, or uses a retired camera or telescope/lens."""
    s = _by_name(gear, "setups", setup) if isinstance(setup, str) else setup
    if not s:
        return False
    if s.get("retired"):
        return True
    return any((_by_name(gear, part, s.get(key)) or {}).get("retired")
               for part, key in (("cameras", "camera"), ("optics", "optic")))


def _named(items) -> list[dict]:
    """Copies of the entries that are dicts with a name, the name trimmed."""
    out = [dict(x) for x in (items or []) if isinstance(x, dict) and str(x.get("name", "")).strip()]
    for x in out:
        x["name"] = str(x["name"]).strip()
    return out


def _tidy_flags(g: dict) -> None:
    """The old "default" key on a setup (astrocore < 0.35) becomes "locked", and a "locked" or "retired"
    that is off is left out."""
    for x in g["setups"]:                      # the old "default" key (astrocore < 0.35) becomes "locked"
        if "default" in x:
            if _is_locked(x):
                x["locked"] = True
            x.pop("default")
        if "locked" in x and not x["locked"]:
            x.pop("locked")
    for k in PARTS + ("setups",):
        for x in g[k]:
            if "retired" in x and x["retired"] is False:
                x.pop("retired")


def normalise(data: dict) -> dict:
    g = empty()
    for k in PARTS + ("setups",):
        g[k] = _named(data.get(k))
    _tidy_flags(g)
    g["folders"] = {str(k): str(v) for k, v in (data.get("folders") or {}).items() if str(v).strip()}
    for k, v in data.items():
        if k not in g:
            g[k] = v
    g["version"] = VERSION
    return g

BACKUPS = 5          # copies of the file kept in _backup beside it, the newest (#29)


def _back_up(p: Path, keep: int = BACKUPS) -> Path | None:
    """Before a save: the file as it was, copied into the _backup folder beside it with the time in its name, so a
    bad edit can be undone by hand; only the newest `keep` copies stay (#29). None when there was no file yet, it
    is the same as the newest copy, or the copy couldn't be made (the save goes on: it never depends on this).
    The same in gear.py and site.py, which AstroProc loads on their own, standard library only."""
    import datetime as _dt
    if not p.is_file():
        return None
    folder = p.parent / "_backup"
    pattern = f"{p.stem}-*{p.suffix}"
    try:
        old = p.read_bytes()
        copies = sorted(folder.glob(pattern))
        if copies and copies[-1].read_bytes() == old:
            return None
        folder.mkdir(exist_ok=True)
        dest = folder / f"{p.stem}-{_dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')}{p.suffix}"
        dest.write_bytes(old)
        for gone in sorted(folder.glob(pattern))[:-keep]:
            gone.unlink()
    except OSError:
        return None
    return dest


def save(gear: dict, path: str | Path | None = None) -> Path:
    """Check and write the gear file (atomically). Raises ValueError listing the problems."""
    g = normalise(gear)
    problems = validate(g)
    if problems:
        raise ValueError("; ".join(problems))
    p = Path(path) if path else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".astro_gear_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(g, f, indent=2, ensure_ascii=False)
            f.write("\n")
        _back_up(p)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _pos(x) -> bool:
    v = _num(x)
    return v is not None and v > 0


def _name_problems(g: dict) -> list[str]:
    out: list[str] = []
    for part in PARTS + ("setups",):
        names = [x.get("name", "") for x in g.get(part, [])]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            out.append(f"{part}: the name{'s' if len(dup) > 1 else ''} {', '.join(dup)} "
                       f"{'are' if len(dup) > 1 else 'is'} used twice")
    for part in PARTS + ("setups",):
        for x in g.get(part, []):
            if "retired" in x and not isinstance(x["retired"], bool):
                out.append(f"{part} {x.get('name')}: retired must be true or false")
    return out


def _camera_problems(c: dict) -> list[str]:
    out: list[str] = []
    if camera_pixel_um(c) is None:
        out.append(f"camera {c['name']}: needs a pixel size (or sensor size and pixel count)")
    if camera_sensor_mm(c) is None:
        out.append(f"camera {c['name']}: needs a sensor size (or pixel size and pixel count)")
    return out


def _optic_problems(o: dict) -> list[str]:
    out: list[str] = []
    if o.get("kind", "telescope") not in OPTIC_KINDS:
        out.append(f"optic {o['name']}: kind must be telescope or lens")
    if not _pos(o.get("focal_mm")):
        out.append(f"optic {o['name']}: needs a focal length")
    lo, hi = _num(o.get("focal_min_mm")), _num(o.get("focal_max_mm"))
    if (lo or hi) and not (lo and hi and 0 < lo < hi):
        out.append(f"optic {o['name']}: a zoom range needs shortest < longest focal length")
    return out


def _accessory_problems(a: dict) -> list[str]:
    out: list[str] = []
    if not _pos(a.get("factor", 1.0)):
        out.append(f"accessory {a['name']}: the focal-length factor must be above 0")
    if a.get("backfocus_mm") is not None and not _pos(a["backfocus_mm"]):
        out.append(f"accessory {a['name']}: backfocus_mm (camera-side spacing, mm) must be above 0")
    return out


def _part_problems(g: dict) -> list[str]:
    out: list[str] = []
    for c in g.get("cameras", []):
        out.extend(_camera_problems(c))
    for o in g.get("optics", []):
        out.extend(_optic_problems(o))
    for a in g.get("accessories", []):
        out.extend(_accessory_problems(a))
    for f in g.get("filters", []):
        out.extend(check_filter(f))
    for m in g.get("mounts", []):
        if m.get("kind", "equatorial") not in MOUNT_KINDS:
            out.append(f"mount {m['name']}: kind must be one of {', '.join(MOUNT_KINDS)}")
    return out


def _missing_parts(s: dict, have: dict[str, set], n: str) -> list[str]:
    """Parts a setup names that are not in the file's own part lists."""
    out: list[str] = []
    if s.get("camera") not in have["cameras"]:
        out.append(f"setup {n}: camera {s.get('camera')!r} is not in your cameras")
    if s.get("optic") not in have["optics"]:
        out.append(f"setup {n}: optic {s.get('optic')!r} is not in your optics")
    for a in s.get("accessories") or []:
        if a not in have["accessories"]:
            out.append(f"setup {n}: accessory {a!r} is not in your accessories")
    for key, what in (("filters", "filters"), ("wheel", "filter wheel")):
        for f in s.get(key) or []:
            if f not in have["filters"]:
                out.append(f"setup {n}: {what} entry {f!r} is not in your filters")
    return out


def _setup_problems(s: dict, have: dict[str, set]) -> list[str]:
    n = s["name"]
    out = _missing_parts(s, have, n)
    both = sorted(set(s.get("filters") or []) & set(s.get("wheel") or []))
    if both:
        out.append(f"setup {n}: {', '.join(both)} cannot be both always in the light path and on the wheel")
    if s.get("mount") and s["mount"] not in have["mounts"]:
        out.append(f"setup {n}: mount {s['mount']!r} is not in your mounts")
    if s.get("focal_mm") is not None and not _pos(s.get("focal_mm")):
        out.append(f"setup {n}: the focal length must be above 0")
    return out


def _link_problems(g: dict) -> list[str]:
    out: list[str] = []
    setups_ = {s["name"] for s in g.get("setups", [])}
    for folder, sname in (g.get("folders") or {}).items():
        if sname not in setups_:
            out.append(f"folder {folder}: setup {sname!r} does not exist")
    locked: dict[str, list[str]] = {}
    for s in g.get("setups", []):
        if _is_locked(s):
            locked.setdefault(s.get("camera", ""), []).append(s["name"])
    for cam, names in locked.items():
        if len(names) > 1:
            out.append(f"camera {cam}: only one setup can be locked ({', '.join(names)})")
    return out


def validate(gear: dict) -> list[str]:
    """Problems that would make the file useless (empty list = fine)."""
    g = gear
    out = _name_problems(g) + _part_problems(g)
    have = {part: {x["name"] for x in g.get(part, [])}
            for part in ("cameras", "optics", "accessories", "filters", "mounts")}
    for s in g.get("setups", []):
        out.extend(_setup_problems(s, have))
    return out + _link_problems(g)


# --------------------------------------------------------------------------- checking a hand-edited file (#228)

# What each field of an entry holds: the Gear tab's fields, an older file's "default", and what an entry copied
# from the built-in list brings with it (brand, model, where its numbers came from).
_COMMON = {"name": "text", "note": "text", "retired": "bool", "brand": "text", "model": "text", "source": "text",
           "from_database": "bool",
           "verified": "bool"}
FIELD_TYPES = {
    "cameras": {"kind": "text", "exif": "texts", "sensor_mm": "pair", "pixels": "pair", "pixel_um": "number",
                "colour": "bool", "chip": "text", "cooled": "bool"},
    "optics": {"kind": "text", "focal_mm": "number", "aperture_mm": "number", "f_number": "number",
               "f_ratio": "number", "focal_min_mm": "number", "focal_max_mm": "number", "design": "text"},
    "accessories": {"kind": "text", "factor": "number", "mirrors": "bool", "backfocus_mm": "number", "for": "text"},
    "filters": {"kind": "text", "medium": "text", "band": "text", "centre_nm": "number", "bandwidth_nm": "number",
                "range_nm": "range", "od": "number", "transmission": "number", "position": "text", "fits": "texts",
                "size": "text", "curve": "text", "bands_nm": "bands"},
    "mounts": {"kind": "text", "tracking": "bool", "payload_kg": "number"},
    "setups": {"camera": "text", "optic": "text", "accessories": "texts", "filters": "texts", "wheel": "texts",
               "mount": "text", "focal_mm": "number", "locked": "bool", "default": "bool", "mirrored": "bool"},
}
_TYPE_WORDS = {"text": "text", "bool": "true or false", "number": "a number", "texts": "a list of names",
               "pair": "two numbers, [width, height]", "range": "[shortest, longest] in nm",
               "bands": "a list of bands, each [centre, width] or [centre, width, peak] in nm"}
TOP_KEYS = ("version",) + PARTS + ("setups", "folders")


def _is_number(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


_TYPE_CHECKS = {
    "text": lambda v: isinstance(v, str),
    "bool": lambda v: isinstance(v, bool),
    "number": _is_number,
    "texts": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
}


def _fits_pair(value, kind: str) -> bool:
    """Two numbers; a range's second may be null (no upper end)."""
    if not isinstance(value, list) or len(value) != 2:
        return False
    last = (None,) if kind == "range" else ()
    return all(_fits_type(x, "number") and x is not None for x in value[:1]) and \
        (value[1] in last or _fits_type(value[1], "number"))


def _fits_type(value, kind: str) -> bool:
    if value is None:
        return kind not in ("bool", "texts")       # an empty number, text or pair is the same as leaving it out
    if kind in ("pair", "range"):
        return _fits_pair(value, kind)
    if kind == "bands":
        return isinstance(value, list) and all(isinstance(b, list) and len(b) in (2, 3) and all(_is_number(x) and x > 0 for x in b)
                                               for b in value)
    check = _TYPE_CHECKS.get(kind)
    return check(value) if check else True


def _shown(value) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def entry_place(part: str, i: int, entry) -> str:
    """Where an entry is in the file, for a person: 'cameras, entry 2 (ASI 533MC Pro)'."""
    name = entry.get("name") if isinstance(entry, dict) else None
    return f"{part}, entry {i + 1}" + (f" ({str(name).strip()})" if isinstance(name, str) and name.strip() else "")


def file_problems(data) -> dict:
    """A gear file as read from disk (before load() tidies it), checked field by field: {"errors": [...],
    "unknown": [...]}, each a sentence that says where in the file. Errors are a wrong type, an entry that
    load() would drop, and the problems validate() finds (impossible values, names that aren't there);
    unknown are keys the tools don't use, which are kept but do nothing (a typing mistake, most often)."""
    errors: list[str] = []
    unknown: list[str] = []
    if not isinstance(data, dict):
        return {"errors": ["the file holds " + type(data).__name__ + ", not a gear file's {...}"], "unknown": []}
    _file_top(data, errors, unknown)
    for part in PARTS + ("setups",):
        _file_part(part, data.get(part), errors, unknown)
    _file_folders(data.get("folders"), errors)
    if not errors:          # the values themselves, once every field has the right type
        try:
            errors.extend(validate(normalise(data)))
        except Exception as e:  # noqa: BLE001 - a check that can't finish says so instead of failing
            errors.append(f"couldn't check every value: {e}")
    return {"errors": errors, "unknown": unknown}


def _file_top(data: dict, errors: list[str], unknown: list[str]) -> None:
    """The file's top level: keys that aren't a part of a gear file, and a version that isn't a whole number."""
    for k in data:
        if k not in TOP_KEYS and not str(k).startswith("_"):
            unknown.append(f"top level: {k!r} is not a part of the gear file (not used)")
    if "version" in data and not (isinstance(data["version"], int) and not isinstance(data["version"], bool)):
        errors.append(f"top level: version is {_shown(data['version'])}, not a whole number")


def _file_part(part: str, items, errors: list[str], unknown: list[str]) -> None:
    """One part's list (cameras, telescopes, ..., setups): each entry, its name and its fields."""
    if items is None:
        return
    if not isinstance(items, list):
        errors.append(f"{part}: should be a list [...] of entries, not {_shown(items)} (left out)")
        return
    types = {**_COMMON, **FIELD_TYPES[part]}
    for i, x in enumerate(items):
        where = entry_place(part, i, x)
        if not isinstance(x, dict):
            errors.append(f"{where}: is {_shown(x)}, not an entry {{...}} (left out)")
            continue
        if not isinstance(x.get("name"), str) or not x["name"].strip():
            errors.append(f"{where}: has no name, so it is left out")
        _file_fields(part, where, x, types, errors, unknown)


def _file_fields(part: str, where: str, x: dict, types: dict, errors: list[str], unknown: list[str]) -> None:
    """One entry's fields: those the tools don't use, and those of the wrong type."""
    for k, v in x.items():
        if k == "name" or str(k).startswith("_"):
            continue
        if k not in types:
            kind = "accessory" if part == "accessories" else part[:-1]
            article = "an" if kind[0] in "aeiou" else "a"
            unknown.append(f"{where}: {k!r} is not {article} {kind} field (not used)")
        elif not _fits_type(v, types[k]):
            errors.append(f"{where}: {k} is {_shown(v)}, should be {_TYPE_WORDS[types[k]]}")


def _file_folders(folders, errors: list[str]) -> None:
    """The folders part: a {"folder": "setup name"} mapping."""
    if folders is None:
        return
    if not isinstance(folders, dict):
        errors.append(f"folders: should be {{\"folder\": \"setup name\", ...}}, not {_shown(folders)}")
        return
    for k, v in folders.items():
        if not isinstance(v, str):
            errors.append(f"folders, {k}: the setup is {_shown(v)}, should be a setup's name")


def read_problems(path: str | Path | None = None) -> dict:
    """file_problems() of the gear file on disk; both lists empty when there is no file. A file that can't
    be parsed raises ValueError, as load() does."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return {"errors": [], "unknown": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    return file_problems(data)

# --------------------------------------------------------------------------- parts

def camera_pixel_um(c: dict) -> float | None:
    p = _num(c.get("pixel_um"))
    if p and p > 0:
        return p
    s, px = c.get("sensor_mm"), c.get("pixels")
    if s and px and _pos(s[0]) and _pos(px[0]):
        return round(float(s[0]) * 1000 / float(px[0]), 3)
    return None


def camera_sensor_mm(c: dict) -> tuple[float, float] | None:
    s = c.get("sensor_mm")
    if s and len(s) == 2 and _pos(s[0]) and _pos(s[1]):
        return float(s[0]), float(s[1])
    px, p = c.get("pixels"), _num(c.get("pixel_um"))
    if px and len(px) == 2 and p and _pos(px[0]) and _pos(px[1]):
        return round(px[0] * p / 1000, 2), round(px[1] * p / 1000, 2)
    return None


def _by_name(gear: dict, part: str, name: str | None) -> dict | None:
    if not name:
        return None
    for x in gear.get(part, []):
        if x["name"] == name:
            return x
    return None


def norm_model(name: str) -> str:
    """Model names compare case-blind, with spacing, a "Pro" suffix and a "ZWO "/"QHYCCD-" prefix ignored. A smart
    telescope's "Pro" stays: the Seestar S50 Pro has another sensor than the S50 (#1283)."""
    m = " ".join((name or "").lower().replace("_", " ").split())
    m = re.sub(r"^(zwo |qhyccd-|player one )", "", m)
    return m[:-4] if m.endswith(" pro") and not m.startswith(("seestar", "vaonis", "vespera")) else m


def camera_for_model(gear: dict, model: str) -> list[dict]:
    """Your cameras whose name or EXIF/FITS names match this model string."""
    key = norm_model(model)
    if not key:
        return []
    return [c for c in gear.get("cameras", [])
            if key in {norm_model(x) for x in [c["name"], *(c.get("exif") or [])]}]


# --------------------------------------------------------------------------- filters

def _filter_kind_problems(f: dict, n: str) -> list[str]:
    """A filter's kind, medium and colour band, each one of the known words."""
    out = []
    if f.get("kind", "other") not in FILTER_KINDS:
        out.append(f"filter {n}: kind must be one of {', '.join(FILTER_KINDS)}")
    if f.get("medium") is not None and f["medium"] not in FILTER_MEDIA:
        out.append(f"filter {n}: medium must be one of {', '.join(FILTER_MEDIA)}")
    if f.get("band") and f.get("kind") == "colour" and f["band"] not in COLOUR_BANDS:
        out.append(f"filter {n}: a colour filter's band must be one of {', '.join(COLOUR_BANDS)}")
    return out


def _filter_light_problems(f: dict, n: str) -> list[str]:
    """A filter's centre wavelength and bandwidth, each above 0."""
    out = []
    for key in ("centre_nm", "bandwidth_nm"):
        if f.get(key) is not None and not _pos(f[key]):
            out.append(f"filter {n}: {key} must be above 0")
    return out


def _filter_density_problems(f: dict, n: str) -> list[str]:
    """A filter's optical density and transmission, and whether the two agree."""
    out = []
    if f.get("od") is not None and (_num(f["od"]) is None or _num(f["od"]) < 0):
        out.append(f"filter {n}: the optical density (od) must be 0 or more")
    t = _num(f.get("transmission")) if f.get("transmission") is not None else None
    if f.get("transmission") is not None and not (t and 0 < t <= 1):
        out.append(f"filter {n}: transmission is a share above 0 and up to 1 (0.9 = 90 %)")
    if f.get("od") is not None and t and _num(f["od"]) is not None and abs(10 ** -_num(f["od"]) - t) > 0.1 * t:
        out.append(f"filter {n}: od {f['od']} and transmission {f['transmission']} disagree (give one)")
    return out


def _filter_range_problems(f: dict, n: str) -> list[str]:
    """A filter's range_nm: [shortest, longest], longest above shortest or null."""
    r = f.get("range_nm")
    if r is None:
        return []
    pair = isinstance(r, (list, tuple)) and len(r) == 2
    lo = _num(r[0]) if pair else None
    hi = _num(r[1]) if pair and r[1] is not None else None
    if not (lo and lo > 0) or (pair and r[1] is not None and not (hi and hi > lo)):
        return [f"filter {n}: range_nm is [shortest, longest] in nm (longest may be null: passes everything above)"]
    return []


def check_filter(f: dict) -> list[str]:
    """Problems with one filter entry (empty list = fine)."""
    n = f.get("name", "?")
    return (_filter_kind_problems(f, n) + _filter_light_problems(f, n) + _filter_density_problems(f, n)
            + _filter_range_problems(f, n))


def filter_od(f: dict) -> float | None:
    """Optical density: given, else from the transmission. None when neither is known."""
    od = _num(f.get("od"))
    if od is not None and od >= 0:
        return od
    t = _num(f.get("transmission"))
    return -math.log10(t) if t and 0 < t <= 1 else None


def filter_transmission(f: dict) -> float | None:
    """Share of the light passed (1 = all): given, else 10^-od. None when neither is known."""
    t = _num(f.get("transmission"))
    if t and 0 < t <= 1:
        return t
    od = _num(f.get("od"))
    return 10 ** -od if od is not None and od >= 0 else None


def filter_centre_nm(f: dict) -> float | None:
    """Centre wavelength: given, else the line the kind names (H-alpha, Ca-K), else the middle of range_nm."""
    c = _num(f.get("centre_nm"))
    if c and c > 0:
        return c
    if f.get("kind") in KIND_CENTRE_NM:
        return KIND_CENTRE_NM[f["kind"]]
    r = f.get("range_nm")
    if r and len(r) == 2 and _pos(r[0]) and r[1] is not None and _pos(r[1]):
        return (float(r[0]) + float(r[1])) / 2
    return None


def filter_band_nm(f: dict) -> tuple[float, float | None] | None:
    """(shortest, longest) wavelength passed, nm; longest None = everything above. From range_nm, else
    centre_nm +- bandwidth_nm/2; None when the filter gives neither."""
    r = f.get("range_nm")
    if r and len(r) == 2 and _pos(r[0]):
        return float(r[0]), (float(r[1]) if r[1] is not None and _pos(r[1]) else None)
    c, bw = filter_centre_nm(f), _num(f.get("bandwidth_nm"))
    if c and bw and bw > 0:
        return c - bw / 2, c + bw / 2
    return None


def _norm_filter(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", (text or "").lower()).split())


def filter_matches(f: dict, text: str) -> bool:
    """Does a frame's FILTER header (or a folder's name for it) name this filter? It does when the text
    equals the filter's name, one of its `fits` names, or its colour band ("R", "L") compared
    case-blind with spacing and punctuation ignored."""
    key = _norm_filter(text)
    if not key:
        return False
    names = [f.get("name", ""), *(f.get("fits") or [])]
    if f.get("band"):
        names.append(f["band"])
    return key in {_norm_filter(x) for x in names}


# --------------------------------------------------------------------------- setups

@dataclass
class Setup:
    name: str
    camera: dict
    optic: dict
    accessories: list[dict] = field(default_factory=list)
    mount: dict | None = None
    focal_mm: float = 0.0              # effective: optic (or the setup's zoom setting) x accessory factors
    native_focal_mm: float = 0.0       # before accessories
    aperture_mm: float | None = None
    pixel_um: float | None = None
    sensor_mm: tuple[float, float] | None = None
    locked: bool = False               # forced for the camera's frames: the automatic match never overrules it
    retired: bool = False              # kept for old results; left out of setups() and automatic matching
    mirrored: bool = False
    note: str = ""
    zoom: tuple[float, float] | None = None   # a zoom lens not fixed at one focal length in the setup
    filters: list[dict] = field(default_factory=list)   # always in the light path
    wheel: list[dict] = field(default_factory=list)     # on a filter wheel: one is chosen per capture

    def set_native(self, focal: float) -> None:
        """Use this lens focal length (a zoom's EXIF value); accessories still apply."""
        factor = self.focal_mm / self.native_focal_mm if self.native_focal_mm else 1.0
        self.native_focal_mm = focal
        self.focal_mm = focal * factor

    @property
    def camera_name(self) -> str:
        return self.camera.get("name", "")

    @property
    def is_lens(self) -> bool:
        return self.optic.get("kind") == "lens"

    def with_wheel_filter(self, text: str) -> "Setup | None":
        """A copy of this setup with the wheel filter that a frame's FILTER header (or a folder name)
        names put in the light path, or None when no wheel filter matches. Everything the filters
        decide (light, transmission, bandpass) then follows from the copy."""
        hits = [f for f in self.wheel if filter_matches(f, text)]
        if len(hits) != 1:
            return None
        return replace(self, filters=[*self.filters, hits[0]], wheel=[])

    @property
    def adc(self) -> bool:
        """An atmospheric dispersion corrector is in the setup."""
        return any(a.get("kind") == "adc" for a in self.accessories)

    @property
    def solar_filter(self) -> bool:
        """A filter that makes imaging the Sun possible (white-light, H-alpha or Ca-K) is in the path."""
        return any(f.get("kind") in SOLAR_FILTER_KINDS for f in self.filters)

    @property
    def light(self) -> str | None:
        """What the filters in the path let through, as the tools need to know it: "h-alpha", "ca-k",
        "white-light" (a solar filter, with or without a continuum filter), "narrowband", "ir-pass",
        "uv-pass", "colour" or None (no filter, or only ND, polariser, UV/IR-cut, light-pollution)."""
        kinds = [f.get("kind", "other") for f in self.filters]
        for k in ("h-alpha", "ca-k"):
            if k in kinds:
                return k
        if "white-light" in kinds:
            return "white-light"
        for k in ("narrowband", "ir-pass", "uv-pass", "colour"):
            if k in kinds:
                return k
        return None

    @property
    def continuum(self) -> bool:
        """A solar continuum filter (about 540 nm) is in the path."""
        return any(f.get("kind") == "continuum" for f in self.filters)

    @property
    def band(self) -> str | None:
        """The colour band ("L", "R", "G", "B") of the filter in the path, if it has one."""
        for f in self.filters:
            if f.get("band"):
                return str(f["band"])
        return None

    @property
    def transmission(self) -> float | None:
        """Share of the light all filters pass together, from their od or transmission; None when none
        of them says (filters that give no number are left out)."""
        vals = [t for t in (filter_transmission(f) for f in self.filters) if t is not None]
        if not vals:
            return None
        out = 1.0
        for t in vals:
            out *= t
        return out

    @property
    def bandpass_nm(self) -> tuple[float, float | None] | None:
        """(shortest, longest) wavelength let through, nm, where the filters in the path give it: the
        overlap of their bands (longest None = open-ended). None when no filter gives a band."""
        bands = [b for b in (filter_band_nm(f) for f in self.filters) if b]
        if not bands:
            return None
        lo = max(b[0] for b in bands)
        his = [b[1] for b in bands if b[1] is not None]
        hi = min(his) if his else None
        return (lo, hi) if hi is None or hi > lo else None

    @property
    def tracking(self) -> bool | None:
        if not self.mount:
            return None
        if "tracking" in self.mount:
            return bool(self.mount["tracking"])
        return self.mount.get("kind", "equatorial") != "fixed"

    @property
    def f_ratio(self) -> float | None:
        return self.focal_mm / self.aperture_mm if self.aperture_mm else None

    @property
    def scale_arcsec_px(self) -> float | None:
        return 206.265 * self.pixel_um / self.focal_mm if self.pixel_um and self.focal_mm else None

    @property
    def field_deg(self) -> tuple[float, float] | None:
        if not self.sensor_mm or not self.focal_mm:
            return None
        return tuple(math.degrees(2 * math.atan(s / (2 * self.focal_mm))) for s in self.sensor_mm)

    def describe(self) -> str:
        bits = [f"{self.focal_mm:.0f} mm"]
        if self.f_ratio:
            bits.append(f"f/{self.f_ratio:.1f}")
        if self.scale_arcsec_px:
            bits.append(f"{self.scale_arcsec_px:.2f}\"/px")
        f = self.field_deg
        if f:
            bits.append(f"field {f[0]:.2f}° x {f[1]:.2f}°")
        if self.tracking is False:
            bits.append("no tracking")
        if self.filters:
            bits.append("filter " + " + ".join(f.get("name", "?") for f in self.filters))
        if self.wheel:
            bits.append(f"wheel of {len(self.wheel)}")
        return ", ".join(bits)

    def to_dict(self) -> dict:
        f = self.field_deg
        return {"name": self.name, "camera": self.camera_name, "optic": self.optic.get("name"),
                "accessories": [a.get("name") for a in self.accessories],
                "mount": self.mount.get("name") if self.mount else None,
                "focal_mm": round(self.focal_mm, 1), "aperture_mm": self.aperture_mm,
                "f_ratio": round(self.f_ratio, 2) if self.f_ratio else None,
                "pixel_um": self.pixel_um, "sensor_mm": list(self.sensor_mm) if self.sensor_mm else None,
                "scale_arcsec_px": round(self.scale_arcsec_px, 3) if self.scale_arcsec_px else None,
                "field_deg": [round(x, 3) for x in f] if f else None, "tracking": self.tracking,
                "locked": self.locked, "retired": self.retired, "mirrored": self.mirrored,
                "filters": [f.get("name") for f in self.filters], "wheel": [f.get("name") for f in self.wheel],
                "light": self.light, "solar_filter": self.solar_filter, "adc": self.adc,
                "transmission": round(self.transmission, 6) if self.transmission is not None else None}


def resolve(gear: dict, setup: str | dict) -> Setup | None:
    """A named setup (or a setup dict) with its parts looked up and its numbers worked out.
    None when a part is missing."""
    s = _by_name(gear, "setups", setup) if isinstance(setup, str) else setup
    if not s:
        return None
    cam = _by_name(gear, "cameras", s.get("camera"))
    opt = _by_name(gear, "optics", s.get("optic"))
    if not cam or not opt:
        return None
    accs = _parts(gear, "accessories", s.get("accessories"))
    mount = _by_name(gear, "mounts", s.get("mount"))
    native = _num(s.get("focal_mm")) or _num(opt.get("focal_mm")) or 0.0
    factor = _focal_factor(accs)
    ap = _aperture(opt, native)
    flts = _parts(gear, "filters", s.get("filters"))
    wheel = _parts(gear, "filters", s.get("wheel"))
    mirrored = bool(s.get("mirrored")) or any(a.get("mirrors") for a in [*accs, *flts])
    zoom = _zoom_range(s, opt)
    return Setup(name=s["name"], camera=cam, optic=opt, accessories=accs, mount=mount,
                 focal_mm=native * factor, native_focal_mm=native, aperture_mm=ap,
                 pixel_um=camera_pixel_um(cam), sensor_mm=camera_sensor_mm(cam),
                 locked=_is_locked(s), mirrored=mirrored, note=str(s.get("note", "")), zoom=zoom,
                 filters=flts, wheel=wheel, retired=is_retired(gear, s))


def _parts(gear: dict, kind: str, names) -> list[dict]:
    """The named parts of a kind that are in the gear file (names not found are left out)."""
    return [p for p in (_by_name(gear, kind, n) for n in names or []) if p]


def _focal_factor(accs: list[dict]) -> float:
    """What the accessories (Barlows, reducers) multiply the focal length by."""
    factor = 1.0
    for a in accs:
        factor *= _num(a.get("factor", 1.0)) or 1.0
    return factor


def _aperture(opt: dict, native: float):
    """The optic's aperture: as given, else from its f-number and the focal length."""
    ap = _num(opt.get("aperture_mm"))
    if not ap and _pos(opt.get("f_number")) and native:
        ap = native / float(opt["f_number"])
    return ap


def _zoom_range(s: dict, opt: dict):
    """A zoom lens's (shortest, longest) focal length, when the setup doesn't fix one; else None."""
    lo, hi = _num(opt.get("focal_min_mm")), _num(opt.get("focal_max_mm"))
    return (lo, hi) if opt.get("kind") == "lens" and lo and hi and not _num(s.get("focal_mm")) else None


def setups(gear: dict, retired: bool = False) -> list[Setup]:
    """Your setups, worked out, in the Gear tab's order; retired ones only with retired=True."""
    return [r for r in (resolve(gear, s) for s in gear.get("setups", [])) if r and (retired or not r.retired)]


# --------------------------------------------------------------------------- matching captures

# A camera with 2+ telescope setups and none locked: the image scale chooses
BY_SCALE = "camera, setup chosen by the image scale"          # the match, before the scale is measured
LOCKED = "camera locked"                                       # how, for the setup locked to the camera
BY_FOCAL = "telescope focal length"                            # how, for a telescope that fits the focal length
BY_SCALE_DONE = "camera, then the image scale"                 # how, once the scale has chosen
BY_FIRST_LISTED = "camera, then the first setup listed"        # how, when the scale couldn't be measured
PICK_TOLERANCE = 0.35            # the nearest setup's image scale may be this far from the measured one
PICK_MARGIN = 0.10               # ... and must be this much nearer than the next setup's
PERMANENT = ("to settle it for good, assign the folder a setup or lock one of them to the camera "
             "in AstroProc's Gear tab")


@dataclass
class Match:
    setup: Setup | None          # None only when how is BY_SCALE: see candidates
    how: str                     # "folder", "lens focal length", BY_FOCAL, LOCKED, "only setup", BY_SCALE
    candidates: list[Setup] = field(default_factory=list)   # BY_SCALE: the camera's telescope setups

    @property
    def by_scale(self) -> bool:
        """The setup is still to be chosen among the candidates by the measured image scale."""
        return self.setup is None and bool(self.candidates)


def _norm_path(p: str | Path) -> str:
    s = str(p).replace("\\", "/").rstrip("/")
    return s.lower() if os.name == "nt" or re.match(r"^[A-Za-z]:/", s) else s


def folder_setup(gear: dict, folder: str | Path | None) -> str | None:
    """The setup named for this folder or the nearest folder above it."""
    if not folder or not gear.get("folders"):
        return None
    table = {_norm_path(k): v for k, v in gear["folders"].items()}
    cur = _norm_path(folder)
    while cur:
        if cur in table:
            return table[cur]
        if "/" not in cur:
            break
        cur = cur.rsplit("/", 1)[0]
    return None


def _lens_fits(s: Setup, focal: float) -> float | None:
    """How far off the EXIF focal length is from this lens setup's lens (None: it does not fit).
    EXIF reports the lens's own focal length, before the setup's accessories."""
    if s.zoom:
        lo, hi = s.zoom
        return 0.0 if lo * (1 - FOCAL_TOLERANCE) <= focal <= hi * (1 + FOCAL_TOLERANCE) else None
    want = s.native_focal_mm
    if want and abs(focal - want) <= FOCAL_TOLERANCE * want:
        return abs(focal - want) / want
    return None


def scope_fits(s: Setup, focal: float, native: bool = False) -> float | None:
    """How far off a header's focal length is from this telescope setup's (None: it does not fit,
    within FOCAL_TOLERANCE): its effective focal length (with the reducer or Barlow), or with
    native=True the telescope's own. Capture programs write one or the other."""
    want = s.native_focal_mm if native else s.focal_mm
    if not want or want <= 0:
        return None
    off = abs(focal - want) / want
    return off if off <= FOCAL_TOLERANCE else None


def scope_focal_mismatch(s: Setup, focal: float, one: bool = False) -> str | None:
    """The gear checks' complaint about a header focal length (EXIF or FITS) on telescope setup s, for
    one frame or several (None: it fits its effective focal length or the telescope's own)."""
    if scope_fits(s, focal) is not None or scope_fits(s, focal, native=True) is not None:
        return None
    own = (f"{s.focal_mm:.0f} mm" if abs(s.focal_mm - s.native_focal_mm) < 0.5
           else f"{s.focal_mm:.0f} mm, {s.native_focal_mm:.0f} mm without its accessories")
    where = "its header" if one else "their headers"
    return f"a focal length of {focal:g} mm in {where}, but '{s.name}' is a telescope setup of {own}"


def _match_scope_focal(scopes: list[Setup], focal: float) -> Match | None:
    """The telescope setup a header's focal length points to: one whose effective focal length fits
    (the nearest; a locked one first when two fit as well), else one whose telescope alone fits. Two
    or more fitting only by the telescope's own focal length (a telescope with and without its
    reducer) are left to the image scale (BY_SCALE), unless one is locked."""
    eff = sorted(((d, not s.locked, i, s) for i, s in enumerate(scopes)
                  for d in [scope_fits(s, focal)] if d is not None), key=lambda t: t[:3])
    if eff:
        return Match(eff[0][3], BY_FOCAL)
    nat = [s for s in scopes if scope_fits(s, focal, native=True) is not None]
    locked = [s for s in nat if s.locked]
    if locked or len(nat) == 1:
        return Match((locked or nat)[0], BY_FOCAL)
    return Match(None, BY_SCALE, nat) if nat else None


def _match_folder(gear: dict, folder, exif_focal_mm) -> Match | None:
    """The setup the capture's folder names (a zoom lens set to the header's focal length), or None."""
    name = folder_setup(gear, folder)
    r = resolve(gear, name) if name else None
    if not r:
        return None
    if r.zoom and _pos(exif_focal_mm):
        r.set_native(float(exif_focal_mm))
    return Match(r, "folder")


def _match_lens(mine: list[Setup], focal: float) -> Match | None:
    """The lens setup whose focal length fits the header's best (a zoom set to it), or None."""
    fits = sorted(((d, i, s) for i, s in enumerate(mine) if s.is_lens
                   for d in [_lens_fits(s, focal)] if d is not None), key=lambda t: (t[0], t[1]))
    if not fits:
        return None
    s = fits[0][2]
    if s.zoom:
        s.set_native(focal)
    return Match(s, "lens focal length")


def _match_no_focal(scopes: list[Setup]) -> Match | None:
    """With no focal length in the header: the locked telescope setup, the only one, or the image
    scale's choice among several (None: there are none)."""
    for s in scopes:
        if s.locked:
            return Match(s, LOCKED)
    if len(scopes) == 1:
        return Match(scopes[0], "only setup")
    if len(scopes) > 1:
        return Match(None, BY_SCALE, scopes)
    return None


def match(gear: dict, exif_camera: str | None, exif_focal_mm: float | None = None,
          folder: str | Path | None = None) -> Match | None:
    """Which of your setups took this capture (see the module notes), or None."""
    m = _match_folder(gear, folder, exif_focal_mm)
    if m:
        return m
    cams = {c["name"] for c in camera_for_model(gear, exif_camera or "")}
    if not cams:
        return None
    mine = [s for s in setups(gear) if s.camera_name in cams]          # retired setups are not matched
    scopes = [s for s in mine if not s.is_lens]
    focal = _num(exif_focal_mm)
    if focal and focal > 0:
        return _match_lens(mine, focal) or _match_scope_focal(scopes, focal)
    return _match_no_focal(scopes)


# --------------------------------------------------------------------------- choosing by the image scale

def _scale_of(c) -> float | None:
    """A candidate's image scale (arcsec/px): a Setup, or a record with "expected_scale_arcsec_px"."""
    v = c.get("expected_scale_arcsec_px") if isinstance(c, dict) else getattr(c, "scale_arcsec_px", None)
    v = _num(v)
    return v if v and v > 0 else None


def _name_of(c) -> str:
    return str(c.get("setup") or c.get("name") or "") if isinstance(c, dict) else str(getattr(c, "name", ""))


@dataclass
class ScalePick:
    """pick_by_scale's answer. best and runner_up are candidates as given (Setups or records)."""
    measured: float
    best: object | None = None
    runner_up: object | None = None
    best_off: float | None = None        # measured / best's scale - 1
    runner_off: float | None = None
    fits: bool = False                   # best within PICK_TOLERANCE
    clear: bool = False                  # best clearly nearer than the runner-up (or no runner-up)
    ranked: list = field(default_factory=list)   # [(candidate, off)], nearest first; no-scale candidates last

    @property
    def ok(self) -> bool:
        """The nearest is taken: it is within PICK_TOLERANCE, clearly nearer or not (see tied)."""
        return self.best is not None and self.fits

    @property
    def tied(self) -> bool:
        """The nearest is taken but another fits about equally (nearer by less than PICK_MARGIN)."""
        return self.ok and not self.clear

    @property
    def tie_why(self) -> str:
        return "two of them fit about equally"

    @property
    def why(self) -> str:
        """Why nothing was chosen ("" when something was)."""
        if self.ok:
            return ""
        if self.best is None:
            return "none of them has an image scale (a pixel size and focal length) in the gear file"
        return "none of them is within {:.0f}%".format(PICK_TOLERANCE * 100)


def pick_by_scale(candidates, measured: float | None, tolerance: float = PICK_TOLERANCE,
                  margin: float = PICK_MARGIN) -> ScalePick:
    """Among candidates (Setups, or records with "setup" and "expected_scale_arcsec_px"), the one
    whose image scale is nearest the measured one (on a log scale, so 2x coarser and 2x finer are
    as far). Chosen (ok) when it is within `tolerance`; `clear` says whether it is also nearer than
    the next one by `margin` (else it is a tie, `tied`). Equal scales keep the candidates' order."""
    m = _num(measured)
    p = ScalePick(measured=m or 0.0)
    if not m or m <= 0:
        return p
    with_scale = [(i, c, _scale_of(c)) for i, c in enumerate(candidates)]
    scored = sorted(((abs(math.log(m / sc)), i, c, m / sc - 1) for i, c, sc in with_scale if sc),
                    key=lambda t: (round(t[0], 9), t[1]))     # equal distances (to rounding) keep the order
    p.ranked = [(c, off) for _d, _i, c, off in scored] + [(c, None) for _i, c, sc in with_scale if not sc]
    if not scored:
        return p
    d0, _i, p.best, p.best_off = scored[0]
    p.fits = d0 <= math.log(1 + tolerance)
    if len(scored) > 1:
        d1, _j, p.runner_up, p.runner_off = scored[1]
        p.clear = d1 - d0 >= math.log(1 + margin)
    else:
        p.clear = True
    return p


def _off_text(off: float | None) -> str:
    if off is None:
        return "no image scale"
    return f"{abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'}"


def describe_candidates(candidates, pick: ScalePick | None = None) -> str:
    """'Mak' 1.620"/px (3% finer), 'Mak + reducer' 2.310"/px (28% coarser): for the messages."""
    offs = {id(c): off for c, off in (pick.ranked if pick else [])}
    order = [c for c, _ in pick.ranked] if pick and pick.ranked else list(candidates)
    bits = []
    for c in order:
        sc = _scale_of(c)
        txt = f"'{_name_of(c)}' " + (f'{sc:.3f}"/px' if sc else "no image scale")
        if pick and sc:
            off = offs.get(id(c))
            if off is not None:
                txt += " (measured: a match)" if abs(off) < 0.005 else f" (measured {_off_text(off)})"
        bits.append(txt)
    return ", ".join(bits)


def pick_record(pick: ScalePick, how: str | None = None) -> dict:
    """What gear.json (or a capture's "gear") keeps of a pick ("scale_pick")."""
    rec = {"measured_scale_arcsec_px": round(pick.measured, 4) if pick.measured else None,
           "chosen": _name_of(pick.best) if pick.ok else None,
           "nearest": _name_of(pick.best) if pick.best is not None else None,
           "nearest_off": round(pick.best_off, 4) if pick.best_off is not None else None,
           "runner_up": _name_of(pick.runner_up) if pick.runner_up is not None else None,
           "runner_up_off": round(pick.runner_off, 4) if pick.runner_off is not None else None,
           "candidates": [{"setup": _name_of(c), "expected_scale_arcsec_px":
                           round(_scale_of(c), 4) if _scale_of(c) else None} for c, _o in pick.ranked],
           "tolerance": PICK_TOLERANCE, "margin": PICK_MARGIN}
    if how:
        rec["measured_from"] = how
    if pick.tied:
        rec["tied"] = True
        rec["why"] = pick.tie_why + "; the nearest was taken"
    elif not pick.ok:
        rec["why"] = pick.why
    return rec


def chosen_text(pick: ScalePick, how: str | None = None) -> str:
    """The log line when the scale chose: which setup, the measured scale and the runner-up (a tie
    says so and why the nearest was taken)."""
    sc = _scale_of(pick.best)
    frm = f" from {how}" if how else ""
    if pick.tied:
        rs = _scale_of(pick.runner_up)
        bits = ([f"the setup gives {sc:.3f}\"/px"] if sc else []) + \
               ([f"'{_name_of(pick.runner_up)}' {rs:.3f}\"/px"] if rs else [])
        return (f"'{_name_of(pick.best)}' taken on a tie: the measured {pick.measured:.3f}\"/px{frm} fits it and "
                f"'{_name_of(pick.runner_up)}' about equally, so the nearest is used"
                + (f" ({', '.join(bits)})" if bits else "") + f" ({PERMANENT})")
    txt = (f"'{_name_of(pick.best)}' chosen by the image scale: measured {pick.measured:.3f}\"/px{frm}"
           + (f", the setup gives {sc:.3f}\"/px" if sc else ""))
    if pick.runner_up is not None:
        rs = _scale_of(pick.runner_up)
        txt += f"; runner-up '{_name_of(pick.runner_up)}'" + (f" {rs:.3f}\"/px" if rs else "")
    return txt + f" ({PERMANENT})"


def first_listed(candidates, why: str) -> tuple[object, dict, str]:
    """The image scale couldn't be measured (why), so it can't choose: the first of the candidates
    (in the Gear tab's order) is taken. Returns (that candidate, the "scale_pick" record, the log
    line). Candidates are Setups or records, as for pick_by_scale."""
    first = candidates[0]
    rec = {"measured_scale_arcsec_px": None, "chosen": _name_of(first), "tied": True, "first_listed": True,
           "why": f"{why}; the first setup listed was taken",
           "candidates": [{"setup": _name_of(c), "expected_scale_arcsec_px":
                           round(_scale_of(c), 4) if _scale_of(c) else None} for c in candidates]}
    note = (f"'{_name_of(first)}' taken, the first listed of {len(list(candidates))} setups: the image scale "
            f"couldn't choose ({why}): {describe_candidates(candidates)} ({PERMANENT})")
    return first, rec, note


def unsettled_text(candidates, pick: ScalePick | None = None, why: str | None = None, what: str = "them") -> str:
    """The pause message when the image scale couldn't choose among a camera's setups."""
    cam = ""
    first = next(iter(candidates), None)
    if first is not None:
        cam = (first.get("camera") if isinstance(first, dict) else getattr(first, "camera_name", "")) or ""
    lead = (f"no gear setup matches {what} by itself: the {cam} has " if cam else
            f"no gear setup matches {what} by itself: the camera has ")
    lead += f"{len(list(candidates))} telescope setups and none is locked, so the image scale chooses"
    if pick is not None and pick.measured:
        reason = why or pick.why
        body = f"; the measured {pick.measured:.3f}\"/px can't choose ({reason}): {describe_candidates(candidates, pick)}"
    else:
        body = f", but {why or 'it could not be measured'}: {describe_candidates(candidates)}"
    return lead + body + f". Choose a setup for the run, or {PERMANENT}"


# --------------------------------------------------------------------------- built-in database

_DB: dict | None = None


def database() -> dict:
    """The built-in gear list (cameras, optics, accessories, filters, mounts), each entry with its source, and the
    ready-made setups (smart telescopes)."""
    global _DB
    if _DB is None:
        try:
            _DB = json.loads(DB_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _DB = {"cameras": [], "optics": [], "accessories": [], "filters": [], "mounts": []}
    return _DB


def find(part: str, text: str, limit: int = 20) -> list[dict]:
    """Built-in entries of one part whose name (or EXIF name) contains every word of text."""
    words = [w for w in norm_model(text).split() if w]
    out = []
    for e in database().get(part, []):
        hay = " ".join(norm_model(x) for x in [e.get("name", ""), *(e.get("exif") or [])])
        if all(w in hay for w in words):
            out.append(e)
            if len(out) >= limit:
                break
    return out


def from_database(part: str, name: str) -> dict | None:
    """A copy of a built-in entry, ready to add to your gear (named as in the list)."""
    for e in database().get(part, []):
        if e.get("name") == name:
            d = {k: v for k, v in e.items() if k not in ("verified",)}
            d["from_database"] = True
            return json.loads(json.dumps(d))
    return None


def add_ready_made(gear: dict, name: str) -> list[tuple[str, str]] | None:
    """Put a built-in setup in your gear: a smart telescope, whose camera, telescope, mount and filters come as one
    (#1283). Its parts come along unless your gear has one of that name, which stays as you have it. Returns what was
    added, as (part, name), the setup last; None when there is no such setup or you already have it."""
    s = from_database("setups", name)
    if s is None or _by_name(gear, "setups", name):
        return None
    added = []
    for part, names in (("cameras", [s["camera"]]), ("optics", [s["optic"]]), ("filters", s.get("wheel") or []),
                        ("mounts", [s["mount"]])):
        for n in names:
            entry = from_database(part, n)
            if entry and not _by_name(gear, part, n):
                gear.setdefault(part, []).append({k: v for k, v in entry.items() if k not in ("brand", "model")})
                added.append((part, n))
    gear.setdefault("setups", []).append({k: s[k] for k in ("name", "camera", "optic", "wheel", "mount") if k in s})
    return [*added, ("setups", name)]


def database_camera(model: str) -> dict | None:
    """The built-in entry for a camera model as the camera writes it (EXIF/FITS), or None."""
    key = norm_model(model)
    if not key:
        return None
    for e in database().get("cameras", []):
        if key in {norm_model(x) for x in [e.get("name", ""), *(e.get("exif") or [])]}:
            return e
    return None


# --------------------------------------------------------------------------- gear seen in your files (#234)

# a camera model with one of these words is an astronomy camera: its focal length (FITS FOCALLEN) is a telescope's
ASTRO_CAMERA_WORDS = ("asi", "qhy", "zwo", "player one", "touptek", "svbony", "atik", "moravian", "altair", "sbig",
                      "poseidon", "uranus", "neptune", "mars-c", "apollo")


def _covers(optic: dict, focal: float) -> bool:
    """An optic (a lens's zoom range, or its focal length within FOCAL_TOLERANCE) that gives this focal length."""
    lo, hi = _num(optic.get("focal_min_mm")), _num(optic.get("focal_max_mm"))
    if lo and hi and lo * (1 - FOCAL_TOLERANCE) <= focal <= hi * (1 + FOCAL_TOLERANCE):
        return True
    f = _num(optic.get("focal_mm"))
    return bool(f) and abs(focal - f) <= FOCAL_TOLERANCE * f


def _unique_name(gear: dict, part: str, base: str) -> str:
    names = {x.get("name") for x in gear.get(part, [])}
    if base not in names:
        return base
    i = 2
    while f"{base} ({i})" in names:
        i += 1
    return f"{base} ({i})"


def _camera_entry(model: str) -> tuple[dict, bool]:
    """A camera entry for a model seen in a file: the built-in list's (True), else what the file gives (False)."""
    db = database_camera(model)
    if db:
        e = from_database("cameras", db["name"]) or {}
        for k in ("brand", "model", "from_database"):
            e.pop(k, None)
        names = list(e.get("exif") or [])
        if norm_model(model) not in {norm_model(x) for x in [e.get("name", ""), *names]}:
            e["exif"] = names + [model]
        return e, True
    astro = any(w in model.lower() for w in ASTRO_CAMERA_WORDS)
    return {"name": model, "kind": "astro" if astro else "dslr", "exif": [model], "colour": True}, False


def _sighting_combos(sightings) -> dict:
    """The sightings gathered by (camera, focal length): the camera as the files name it, frames and runs."""
    combos: dict = {}
    for s in sightings or []:
        cam = str((s or {}).get("camera") or "").strip()
        if not cam:
            continue
        f = _num(s.get("focal_mm"))
        f = round(f, 1) if f and f > 0 else None
        c = combos.setdefault((norm_model(cam), f), {"camera": cam, "focal_mm": f, "frames": 0, "runs": []})
        try:
            c["frames"] += int(s.get("count") or 0)
        except (TypeError, ValueError):
            pass
        r = s.get("run")
        if r and r not in c["runs"]:
            c["runs"].append(r)
    return combos


def _offer_camera(cam: str, mine: list[dict], add: dict, bits: list[str], needs: list[str]) -> tuple[str, bool, bool]:
    """The offer's camera: yours, or a new entry (from the built-in list when it is there).
    Returns its name, whether it is an astronomy camera, and whether it is known."""
    if mine:
        return mine[0]["name"], mine[0].get("kind") == "astro", True
    entry, known = _camera_entry(cam)
    add["cameras"].append(entry)
    if known:
        bits.append("the camera isn't in your gear (the built-in list has it)")
    else:
        bits.append("the camera isn't in your gear or the built-in list")
        needs.append("its pixel size and sensor size (Cameras tab)")
    return entry["name"], entry.get("kind") == "astro", known


def _offer_optic(gear: dict, cam: str, f: float, cam_name: str, astro: bool, add: dict, bits: list[str]) -> str:
    """The offer's lens or telescope of focal length f, and the setup pairing it with the camera.
    Returns what the offer is for, in words."""
    opts = [o for o in gear.get("optics", []) if not o.get("retired") and _covers(o, f)]
    kind = "telescope" if astro else "lens"
    if opts:
        optic_name = opts[0]["name"]
        what = f"{cam} with {optic_name} ({f:g} mm)"
    else:
        optic_name = f"{f:g} mm {kind}"
        add["optics"].append({"name": optic_name, "kind": kind, "focal_mm": f})
        what = f"{cam} with a {f:g} mm {kind}"
        bits.append(f"no {kind} of yours is {f:g} mm")
    add["setups"].append({"name": f"{cam_name} + {optic_name}", "camera": cam_name, "optic": optic_name})
    if not add["cameras"] and not add["optics"]:
        bits.append("no setup pairs them")
    return what


def _seen_words(c: dict) -> str:
    """How often the files show it: "12 frames in 2 runs"."""
    n_runs = len(c["runs"])
    seen = (f"{c['frames']} frame{'s' if c['frames'] != 1 else ''}" if c["frames"] else "")
    if n_runs:
        seen += (" in " if seen else "in ") + f"{n_runs} run{'s' if n_runs != 1 else ''}"
    return seen


def _gear_offer(gear: dict, key: str, c: dict) -> dict | None:
    """One (camera, focal length) the files show, as an offer; None when your gear already covers it."""
    cam, f = c["camera"], c["focal_mm"]
    try:
        if match(gear, cam, f) is not None:
            return None
    except (TypeError, ValueError, KeyError):
        return None
    mine = camera_for_model(gear, cam)
    if mine and all(m.get("retired") for m in mine):
        return None
    mine = [m for m in mine if not m.get("retired")]
    add: dict = {"cameras": [], "optics": [], "setups": []}
    bits, needs = [], []
    cam_name, astro, known = _offer_camera(cam, mine, add, bits, needs)
    if f is None:
        if mine:
            return None
        what = f"{cam}, no focal length in the files (a telescope)"
    else:
        what = _offer_optic(gear, cam, f, cam_name, astro, add, bits)
    seen = _seen_words(c)
    text = f"{what}{' (' + seen + ')' if seen else ''}: " + "; ".join(bits)
    if needs:
        text += "; after adding, type " + " and ".join(needs)
    return {"key": key, "camera": cam, "focal_mm": f, "frames": c["frames"], "runs": c["runs"],
            "known_camera": known, "needs": needs, "add": add, "text": text}


def gear_offers(gear: dict, sightings, dismissed=()) -> list[dict]:
    """What your files show that your gear lacks, as offers to add (#234). Nothing is added here.

    sightings: what runs recorded, each {"camera" (the model as the file writes it), "focal_mm" (the
    lens's EXIF focal length or a FITS FOCALLEN; None for a telescope on a T-ring), "count" (frames),
    "run" (a label)}. A (camera, focal length) that matches one of your setups (match) needs nothing;
    otherwise the offer holds what is missing: the camera (from the built-in list when it is there, else
    named as the file names it, its pixel size still to type), a lens or telescope of that focal length
    when none of your optics gives it, and a setup pairing them. A camera of yours seen with no focal length
    gets no offer (the files don't say which telescope); nor a retired one. Offers come most frames first;
    an offer's "key" in `dismissed` is left out.

    Each offer: {"key", "camera", "focal_mm", "frames", "runs", "known_camera" (yours or in the built-in
    list), "needs" (what you still have to type), "add": {"cameras", "optics", "setups"}: the entries,
    "text": one plain sentence}."""
    combos = _sighting_combos(sightings)
    dismissed = set(dismissed or ())
    offers = []
    for (key_cam, f), c in sorted(combos.items(), key=lambda kv: (-kv[1]["frames"], -len(kv[1]["runs"]))):
        key = f"{key_cam}|{f:g}" if f else key_cam
        if key in dismissed:
            continue
        offer = _gear_offer(gear, key, c)
        if offer:
            offers.append(offer)
    return offers


def _already_there(gear: dict, part: str, e: dict, offer: dict) -> list[dict]:
    """apply_offer: the gear's entries that an offered camera or optic would duplicate (a camera of the
    same model still in use; an optic of the same name, kind and focal length)."""
    if part == "cameras":
        return [c for c in camera_for_model(gear, offer.get("camera") or e.get("name", "")) if not c.get("retired")]
    return [o for o in gear[part] if o.get("name") == e.get("name") and o.get("kind") == e.get("kind")
            and _num(o.get("focal_mm")) == _num(e.get("focal_mm"))]


def _add_part(gear: dict, offer: dict, part: str, added: dict, rename: dict) -> None:
    """apply_offer: the offer's cameras or optics into gear, reusing one already there; `rename` maps
    each offered name to the name it has in gear."""
    gear.setdefault(part, [])
    for e in (offer.get("add") or {}).get(part, []):
        have = _already_there(gear, part, e, offer)
        if have:
            rename[(part, e["name"])] = have[0]["name"]
            continue
        new = json.loads(json.dumps(e))
        new["name"] = _unique_name(gear, part, e["name"])
        rename[(part, e["name"])] = new["name"]
        gear[part].append(new)
        added[part].append(new["name"])


def _add_setups(gear: dict, offer: dict, added: dict, rename: dict) -> None:
    """apply_offer: the offer's setups into gear, naming the camera and optic as gear has them; a setup
    of the same camera and optic without accessories is not added twice."""
    gear.setdefault("setups", [])
    for s in (offer.get("add") or {}).get("setups", []):
        new = dict(s)
        new["camera"] = rename.get(("cameras", s["camera"]), s["camera"])
        new["optic"] = rename.get(("optics", s["optic"]), s["optic"])
        if any(x.get("camera") == new["camera"] and x.get("optic") == new["optic"] and not x.get("accessories")
               for x in gear["setups"]):
            continue
        new["name"] = _unique_name(gear, "setups", f"{new['camera']} + {new['optic']}")
        gear["setups"].append(new)
        added["setups"].append(new["name"])


def apply_offer(gear: dict, offer: dict) -> dict:
    """Add an offer's entries (gear_offers) to gear, in place: a camera or optic already there (added by an
    earlier offer) is reused, a name taken gets " (2)". Returns {part: [the names added]}."""
    added: dict = {"cameras": [], "optics": [], "setups": []}
    rename: dict = {}
    for part in ("cameras", "optics"):
        _add_part(gear, offer, part, added, rename)
    _add_setups(gear, offer, added, rename)
    return added

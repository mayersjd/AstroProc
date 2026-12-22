"""The shared site file: where you observe from, one file for every tool.

astro_site.json in the tools folder (next to astro_gear.json), or the file named by the ASTRO_SITE
environment variable. AstroProc's Site tab edits it; tools only read it. It is not in the
repository (.gitignore): astro_site.example.json shows the format.

    {"version": 2, "locked": null, "sites": [
        {"name": "Home", "latitude": 51.4779, "longitude": -0.0015, "elevation_m": 45.0,
         "timezone": "Europe/London"},
        {"name": "Dark-sky site", "latitude": 54.2, "longitude": -2.1, "elevation_m": 300.0,
         "timezone": "Europe/London"}]}

Several named sites. A tool with no way to tell which one it was (the planner, a comet's position)
uses the *locked* site, else the first in the list; so put the site you use most first. A tool that
can tell (eclipseproc reads the frames' GPS) takes the nearest saved site within MATCH_KM, unless one
is locked: a locked site is always used, as a camera's locked gear setup is. An older one-site file
(version 1, the site's fields at the top level) still loads, as a single unlocked site.

A site may carry a horizon profile, what blocks the sky there (trees, houses), as [azimuth, altitude]
points in degrees, azimuth from north through east:

        {"name": "Home", ..., "horizon": [[0, 12], [90, 25], [180, 8], [270, 15]]}

horizon_altitude() gives the horizon's altitude at any azimuth, joining the points with straight lines
all the way round. read_horizon() reads the plain-text lists other programs write (one "azimuth altitude"
pair a line, as in N.I.N.A.'s .hrz files and Stellarium's horizon_list), and horizon_text() writes one.
A site without a profile has a flat horizon at 0 degrees.

A tool uses it when its own settings give no site: a site in a tool's settings profile, or one
given on its command line (--site, --set), always wins. fill() does that for a tool's settings
section, whatever its keys are called.

    site = get()                           # None when there is no file or it has no position
    fill(cfg["site"])                      # cometproc / astroplan keys
    fill(cfg["general"], lat="site_lat", lon="site_lon", h="site_h", tz=None)

This module uses the standard library only, so AstroProc can load it straight from the file.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import tempfile
from pathlib import Path

FILE_NAME = "astro_site.json"
EXAMPLE_NAME = "astro_site.example.json"
VERSION = 2
MATCH_KM = 25.0                            # a saved site this close to the frames' GPS is where they were taken
FIELDS = ("name", "latitude", "longitude", "elevation_m", "timezone")
HORIZON_MAX = 3600                         # points in one profile: a point every 0.1 degree is plenty
NO_TIMEZONE = (None, "", "local")          # "local": this computer's zone, which the tools assume anyway


def default_path() -> Path:
    """ASTRO_SITE if set, else <tools folder>/astro_site.json (the folder holding astrocore)."""
    env = os.environ.get("ASTRO_SITE")
    if env:
        return Path(env)
    # <tools>/astrocore/astrocore/site.py
    return Path(__file__).resolve().parents[2] / FILE_NAME


def empty() -> dict:
    return {"version": VERSION, "name": "", "latitude": None, "longitude": None, "elevation_m": 0.0,
            "timezone": "local"}


def _num(v, what: str):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    bad = ValueError(f"{what} is not a number: {v!r}")
    if isinstance(v, bool):
        raise bad
    try:
        x = float(v)
    except (TypeError, ValueError) as e:
        raise bad from e
    if not math.isfinite(x):
        raise bad
    return x


def normalise(data: dict) -> dict:
    """The fields in their types (numbers as floats, empty text as None); unknown keys kept.
    Raises ValueError for a value that is not a number where one is needed."""
    s = empty()
    for k, v in data.items():
        if k not in s:
            s[k] = v
    s["name"] = str(data.get("name") or "").strip()
    for k in ("latitude", "longitude"):
        s[k] = _num(data.get(k), k)
    h = _num(data.get("elevation_m"), "elevation")
    s["elevation_m"] = 0.0 if h is None else h
    tz = data.get("timezone")
    s["timezone"] = str(tz).strip() if tz not in (None, "") else "local"
    s.pop("horizon", None)
    hz = normalise_horizon(data.get("horizon"))
    if hz:
        s["horizon"] = hz                  # left out when there is none, so an older file stays as it was
    s["version"] = VERSION
    return s


def normalise_horizon(points) -> list[list[float]] | None:
    """A horizon profile as [[azimuth, altitude], ...] floats, sorted by azimuth; a point at 360 is the one at
    0 (dropped when the list has both, as lists that go all the way round do). None for no profile. Raises ValueError for something that is not a list of number pairs."""
    if points is None or points == []:
        return None
    if not isinstance(points, (list, tuple)):
        raise ValueError(f"horizon is not a list of [azimuth, altitude] points: {points!r}")
    out = [_horizon_point(i, pt) for i, pt in enumerate(points)]
    if any(p[0] == 360 for p in out):
        out = _north_once(out)
    return sorted(out, key=lambda p: p[0])


def _horizon_point(i: int, pt) -> list[float]:
    """Horizon point i (from 0) as [azimuth, altitude] floats; ValueError when it isn't a number pair."""
    if not isinstance(pt, (list, tuple)) or len(pt) != 2:
        raise ValueError(f"horizon point {i + 1} is not [azimuth, altitude]: {pt!r}")
    az, alt = _num(pt[0], f"horizon point {i + 1}'s azimuth"), _num(pt[1], f"horizon point {i + 1}'s altitude")
    if az is None or alt is None:
        raise ValueError(f"horizon point {i + 1} is not [azimuth, altitude]: {pt!r}")
    return [az, alt]


def _north_once(out: list) -> list:
    """The points at azimuth 360 as the one at 0: dropped when there is a point at 0, else the first becomes
    one at 0."""
    has_north = any(p[0] == 0 for p in out)
    return [p for p in out if p[0] != 360] + ([] if has_north else [[0.0, next(p[1] for p in out if p[0] == 360)]])


def validate(site: dict) -> list[str]:
    """What is wrong with a (normalised) site, as sentences; [] when it is fine. An empty site
    (no position) is fine: it is the same as having no file."""
    out = []
    lat, lon = site.get("latitude"), site.get("longitude")
    if (lat is None) != (lon is None):
        out.append("latitude and longitude go together: set both or neither")
    if lat is not None and not -90 <= lat <= 90:
        out.append(f"latitude {lat} is outside -90 to 90 (degrees north; south is negative)")
    if lon is not None and not -180 <= lon <= 180:
        out.append(f"longitude {lon} is outside -180 to 180 (degrees east; west is negative)")
    h = site.get("elevation_m") or 0.0
    if not -500 <= h <= 9000:
        out.append(f"elevation {h} m is not a height on Earth (-500 to 9000 m)")
    out += horizon_problems(site.get("horizon"))
    return out


def horizon_problems(points) -> list[str]:
    """What is wrong with a (normalised) horizon profile; [] when it is fine or there is none."""
    if not points:
        return []
    out = []
    if len(points) > HORIZON_MAX:
        out.append(f"the horizon has {len(points)} points; at most {HORIZON_MAX}")
    for az, alt in points:
        if not 0 <= az < 360:
            out.append(f"horizon point [{az:g}, {alt:g}]: azimuth {az:g} is outside 0 to 360 degrees")
        if not -90 <= alt <= 90:
            out.append(f"horizon point [{az:g}, {alt:g}]: altitude {alt:g} is outside -90 to 90 degrees")
    azs = [p[0] for p in points]
    dup = sorted({a for a in azs if azs.count(a) > 1})
    if dup:
        out.append("the horizon has two altitudes at azimuth " + ", ".join(f"{a:g}" for a in dup))
    return out


def horizon_altitude(points, azimuth: float) -> float:
    """The horizon's altitude (degrees) at an azimuth (degrees from north through east), joining a
    (normalised) profile's points with straight lines all the way round; 0 with no profile, and the one
    altitude everywhere with a single point."""
    if not points:
        return 0.0
    az = azimuth % 360.0
    if len(points) == 1:
        return float(points[0][1])
    for (a0, h0), (a1, h1) in zip(points, points[1:], strict=False):
        if a0 <= az <= a1:
            return h0 if a1 == a0 else h0 + (h1 - h0) * (az - a0) / (a1 - a0)
    (a0, h0), (a1, h1) = points[-1], points[0]      # across north: from the last point round to the first
    span = a1 + 360.0 - a0
    t = ((az - a0) % 360.0) / span
    return h0 + (h1 - h0) * t


def read_horizon(text: str) -> list[list[float]]:
    """A horizon profile from the plain-text lists other programs write: one "azimuth altitude" pair a line,
    split by spaces, tabs, a comma or a semicolon (N.I.N.A.'s .hrz, Stellarium's horizon_list, Cartes du
    Ciel's and APT's horizon files). Blank lines and lines starting with #, ; or // are skipped. Raises
    ValueError naming the first line that isn't a pair, or a profile that is not valid."""
    points = []
    for n, line in enumerate(text.splitlines(), 1):
        t = line.strip().lstrip("\ufeff")
        if not t or t.startswith(("#", ";", "//")):
            continue
        bits = [b for b in re.split(r"[\s,;]+", t) if b]
        try:
            if len(bits) != 2:
                raise ValueError
            points.append([float(bits[0]), float(bits[1])])
        except ValueError:
            raise ValueError(f"line {n} is not an azimuth and an altitude: {line.strip()[:60]!r}") from None
    if not points:
        raise ValueError("no azimuth and altitude pairs found")
    hz = normalise_horizon(points)
    problems = horizon_problems(hz)
    if problems:
        raise ValueError("; ".join(problems))
    return hz


def horizon_text(points) -> str:
    """A profile as the plain text read_horizon() reads: one "azimuth altitude" line a point."""
    return "".join(f"{az:g} {alt:g}\n" for az, alt in (points or []))


def _site_list(data: dict) -> tuple[list[dict], str | None]:
    """(raw site dicts, locked name) from file data of either version."""
    if isinstance(data.get("sites"), list):
        locked = data.get("locked")
        return [s for s in data["sites"] if isinstance(s, dict)], (str(locked).strip() or None) if locked else None
    return [data], None                    # version 1: the site's fields at the top level


def validate_all(sites: list[dict], locked: str | None) -> list[str]:
    """What is wrong with a list of (normalised) sites and the locked name; [] when it is fine.
    One site may be empty (no position: the same as no file); with several, each needs a name
    that is not repeated and a position."""
    if len(sites) > 1:
        out = [f"{s.get('name') or 'a site'}: {m}" for s in sites for m in validate(s)] + _several_problems(sites)
    else:
        out = [m for s in sites for m in validate(s)]
    if locked and locked not in [s["name"] for s in sites]:
        out.append(f"the locked site {locked!r} is not in the list")
    return out


def _several_problems(sites: list[dict]) -> list[str]:
    """What only a list of several sites can get wrong: missing or repeated names, a named site with no position."""
    out = []
    names = [s["name"] for s in sites]
    if any(not n for n in names):
        out.append("with several sites each needs a name")
    dup = sorted({n for n in names if n and names.count(n) > 1})
    if dup:
        out.append("site names must be different: " + ", ".join(dup))
    out += [f"{s['name']}: needs a latitude and longitude" for s in sites
            if s["name"] and (s["latitude"] is None or s["longitude"] is None)]
    return out


def load_all(path: str | Path | None = None) -> dict:
    """Every saved site, normalised: {"sites": [site, ...], "locked": name or None}. No file ->
    one empty site. A file that cannot be read or is not valid raises ValueError."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return {"sites": [empty()], "locked": None}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{p}: not a site file")
    raw, locked = _site_list(data)
    try:
        sites = [normalise(s) for s in raw] or [empty()]
    except ValueError as e:
        raise ValueError(f"{p}: " + "; ".join(file_problems(data)["errors"] or [str(e)])) from e
    problems = validate_all(sites, locked)
    if problems:            # said with where each is in the file (#228)
        raise ValueError(f"{p}: " + "; ".join(file_problems(data)["errors"] or problems))
    return {"sites": sites, "locked": locked}


def save_all(sites: list[dict], locked: str | None = None, path: str | Path | None = None) -> Path:
    """Check and write the site file (atomically). Raises ValueError listing the problems."""
    norm = [normalise(s) for s in sites] or [empty()]
    locked = (locked or "").strip() or None
    problems = validate_all(norm, locked)
    if problems:
        raise ValueError("; ".join(problems))
    p = Path(path) if path else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": VERSION, "locked": locked, "sites": [{k: v for k, v in s.items() if k != "version"}
                                                           for s in norm]}
    _write(p, body)
    return p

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


def _write(p: Path, body: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".astro_site_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(body, fh, indent=2)
            fh.write("\n")
        _back_up(p)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two points in degrees."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def default_site(data: dict) -> dict:
    """The site a tool uses when it can't tell where it was: the locked one, else the first."""
    sites = data["sites"]
    if data.get("locked"):
        for s in sites:
            if s["name"] == data["locked"]:
                return s
    return sites[0]


def choose(data: dict, lat: float | None = None, lon: float | None = None) -> tuple[dict | None, str, float | None]:
    """Which saved site a run is at: (site, how, km). `how` is "locked" (always wins), "matched" (the
    nearest saved site within MATCH_KM of lat/lon, with its distance), "default" (the first site: no
    position given, or none was near; km is then the distance to it when a position was given) or
    "none" (no site has a position)."""
    sites = [s for s in data["sites"] if s["latitude"] is not None and s["longitude"] is not None]
    if not sites:
        return None, "none", None
    if data.get("locked"):
        for s in sites:
            if s["name"] == data["locked"]:
                return s, "locked", None
    first = default_site({"sites": sites, "locked": None})
    if lat is None or lon is None:
        return first, "default", None
    dist = [(distance_km(lat, lon, s["latitude"], s["longitude"]), i) for i, s in enumerate(sites)]
    km, i = min(dist)
    if km <= MATCH_KM:
        return sites[i], "matched", km
    return first, "default", distance_km(lat, lon, first["latitude"], first["longitude"])


def load(path: str | Path | None = None) -> dict:
    """The site a tool uses when it can't tell which (the locked one, else the first), normalised.
    No file -> empty(). A file that cannot be read, or holds something that is not a site, raises
    ValueError with the reason. load_all gives every saved site."""
    return default_site(load_all(path))


def save(site: dict, path: str | Path | None = None) -> Path:
    """Check and write a file holding just this one site (save_all keeps several)."""
    return save_all([site], None, path)


def get(path: str | Path | None = None) -> dict | None:
    """The shared site, or None when there is no file or it gives no position. A broken file
    raises ValueError (so it is fixed, not quietly ignored)."""
    s = load(path)
    if s["latitude"] is None or s["longitude"] is None:
        return None
    return s


def by_name(data: dict, name: str) -> dict:
    """The saved site with this name (case and spaces around it ignored). Raises ValueError saying
    which names there are."""
    want = str(name).strip().casefold()
    for s in data["sites"]:
        if s["name"].strip().casefold() == want and s["latitude"] is not None:
            return s
    have = [s["name"] for s in data["sites"] if s["name"] and s["latitude"] is not None]
    raise ValueError(f"no saved site named {name!r}" + (": the saved sites are " + ", ".join(have) if have else
                                                       " (the site file has none)"))


def fill(section: dict, lat: str = "latitude", lon: str = "longitude", h: str | None = "elevation_m",
         tz: str | None = "timezone", path: str | Path | None = None, name: str | None = None) -> dict | None:
    """Fill a tool's settings section from the shared site when the section has no site of its own
    (both its latitude and longitude unset). The section's own site always wins, and so does its
    own time zone when it has one. Returns the shared site when it was used, else None.

    `name` is a site picked for this run (the tool's --site-name): that saved site is used, over the
    lock and over a site already in the section. An unknown name raises ValueError."""
    if name and str(name).strip():
        s = by_name(load_all(path), name)
        section[lat], section[lon] = s["latitude"], s["longitude"]
        if h:
            section[h] = s["elevation_m"]
        if tz and s["timezone"] not in NO_TIMEZONE:
            section[tz] = s["timezone"]
        return s
    if section.get(lat) is not None or section.get(lon) is not None:
        return None
    s = get(path)
    if s is None:
        return None
    section[lat], section[lon] = s["latitude"], s["longitude"]
    if h:
        section[h] = s["elevation_m"]
    if tz and s["timezone"] not in NO_TIMEZONE and section.get(tz) in NO_TIMEZONE:
        section[tz] = s["timezone"]
    return s


def describe(site: dict | None) -> str:
    """One line for logs and reports."""
    if not site or site.get("latitude") is None:
        return "no site set"
    name = f"{site['name']}: " if site.get("name") else ""
    return (f"{name}{site['latitude']:.4f}, {site['longitude']:.4f}, {site.get('elevation_m') or 0:.0f} m"
            + (f", {site['timezone']}" if site.get("timezone") not in NO_TIMEZONE else ""))


# --------------------------------------------------------------------------- checking a hand-edited file (#228)

FIELD_TYPES = {"name": "text", "latitude": "number", "longitude": "number", "elevation_m": "number",
               "timezone": "text", "horizon": "points"}
_TYPE_WORDS = {"text": "text", "number": "a number", "points": "a list of [azimuth, altitude] points"}


def _shown(value) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _points_ok(v) -> bool:
    return isinstance(v, list) and all(
        isinstance(p, list) and len(p) == 2
        and all(not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x) for x in p) for p in v)


def known_zone(tz: str) -> bool | None:
    """Whether a time zone is one the tools understand ('local', UTC+/-H, an IANA name such as Europe/London);
    None when this computer has no time zone database to tell."""
    if tz.strip().lower() in [z for z in NO_TIMEZONE if z] or fixed_zone(tz) is not None:
        return True
    try:
        import zoneinfo
        if not zoneinfo.available_timezones():
            return None
        zoneinfo.ZoneInfo(tz.strip())
        return True
    except (ImportError, ValueError, OSError):
        return False
    except Exception:  # noqa: BLE001 - ZoneInfoNotFoundError and friends
        return False


def _site_entries(data: dict, errors: list[str], unknown: list[str]) -> list | None:
    """The file's sites as (where, entry) pairs: a version 2 file's list, or a version 1 file's one site.
    None when "sites" is not a list (nothing more can be checked)."""
    if not (isinstance(data.get("sites"), list) or "sites" in data):
        return [("the site", data)]                 # version 1: the site's fields at the top level
    for k in data:
        if k not in ("version", "locked", "sites") and not str(k).startswith("_"):
            unknown.append(f"top level: {k!r} is not a part of the site file (not used)")
    if not isinstance(data.get("sites"), list):
        return None
    if data.get("locked") is not None and not isinstance(data["locked"], str):
        errors.append(f"top level: locked is {_shown(data['locked'])}, should be a site's name or null")
    return [(f"sites, entry {i + 1}", x) for i, x in enumerate(data["sites"])]


def _field_types_ok(where: str, x: dict, errors: list[str], unknown: list[str]) -> bool:
    """Each field of one site against its type; False when any is the wrong type."""
    typed = True
    for k, v in x.items():
        if str(k).startswith("_") or k == "version":
            continue
        if k not in FIELD_TYPES:
            unknown.append(f"{where}: {k!r} is not a site field (not used)")
            continue
        kind = FIELD_TYPES[k]
        ok = v is None or (isinstance(v, str) if kind == "text" else _points_ok(v) if kind == "points" else
                           not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v))
        if not ok:
            typed = False
            # a position is never shown, not even a mistyped one: the report gets pasted
            got = {str: "text", list: "a list", dict: "an object", bool: "true or false"}.get(type(v), "not a number") \
                if k in ("latitude", "longitude") else _shown(v)
            errors.append(f"{where}: {k} is {got}, should be {_TYPE_WORDS[kind]}")
    return typed


def _entry_problems(where: str, x, errors: list[str], unknown: list[str]) -> None:
    """One site's problems: not a site, mistyped fields, impossible values, an unknown time zone."""
    if not isinstance(x, dict):
        errors.append(f"{where}: is {_shown(x)}, not a site {{...}} (left out)")
        return
    if isinstance(x.get("name"), str) and x["name"].strip() and where != "the site":
        where += f" ({x['name'].strip()})"
    if not _field_types_ok(where, x, errors, unknown):
        return
    try:
        errors.extend(f"{where}: {m}" for m in validate(normalise(x)))
    except ValueError as e:
        errors.append(f"{where}: {e}")
    tz = x.get("timezone")
    if isinstance(tz, str) and tz.strip() and known_zone(tz) is False:
        errors.append(f"{where}: timezone {tz!r} is not a time zone the tools know (an IANA name such as "
                      f"Europe/London, UTC+2, or local)")


def file_problems(data) -> dict:
    """A site file as read from disk, checked field by field: {"errors": [...], "unknown": [...]}, each a
    sentence that says where in the file. Errors are a wrong type, an impossible value (a latitude past 90,
    a time zone no tool knows) and what validate_all() finds; unknown are keys the tools don't use (kept,
    but doing nothing). Never the coordinates themselves for a right-typed value: the report gets pasted."""
    errors: list[str] = []
    unknown: list[str] = []
    if not isinstance(data, dict):
        return {"errors": ["the file holds " + type(data).__name__ + ", not a site file's {...}"], "unknown": []}
    entries = _site_entries(data, errors, unknown)
    if entries is None:
        return {"errors": [f"sites: should be a list [...] of sites, not {_shown(data.get('sites'))}"],
                "unknown": unknown}
    for where, x in entries:
        _entry_problems(where, x, errors, unknown)
    if not errors and isinstance(data.get("sites"), list):
        try:
            sites = [normalise(x) for x in data["sites"] if isinstance(x, dict)]
            locked = data.get("locked")
            locked = locked.strip() or None if isinstance(locked, str) else None
            errors.extend(validate_all(sites, locked))     # names, the locked site (each site passed above)
        except ValueError as e:
            errors.append(str(e))
    return {"errors": errors, "unknown": unknown}


def read_problems(path: str | Path | None = None) -> dict:
    """file_problems() of the site file on disk; both lists empty when there is no file. A file that can't
    be parsed raises ValueError."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return {"errors": [], "unknown": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    return file_problems(data)


# --------------------------------------------------------------------------- time zones

def fixed_zone(tz: str | None) -> dt.tzinfo | None:
    """A time zone written as 'UTC' (or 'GMT', 'Z') or 'UTC+/-H[:MM]' (or just '+/-H[:MM]');
    None for 'local' and IANA names (cometproc's and astroplan's)."""
    tz = (tz or "local").strip()
    if tz.upper() in ("UTC", "GMT", "Z"):
        return dt.timezone.utc
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", tz, re.I)
    if m:
        return dt.timezone(dt.timedelta(hours=int(m[2]), minutes=int(m[3] or 0)) * (1 if m[1] == "+" else -1))
    return None


def to_utc(local: dt.datetime, tz: str | None) -> dt.datetime:
    """A camera clock's time (naive) in UTC, with tz 'local' (this computer's zone on that date),
    an IANA name or a fixed zone (fixed_zone)."""
    fixed = fixed_zone(tz)
    if fixed is not None:
        return local.replace(tzinfo=fixed).astimezone(dt.timezone.utc)
    tz = (tz or "local").strip()
    if tz.lower() == "local":
        return local.astimezone().astimezone(dt.timezone.utc)
    from zoneinfo import ZoneInfo
    return local.replace(tzinfo=ZoneInfo(tz)).astimezone(dt.timezone.utc)

"""What else is in a plate-solved picture, beside the NGC, IC and Messier objects of skycat: named stars, the
nebulae of Sharpless, Barnard, Lynds and Abell, and the asteroids and comets that were passing through.

  in_field(wcs, shape, kinds, ...)   everything for a chart, the most notable first, within a limit
  star_names()                       the IAU's named stars (bundled: data/star_names.csv)
  nebulae(cache)                     the four nebula lists, from VizieR; kept in `cache` for good
  moving(...)                        asteroids and comets at one moment, from JPL; kept in `cache`
  middle_of(folder)                  the middle of a one-night picture's captures

The nebula lists aren't bundled: VizieR clears them for scientific use only, so each user fetches them once.
Without internet, and without a copy from before, their labels are left out with a note; so are the asteroids'
and comets'.

Asteroids and comets move while a night's frames are taken, so theirs is the place at the captures' middle, and
a picture of several nights gets none. JPL integrates every orbit to that moment, which stays right for photos
that are years old; orbital elements of today wouldn't.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import layout
from . import skycat as _skycat
from .skycat import SkyObject
from .values import finite_float as _f

STARS, SHARPLESS, BARNARD, LYNDS, ABELL, ASTEROIDS, COMETS = \
    "stars", "sharpless", "barnard", "ldn", "abell", "asteroids", "comets"
KINDS = (STARS, SHARPLESS, BARNARD, LYNDS, ABELL, ASTEROIDS, COMETS)
NEBULAE = (SHARPLESS, BARNARD, LYNDS, ABELL)

STAR_FILE = Path(__file__).resolve().parent / "data" / "star_names.csv"
SB_IDENT = "https://ssd-api.jpl.nasa.gov/sb_ident.api"
GREENWICH = "000"                 # the observatory code asked for when the site isn't known
MAX_HALF_DEG = 15.0               # JPL's search is slow over a wider field than twice this
MOVING_TIMEOUT_S = 90.0
VIZIER_TIMEOUT_S = 40.0
# (VizieR table, columns)
TABLES = {SHARPLESS: ("VII/20/catalog", ("Sh2", "Diam", "Bright")), BARNARD: ("VII/220A/barnard", ("Barn", "Diam")),
          LYNDS: ("VII/7A/ldn", ("LDN", "Area", "Opacity", "Barn")), ABELL: ("V/84/main", ("PNG", "Name", "Idents"))}
ABELL_SIZES = ("V/84/diam", ("PNG", "oDiam"))
_FAILED = ""                      # why no server gave a list: later charts in the same run don't wait again
LISTS_FILE = "nebula_lists.json"
LISTS_FORMAT = 1
MIN_SIZE_PX = 4.0                 # a nebula smaller than this on the chart gets no label
MAX_FIELDS = 1.5                  # nor one larger than this many times the picture's long side
# the order in which kinds take the chart's places when there are more objects than its limit
_RANK = {"named": 0, ASTEROIDS: 1, COMETS: 1, STARS: 2, "catalogue": 3, SHARPLESS: 4, ABELL: 4, BARNARD: 5, LYNDS: 6}


@dataclass
class FieldObject(SkyObject):
    """An object on a chart, from any list. `source` is its kind (KINDS)."""

    source: str = ""
    named: str = ""                      # the label, when it isn't the designation and common name
    note: str = ""                       # more about it, for the report
    ra_rate: float = float("nan")        # arcsec an hour on the sky (asteroids and comets)
    dec_rate: float = float("nan")

    @property
    def label(self) -> str:
        return self.named or super().label


# ============================================================================ named stars
@lru_cache(maxsize=1)
def star_names() -> tuple[FieldObject, ...]:
    with open(STAR_FILE, encoding="utf-8", newline="") as fh:
        return tuple(FieldObject(r["name"], "*", float(r["ra"]), float(r["dec"]), mag=float(r["mag"]), source=STARS,
                                 note=r["designation"]) for r in csv.DictReader(fh))


# ============================================================================ the nebula lists
def _table(text: str, columns) -> list[dict]:
    """The rows of a VizieR tab-separated answer, as {column: text}."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    head = next((i for i, ln in enumerate(lines) if "_RAJ2000" in ln or columns[0] in ln.split("\t")), None)
    if head is None:
        raise ValueError("no table in the answer")
    names = [c.strip() for c in lines[head].split("\t")]
    dashes = next((i for i in range(head + 1, len(lines)) if set(lines[i]) <= set("-\t ")), None)      # between them: the units
    if dashes is None:
        raise ValueError("the table in the answer is cut short")
    out = []
    for ln in lines[dashes + 1:]:
        cells = [c.strip() for c in ln.split("\t")]
        out.append(dict(zip(names, cells + [""] * (len(names) - len(cells)), strict=False)))
    return out


def _entry(name: str, r: dict, size_arcmin: float, kind: str, note: str = "") -> dict | None:
    ra, dec = _f(r.get("_RAJ2000")), _f(r.get("_DEJ2000"))
    if not (math.isfinite(ra) and math.isfinite(dec)):
        return None
    return {"name": name, "ra": round(ra, 5), "dec": round(dec, 5),
            "size": round(size_arcmin, 3) if math.isfinite(size_arcmin) and size_arcmin > 0 else None,
            "type": kind, "note": note}


def _sharpless(rows) -> list:
    bright = {"1": "faint", "2": "medium bright", "3": "bright"}
    return [_entry(f"Sh2-{r['Sh2']}", r, _f(r["Diam"]), "HII", bright.get(r["Bright"], "")) for r in rows if r["Sh2"]]


def _barnard(rows) -> list:
    return [_entry(f"B {r['Barn']}", r, _f(r["Diam"]), "DrkN") for r in rows if r["Barn"]]


def _lynds(rows) -> list:
    """Lynds's dark nebulae, their area as a circle's diameter. Those that Barnard has too go by his number."""
    return [_entry(f"LDN {r['LDN']}", r, 60 * 2 * math.sqrt(max(_f(r["Area"], 0.0), 0.0) / math.pi), "DrkN",
                   f"opacity {r['Opacity']} of 6" if r["Opacity"] else "") for r in rows if r["LDN"] and not r.get("Barn")]


def _abell(rows, sizes) -> list:
    """Abell's planetary nebulae ("A 21"), found by name in the Strasbourg-ESO catalogue."""
    size = {r["PNG"]: _f(r["oDiam"]) / 60 for r in sizes}
    out = []
    for r in rows:
        for name in [r["Name"], *r["Idents"].split(",")]:
            m = re.fullmatch(r"A\s*(\d+)", name.strip())
            if m:
                out.append(_entry(f"Abell {m[1]}", r, size.get(r["PNG"], float("nan")), "PN"))
                break
    return out


def _fetch(table: str, columns, timeout_s: float) -> list[dict]:
    """One VizieR table from the first of its mirrors that answers. Raises OSError when none does."""
    import urllib.parse
    import urllib.request

    from . import gaia
    query = urllib.parse.urlencode({"-source": table, "-out": ",".join(columns), "-out.add": "_RAJ2000,_DEJ2000",
                                    "-out.max": "unlimited"})
    why = ""
    for server in gaia._servers(gaia.TABLE_MIRRORS):
        try:
            with urllib.request.urlopen(f"{server}?{query}", timeout=timeout_s) as r:
                rows = _table(r.read().decode("utf-8", "replace"), columns)
            if rows:
                gaia._DOWN.discard(server)
                return rows
            why = "an empty table"
        except Exception as e:  # noqa: BLE001 - the next mirror
            why = f"{type(e).__name__}: {getattr(e, 'reason', e)}"
        gaia._DOWN.add(server)                             # the other lists ask it last
    raise OSError(f"VizieR's {table} didn't come ({why})")


def _kept_lists(path: Path | None) -> dict:
    """The lists that an earlier run kept in the cache: {} without any."""
    if path is None or not path.is_file():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d["lists"] if d.get("format") == LISTS_FORMAT else {}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


def _fetch_list(kind: str, timeout_s: float) -> list[dict]:
    """One list's nebulae from VizieR, as the cache keeps them."""
    rows = _fetch(*TABLES[kind], timeout_s)
    got = (_abell(rows, _fetch(*ABELL_SIZES, timeout_s)) if kind == ABELL else
           {SHARPLESS: _sharpless, BARNARD: _barnard, LYNDS: _lynds}[kind](rows))
    return [e for e in got if e]


def nebulae(cache: str | Path | None, kinds=NEBULAE, timeout_s: float = VIZIER_TIMEOUT_S,
            say: Callable[[str], None] | None = None) -> tuple[list[FieldObject], str]:
    """(the wanted lists' nebulae, what is missing and why or ""). Lists fetched once stay in cache. When no server
    gives one, none is asked again in this run. say: told before a wait for the servers."""
    global _FAILED
    from . import gaia
    path = Path(cache) / LISTS_FILE if cache else None
    have = _kept_lists(path)
    problems, fetched = [], False
    for k in kinds:
        if k not in TABLES or k in have:
            continue
        if not problems and (_FAILED or gaia._OFFLINE):    # no answer a moment ago, for these lists or Gaia's stars
            problems.append(_FAILED or gaia._OFFLINE)
        if problems:                                       # don't wait for the others too
            problems.append(k)
            continue
        if say and not fetched:
            say("looking up the nebula lists (VizieR; up to a minute, once)")
        try:
            have[k] = _fetch_list(k, timeout_s)
            fetched = True
        except (OSError, ValueError, KeyError) as e:
            _FAILED = str(e)
            problems += [_FAILED, k]
    if fetched and path is not None:
        _save(path, {"format": LISTS_FORMAT, "from": "VizieR (CDS, Strasbourg)", "lists": have})
    out = [FieldObject(e["name"], e["type"], e["ra"], e["dec"], *([e["size"]] * 2 if e["size"] else [float("nan")] * 2),
                       source=k, note=e["note"]) for k in kinds for e in have.get(k, [])]
    return out, (f"{', '.join(problems[1:])} not labelled: {problems[0]}" if problems else "")


def _save(path: Path, data: dict) -> None:
    from .events import write_json
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, data)
    except OSError:
        pass                                               # it is fetched again next time


# ============================================================================ asteroids and comets
def _sexagesimal(v: float, digits: int = 0) -> str:
    """'05-35-17', '-05-23-28' as JPL's search wants them (M for minus)."""
    s = round(abs(v) * 3600, digits)
    return f"{'M' if v < 0 else ''}{int(s // 3600):02d}-{int(s % 3600 // 60):02d}-{s % 60:02.0f}"


def _angle(text: str) -> float:
    """'05:26:27.96' or "-07 28'30.3\\"" as a number of its first unit."""
    m = re.fullmatch(r"\s*([+-]?)(\d+)[: ](\d+)[:' ]([\d.]+)\"?\s*", text)
    if m is None:
        raise ValueError(f"not an angle: {text!r}")
    return (-1 if m[1] == "-" else 1) * (int(m[2]) + int(m[3]) / 60 + float(m[4]) / 3600)


def _body(row: list, fields: list) -> FieldObject:
    """One row of JPL's answer. "4 Vesta (A807 FA)" becomes "(4) Vesta"; a comet keeps its designation."""
    at = {f.split(" (")[0]: i for i, f in enumerate(fields)}
    raw = str(row[at["Object name"]]).strip()
    comet = bool(re.match(r"(\d+[PDI]\b|[CPDXAI]/)", raw))
    m = None if comet else re.match(r"(\d+)\s+(.*?)\s*(?:\(([^)]*)\))?$", raw)
    name = raw if comet or m is None else f"({m[1]}) {m[2] or m[3] or ''}".strip()
    mag = _f(row[at["Visual magnitude"]])
    return FieldObject(name, "Com" if comet else "Ast", _angle(row[at["Astrometric RA"]]) * 15, _angle(row[at["Astrometric Dec"]]),
                       mag=mag, source=COMETS if comet else ASTEROIDS, named=name + (f"  mag {mag:.1f}" if math.isfinite(mag) else ""),
                       ra_rate=_f(row[at["RA rate"]]), dec_rate=_f(row[at["Dec rate"]]))


def _nearby(ra: float, dec: float, half_ra: float, half_dec: float, t: dt.datetime, site: dict | None, mag: float) -> dict:
    """The parameters of JPL's search. A rectangle of right ascension is wider in degrees away from the equator."""
    lat, lon = _f((site or {}).get("latitude")), _f((site or {}).get("longitude"))
    where = ({"lat": f"{lat:.1f}", "lon": f"{lon:.1f}", "alt": "0"} if math.isfinite(lat) and math.isfinite(lon) else
             {"mpc-code": GREENWICH})                      # 10 km is near enough for a body that far, and says less of the site
    return {**where, "obs-time": t.astimezone(dt.timezone.utc).strftime("%Y-%m-%d_%H:%M:00"), "mag-required": "true",
            "two-pass": "true", "suppress-first-pass": "true", "vmag-lim": f"{mag:g}",
            "fov-ra-center": _sexagesimal((ra % 360) / 15), "fov-dec-center": _sexagesimal(dec),
            "fov-ra-hwidth": f"{half_ra:.2f}", "fov-dec-hwidth": f"{half_dec:.2f}"}


def moving(ra: float, dec: float, half_ra: float, half_dec: float, t: dt.datetime, site: dict | None = None,
           mag: float = 16.0, cache: str | Path | None = None, timeout_s: float = MOVING_TIMEOUT_S) \
        -> tuple[list[FieldObject], str]:
    """(the asteroids and comets of at least this brightness in a field at time t, or why they aren't known).
    ra, dec: the field's centre; half_ra, half_dec: half its size, in degrees of each coordinate."""
    import urllib.parse
    import urllib.request
    if half_ra > MAX_HALF_DEG or half_dec > MAX_HALF_DEG:
        return [], "asteroids and comets not labelled: the picture is too wide for JPL's search"
    query = _nearby(ra, dec, half_ra, half_dec, t, site, mag)
    path = Path(cache) / f"{hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()[:16]}.json" if cache else None
    d = None
    if path is not None and path.is_file():
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
    if d is None:
        try:
            with urllib.request.urlopen(f"{SB_IDENT}?{urllib.parse.urlencode(query)}", timeout=timeout_s) as r:
                d = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 - offline, busy or a changed answer: a chart without them
            return [], f"asteroids and comets not labelled: JPL's search didn't answer ({type(e).__name__}: {getattr(e, 'reason', e)})"
        d = {k: d.get(k) for k in ("fields_second", "data_second_pass", "warning", "message", "signature")}
        if path is not None and (d["data_second_pass"] or "no matching" in str(d["warning"])):
            _save(path, d)
    try:
        return [_body(r, d["fields_second"]) for r in d.get("data_second_pass") or []], ""
    except (ValueError, KeyError, IndexError, TypeError) as e:
        return [], f"asteroids and comets not labelled: JPL's answer didn't read ({type(e).__name__}: {e})"


def middle_of(combined: str | Path) -> tuple[dt.datetime | None, str, dict | None]:
    """(the middle of the captures behind an integrated picture, or None; why there is none; the site).
    combined: the picture's folder, whose report.json lists the night stacks it was made from."""
    from . import targetheight
    combined = Path(combined)
    try:
        stacks = json.loads(layout.at(combined, "report.json").read_text(encoding="utf-8")).get("stacks") or []
        nights = sorted({str(s["night"]) for s in stacks})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        nights = []
    if not nights:
        return None, "when the frames were taken isn't known", None
    if len(nights) > 1:
        return None, f"the picture is made from {len(nights)} nights, and they stood somewhere else on each", None
    groups = {s.get("group") for s in stacks}
    for folder in sorted(combined.parent.parent.glob(f"{nights[0]}*"), reverse=True):
        try:
            with open(layout.at(folder, "manifest.csv"), newline="", encoding="utf-8") as fh:
                times = [dt.datetime.fromisoformat(r["timestamp"]) for r in csv.DictReader(fh)
                         if r.get("cls") == "light" and r.get("group") in groups and r.get("timestamp")]
        except (OSError, ValueError, KeyError, csv.Error):
            continue
        if times:
            tr = targetheight.of_run(folder)
            first, last = tr.utc(min(times)), tr.utc(max(times))
            site = {"latitude": tr.lat, "longitude": tr.lon} if tr.lat is not None else None
            return first + (last - first) / 2, "", site
    return None, "when the frames were taken isn't known", None


# ============================================================================ all of it, for a chart
def _twice(a: SkyObject, b: SkyObject) -> bool:
    """Whether two lists mean the same nebula: near each other for their size, and of like size."""
    if ("DrkN" == a.type) != ("DrkN" == b.type):
        return False
    sa, sb = (x.maj_arcmin if math.isfinite(x.maj_arcmin) else 0.0 for x in (a, b))
    apart = 60 * _skycat._sep(a.ra, a.dec, b.ra, b.dec)
    if a.type == b.type == "PN":
        return apart < 2 + 0.25 * max(sa, sb)
    return min(sa, sb) > 0 and max(sa, sb) < 4 * min(sa, sb) and apart < 0.3 * max(sa, sb)


def _order(o: SkyObject) -> tuple:
    source = getattr(o, "source", "") or ("named" if o.messier or o.common else "catalogue")
    size = o.maj_arcmin if math.isfinite(o.maj_arcmin) else 0.0
    mag = o.mag if math.isfinite(o.mag) else 99.0
    return (_RANK[source], 0 if o.messier else 1, *((mag, 0.0) if source in (STARS, ASTEROIDS, COMETS) else (-size, mag)))


def in_field(wcs, shape: tuple[int, int], extra: list[SkyObject] = (), max_objects: int = 40) -> list[dict]:
    """skycat.in_field with more lists in it: everything whose centre is in the picture, the most notable first,
    max_objects at most. Named and Messier objects come first, then what was passing, named stars, the NGC's and
    IC's others by size, and the nebula lists by size. An object in two lists keeps its better-known name."""
    h, w = shape
    objs = _skycat.in_field(wcs, shape, max_objects=10 ** 6, min_size_px=MIN_SIZE_PX)
    scale = wcs.scale_arcsec / 60.0
    if extra:
        north, east = wcs.north_deg([w / 2, h / 2]), wcs.east_deg([w / 2, h / 2])
        turn = 1.0 if ((east - north) % 360) < 180 else -1.0
        xy = wcs.world2pix(np.array([[o.ra, o.dec] for o in extra], float))
        ra0, dec0 = wcs.pix2world(np.array([[w / 2, h / 2]], float))[0]
        known = [d["obj"] for d in objs]
        for o, (x, y) in zip(extra, xy, strict=True):
            if not (0 <= x < w and 0 <= y < h) or _skycat._sep(ra0, dec0, o.ra, o.dec) > 80:
                continue                                   # the projection wraps round far from the field
            size = (o.maj_arcmin if math.isfinite(o.maj_arcmin) else 0.0) / scale
            if o.source in NEBULAE and (not MIN_SIZE_PX <= size <= MAX_FIELDS * max(w, h) or any(_twice(o, k) for k in known)):
                continue
            if o.source in NEBULAE:
                known.append(o)
            objs.append({"obj": o, "x": float(x), "y": float(y), "maj_px": size, "min_px": size,
                         "angle_deg": float((north + turn * 0.0) % 360)})
    objs.sort(key=lambda d: _order(d["obj"]))
    return objs[:max_objects]


def gather(wcs, shape: tuple[int, int], kinds, cache: str | Path | None, when: dt.datetime | None = None,
           why_no_time: str = "", site: dict | None = None, mag: float = 16.0,
           say: Callable[[str], None] | None = None) -> tuple[list[FieldObject], list[str]]:
    """(every object of the wanted kinds that may be in the picture, notes on what couldn't be had). when: the
    captures' middle (aware); None leaves asteroids and comets out, for the reason why_no_time gives. say: told
    before a wait for the nebula lists."""
    out: list[FieldObject] = []
    notes = []
    if STARS in kinds:
        out += star_names()
    want = [k for k in NEBULAE if k in kinds]
    if want:
        got, why = nebulae(cache, want, say=say)
        out += got
        notes += [why] if why else []
    bodies = [k for k in (ASTEROIDS, COMETS) if k in kinds]
    if bodies and when is None:
        notes += [f"{' and '.join(bodies)} not labelled: {why_no_time}"] if why_no_time else []
    elif bodies:
        h, w = shape
        edge = wcs.pix2world(np.array([[0, 0], [w, 0], [0, h], [w, h], [w / 2, 0], [w / 2, h], [0, h / 2], [w, h / 2]], float))
        ra0, dec0 = wcs.pix2world(np.array([[w / 2, h / 2]], float))[0]
        half_ra = float(np.max(np.abs((edge[:, 0] - ra0 + 180) % 360 - 180)))
        half_dec = float(np.max(np.abs(edge[:, 1] - dec0)))
        got, why = moving(float(ra0), float(dec0), half_ra, half_dec, when, site, mag, cache)
        out += [o for o in got if o.source in bodies]
        notes += [why] if why else []
    return out, notes


def record(d: dict, factor: float = 1.0) -> dict:
    """An object as report.json keeps it. factor: the chart's pixels to the picture's."""
    o = d["obj"]
    r = {"name": o.designation, "label": o.label, "type": KIND_NAMES.get(o.type, o.kind), "x": round(d["x"] * factor, 1),
         "y": round(d["y"] * factor, 1), "ra_deg": round(o.ra, 3), "dec_deg": round(o.dec, 3)}
    for k, v, n in (("size_arcmin", o.maj_arcmin, 2), ("magnitude", o.mag, 1)):
        if math.isfinite(v):
            r[k] = round(v, n)
    if getattr(o, "source", ""):
        r["list"] = o.source
        if o.note:
            r["note"] = o.note
        if o.source in (ASTEROIDS, COMETS):
            r["approximate"] = True
            speed = math.hypot(_f(o.ra_rate), _f(o.dec_rate))
            if math.isfinite(speed):
                r["motion_arcsec_h"] = round(speed, 1)
    return r


KIND_NAMES = {"*": "star", "Ast": "asteroid", "Com": "comet"}

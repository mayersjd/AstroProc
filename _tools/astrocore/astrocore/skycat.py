"""Deep-sky objects: NGC, IC and Messier (and a few others: Barnard 33, Caldwell objects that
aren't in the NGC/IC ...), from the bundled copy of OpenNGC (data/openngc.csv.gz, CC BY-SA 4.0,
see data/OPENNGC-LICENSE.txt).

* find(name): the object a folder is named after ("M42 - Great Orion Nebula", "NGC 7000",
  "IC434", "Andromeda Galaxy") - its position is a plate solver's starting point.
* in_field(wcs, shape): the objects in a plate-solved picture, for labelling a chart.
* covers(object, width, height): how much of a picture centred on an object its glow takes up.
"""
from __future__ import annotations

import csv
import gzip
import io
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from .values import to_float as _f

DATA = Path(__file__).resolve().parent / "data" / "openngc.csv.gz"

TYPE_NAMES = {
    "G": "galaxy", "GPair": "galaxy pair", "GTrpl": "galaxy triplet", "GGroup": "galaxy group",
    "GCl": "globular cluster", "OCl": "open cluster", "Cl+N": "cluster with nebula", "*Ass": "stellar association",
    "PN": "planetary nebula", "HII": "emission nebula", "EmN": "emission nebula", "Neb": "nebula",
    "RfN": "reflection nebula", "SNR": "supernova remnant", "DrkN": "dark nebula", "Other": "other",
}


@dataclass
class SkyObject:
    name: str                       # "NGC 1976"
    type: str                       # OpenNGC type code (TYPE_NAMES)
    ra: float                       # degrees (J2000)
    dec: float
    maj_arcmin: float = float("nan")
    min_arcmin: float = float("nan")
    pa_deg: float = float("nan")    # position angle of the major axis, east of north
    mag: float = float("nan")
    messier: int = 0
    common: list[str] = field(default_factory=list)

    @property
    def designation(self) -> str:
        """The best-known name: "M 42", else "NGC 1976"."""
        return f"M {self.messier}" if self.messier else self.name

    @property
    def label(self) -> str:
        """For a chart: "M 42 Great Orion Nebula", "NGC 1977", "NGC 2024 Flame Nebula"."""
        return self.designation + (f" {self.common[0]}" if self.common else "")

    @property
    def kind(self) -> str:
        return TYPE_NAMES.get(self.type, self.type)


@lru_cache(maxsize=1)
def catalogue() -> tuple[SkyObject, ...]:
    with gzip.open(DATA, "rb") as g:
        text = g.read().decode("utf-8")
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        out.append(SkyObject(r["name"], r["type"], float(r["ra"]), float(r["dec"]), _f(r["maj_arcmin"]),
                             _f(r["min_arcmin"]), _f(r["pa_deg"]), _f(r["mag"]),
                             int(r["messier"]) if r["messier"] else 0,
                             [c.strip() for c in r["common"].split(",") if c.strip()]))
    return tuple(out)


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


@lru_cache(maxsize=1)
def _index() -> tuple[dict, dict, list]:
    by_name, by_m, commons = {_key(SAMPLE.name): SAMPLE}, {}, []
    for o in catalogue():
        by_name.setdefault(_key(o.name), o)
        if o.messier:
            by_m.setdefault(o.messier, o)
        for c in o.common:
            commons.append((_key(c), o))
    commons.sort(key=lambda kv: -len(kv[0]))          # longest common name first ("Little Dumbbell" before "Dumbbell")
    return by_name, by_m, commons


# The sample library's nebula (sample_data/make_sample_data.py): made up, but in a real star field, so its folder's
# name tells the plate solver where to look (#1425). It isn't in the catalogue: charts and the planner don't list it
SAMPLE = SkyObject("NGC 9999", "HII", 105.0, 35.0, common=["Sample Nebula"])

_DESIG = re.compile(r"^\s*(messier|m|ngc|ic|barnard|b|caldwell|c|cl|melotte|mel|collinder|col|ced|vdb|sh2)\s*[-_ ]?\s*(\d+)\s*([a-z]?)\b", re.I)


SHORT = {"barnard": "b", "caldwell": "c", "melotte": "mel", "collinder": "col"}      # a catalogue's full name (#1510)


def find(name: str) -> SkyObject | None:
    """The object a name (typically a target folder's) refers to: a designation at its start
    (M42, M 42, NGC7000, IC 434, B33, UGC 5470 ...), else a common name inside it (Andromeda Galaxy,
    "Horsehead"). None if nothing matches."""
    if not name:
        return None
    by_name, by_m, commons = _index()
    whole = by_name.get(_key(name))              # exactly a catalogue name, of any kind: "ESO097-013", "IC0080 NED02" (#1468)
    if whole:
        return whole
    m = _DESIG.match(name)
    if m:
        cat, num, suffix = SHORT.get(m.group(1).lower(), m.group(1).lower()), int(m.group(2)), m.group(3).upper()
        if cat in ("m", "messier"):
            o = by_m.get(num)
            if o:
                return o
        else:
            o = by_name.get(_key(f"{cat}{num}{suffix}")) or by_name.get(_key(f"{cat}{num}"))
            if o:
                return o
    words = name.split()
    for n in range(len(words) - 1, 0, -1):       # one with more behind it: "UGC 5470 Leo I"
        o = by_name.get(_key(" ".join(words[:n])))
        if o:
            return o
    k = _key(name)
    for ck, o in commons:
        if len(ck) >= 5 and ck in k:
            return o
    return None


# What glows over all of its catalogued size. Not a supernova remnant, mostly threads with sky between them,
# nor a cluster of stars alone.
GLOWS = frozenset({"G", "HII", "EmN", "Neb", "RfN", "Cl+N"})


def covers(o: SkyObject | None, w_arcmin: float, h_arcmin: float) -> float:
    """The least share (0 to 1) of a picture this wide and high, centred on the object, that its catalogued
    ellipse takes up, whichever way the camera was turned (0 for an object without a glow or a known size)."""
    if o is None or o.type not in GLOWS or not (o.maj_arcmin > 0 and w_arcmin > 0 and h_arcmin > 0):
        return 0.0
    a = o.maj_arcmin / 2
    b = o.min_arcmin / 2 if o.min_arcmin > 0 else a
    y, x = np.mgrid[-0.5:0.5:41j, -0.5:0.5:41j]
    x, y = x * w_arcmin, y * h_arcmin
    turns = np.radians(np.arange(0, 180, 10))
    return min(float(np.mean((x * math.cos(t) + y * math.sin(t)) ** 2 / a ** 2
                             + (y * math.cos(t) - x * math.sin(t)) ** 2 / b ** 2 <= 1)) for t in turns)


def _priority(o: SkyObject, scale_arcmin_px: float) -> tuple:
    size_px = (o.maj_arcmin if math.isfinite(o.maj_arcmin) else 0.0) / max(scale_arcmin_px, 1e-9)
    return (0 if o.messier else 1, 0 if o.common else 1, -min(size_px, 2000),
            o.mag if math.isfinite(o.mag) else 99.0)


def in_field(wcs, shape: tuple[int, int], max_objects: int = 40, min_size_px: float = 6.0,
             margin_px: float = 0.0) -> list[dict]:
    """Objects whose centre lies in the picture (x right, y down, full-resolution pixels of
    `wcs`), most notable first: Messier objects, named ones, then larger and brighter ones.
    Galaxies smaller than min_size_px on the picture are left out unless they have a name or
    Messier number. Each: {"obj", "x", "y", "maj_px", "min_px", "angle_deg"} where angle_deg is
    the major axis' direction on the picture (counter-clockwise from +x)."""
    h, w = shape
    corners = wcs.pix2world(np.array([[0, 0], [w, 0], [0, h], [w, h], [w / 2, h / 2]], float))
    ra0, dec0 = corners[4]
    radius = max(_sep(ra0, dec0, r, d) for r, d in corners[:4]) + 1.0     # degrees, generous
    cand = [o for o in catalogue() if abs(o.dec - dec0) <= radius and _sep(ra0, dec0, o.ra, o.dec) <= radius]
    if not cand:
        return []
    xy = wcs.world2pix(np.array([[o.ra, o.dec] for o in cand]))
    scale = wcs.scale_arcsec / 60.0
    north = wcs.north_deg([w / 2, h / 2])
    east = wcs.east_deg([w / 2, h / 2])
    turn = 1.0 if ((east - north) % 360) < 180 else -1.0       # east counter-clockwise from north (sky as seen)
    out = []
    for o, (x, y) in zip(cand, xy, strict=True):
        if -margin_px <= x < w + margin_px and -margin_px <= y < h + margin_px:
            d = _placed(o, x, y, scale, north, turn, min_size_px)
            if d is not None:
                out.append(d)
    out.sort(key=lambda d: _priority(d["obj"], scale))
    return out[:max_objects]


def _placed(o, x: float, y: float, scale: float, north: float, turn: float, min_size_px: float) -> dict | None:
    """An object on the picture: its size (pixels) and the major axis' direction; None for a galaxy smaller
    than min_size_px that has neither a name nor a Messier number."""
    maj = o.maj_arcmin / scale if math.isfinite(o.maj_arcmin) else 0.0
    mn = (o.min_arcmin / scale if math.isfinite(o.min_arcmin) else maj)
    if maj < min_size_px and not (o.messier or o.common):
        return None
    pa = o.pa_deg if math.isfinite(o.pa_deg) else 0.0
    return {"obj": o, "x": float(x), "y": float(y), "maj_px": float(maj), "min_px": float(mn),
            "angle_deg": float((north + turn * pa) % 360)}


def _sep(ra1, dec1, ra2, dec2) -> float:
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))

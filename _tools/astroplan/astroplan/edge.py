"""Second and third contact with the Moon's real edge, and what they mean for the eyes.

The Moon's edge has mountains and valleys, so totality begins and ends up to several seconds away from the
times of a smooth Moon. astrocore.lunarlimb works out both from NASA's map of the Moon's heights. The real
edge's times are the ones to expect; the times for the eyes go by both edges, whichever is the more careful:

    glasses off   at the later of the two second contacts
    glasses on    a few seconds before the earlier of the two third contacts

Where only one of the edges gives totality, close to the limit of the path, there is no safe moment.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
from astrocore import lunarlimb as LL
from astrocore import sunmoon as SM

NEAR = 0.97                 # a partial eclipse of at least this magnitude may be total with the real edge
BEAD_SPOTS = 4              # Baily's beads: the last sunlight in this many separate spots or more...
BEAD_ARC_DEG = 30.0         # ...along no more of the Moon's edge than this (a wider crescent's tips break up too)
BEAD_SEARCH_S = 20.0        # how far from totality to look for them
EYES_S = 5                  # glasses back on this long before totality ends (s)
EYES_LEAST_S = 20           # with less totality than this (s), the plan never says to take them off


@dataclass
class Edge:
    """An eclipse's second and third contact at one place."""
    kind: str               # the edge the times are for: "real" or "smooth"
    c2: dt.datetime | None  # None: no totality, or no whole ring
    c3: dt.datetime | None
    safe_c2: dt.datetime | None = None   # totality by both edges, from here...
    safe_c3: dt.datetime | None = None   # ...to here (None: at no moment)
    beads_before_s: float = 0.0          # Baily's beads this long before c2
    beads_after_s: float = 0.0           # and after c3

    @property
    def seconds(self) -> float | None:
        return (self.c3 - self.c2).total_seconds() if self.c2 and self.c3 else None

    @property
    def safe_seconds(self) -> float:
        return (self.safe_c3 - self.safe_c2).total_seconds() if self.safe_c2 and self.safe_c3 else 0.0


def covered(t: dt.datetime) -> bool:
    """Whether the real edge can be worked out for the solar eclipse around t (those of 1980 to 2060)."""
    return LL.moon_shift(t) != (0.0, 0.0)


def worth_it(lc: dict) -> bool:
    """Whether there may be totality or a whole ring at the place (lc: sunmoon.local_circumstances)."""
    return lc["max"] is not None and (lc["C2"] is not None or lc["magnitude"] >= NEAR)


def _spots(lit: np.ndarray) -> int:
    """How many separate stretches of the Moon's edge show sunlight."""
    return int(np.count_nonzero(lit & ~np.roll(lit, 1)))


def _beads_s(contact: dt.datetime, way: int, lat: float, lon: float, h: float) -> float:
    """How long before second contact (way -1) or after third (way 1) Baily's beads can be seen (s)."""
    limb = LL.profile(contact, lat, lon, h)
    longest = 0.0
    for s in np.arange(0.5, BEAD_SEARCH_S + 0.1, 0.5):
        c = LL.circumstances(contact + dt.timedelta(seconds=float(way * s)), lat, lon, h)
        lit = LL.exposed(c, limb) > 0
        if lit.mean() * 360 > BEAD_ARC_DEG:
            break
        if _spots(lit) >= BEAD_SPOTS:
            longest = float(s)
    return longest


def contacts(lc: dict, lat: float, lon: float, h: float = 0.0) -> Edge:
    """Second and third contact at a place with the Moon's real edge, or a smooth Moon's outside the years
    that the edge is known for. lc: sunmoon.local_circumstances for that place."""
    smooth = Edge("smooth", lc["C2"], lc["C3"], lc["C2"], lc["C3"])
    if not worth_it(lc) or not covered(lc["max"]):
        return smooth
    real = LL.contacts(None, lat, lon, h, mean=lc)
    c2, c3 = (real["C2"], real["C3"]) if real["C2"] and real["C3"] else (None, None)
    out = Edge("real", c2, c3)
    if c2 and lc["C2"]:
        a, b = max(c2, lc["C2"]), min(c3, lc["C3"])
        if a < b:
            out.safe_c2, out.safe_c3 = a, b
    at = SM.circumstances(lc["max"], lat, lon, h)
    if c2 and at["sd_moon_deg"] >= at["sd_sun_deg"]:
        out.beads_before_s = _beads_s(c2, -1, lat, lon, h)
        out.beads_after_s = _beads_s(c3, 1, lat, lon, h)
    return out

"""The Moon's real limb: its mountains and valleys in profile, as seen from a site.

A total eclipse doesn't end evenly along the Moon's edge. Sunlight goes on through the valleys (Baily's
beads) and is cut off early by the mountains, so the contacts come seconds away from those of a smooth Moon.

data/moon_limb.xz holds the part of NASA's LOLA elevation map that can be on the limb during a solar eclipse
(`dev/make_moon_limb.py` makes it; see DATA-CREDITS.md). For a time and a site, `profile` looks at the
Moon from there: at each position angle it takes the highest point against the sky, whether that
lies on the 90 degree circle, in front of it or behind it.

  limb = profile(t, lat, lon, h)            the limb's radius (degrees) at each position angle
  c = circumstances(t, lat, lon, h)         sunmoon's, with the Moon put right for that eclipse (below)
  exposed(c, limb)                          how far the Sun's edge stands above the limb there
  contacts(day_start, lat, lon, h)          second and third contact with the real limb

Position angles are about the Moon's centre, from north through east, as in sunmoon.

sunmoon's Moon can be a few arcseconds out, as much as the mountains are high. The error hardly changes during
an eclipse, so data/eclipse_moon.csv holds it for every solar eclipse from 1980 to 2060, worked out from JPL
Horizons (`dev/make_moon_limb.py --positions`), and `circumstances` takes it out. No network is needed.
"""
from __future__ import annotations

import datetime as dt
import lzma
import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import sunmoon as sm

DATA = Path(__file__).resolve().parent / "data" / "moon_limb.xz"
POSITIONS = DATA.with_name("eclipse_moon.csv")
RADIUS_KM = 1737.4          # the map's heights are from this sphere
PPD = 16                    # map pixels per degree
STEP_M = 20.0               # metres per count
LIB_LON, LIB_LAT = 9.0, 3.0   # largest librations the strip covers (a solar eclipse: 8 and 2.7, seen from the ground)
REACH = 6.0                 # degrees to either side of the 90 degree circle that a mountain can still show over it
PA_STEP = 0.05              # degrees between the limb's position angles (0.8 km on the Moon)


class Limb(NamedTuple):
    pa: np.ndarray          # position angles, degrees
    radius: np.ndarray      # angular distance of the limb from the Moon's centre, degrees


def strip_mask(ppd: int = PPD) -> np.ndarray:
    """The pixels of a (180 ppd, 360 ppd) map, longitude 0 to 360 east, that can be on or near the limb."""
    lat = np.radians(90 - (np.arange(180 * ppd) + 0.5) / ppd)[:, None]
    lon = np.radians((np.arange(360 * ppd) + 0.5) / ppd)[None]
    keep = np.zeros((180 * ppd, 360 * ppd), bool)
    s = math.sin(math.radians(REACH + 0.5))
    for b in np.radians((-LIB_LAT, 0, LIB_LAT)):
        near = np.zeros_like(keep)
        # the observer's longitude sweeps the libration: a point is near the limb for some longitude in
        # between when the sine of its height over the limb plane changes sign or is small at either end
        z = [np.sin(lat) * math.sin(b) + np.cos(lat) * math.cos(b) * np.cos(lon - math.radians(x))
             for x in np.linspace(-LIB_LON, LIB_LON, 10)]
        for v in z:
            near |= np.abs(v) < s
        keep |= near
    return keep


def encode(heights_m: np.ndarray) -> bytes:
    """The strip of a height map (metres, layout as in strip_mask) as the data file's bytes."""
    m = strip_mask(heights_m.shape[0] // 180)
    q = np.where(m, np.round(heights_m / STEP_M), 0).astype(np.int16)
    d = np.diff(q, axis=1, prepend=0).astype("<i2")                # neighbours are alike: packs smaller
    b = np.frombuffer(d.tobytes(), np.uint8).reshape(-1, 2)
    return lzma.compress(b[:, 0].tobytes() + b[:, 1].tobytes(), preset=9 | lzma.PRESET_EXTREME)


@lru_cache(1)
def _map() -> np.ndarray:
    """Heights in km, with a column more at either side so that longitude wraps."""
    raw = np.frombuffer(lzma.decompress(DATA.read_bytes()), np.uint8)
    n = raw.size // 2
    d = np.stack([raw[:n], raw[n:]], -1).reshape(-1, 2).tobytes()
    q = np.cumsum(np.frombuffer(d, "<i2").reshape(180 * PPD, 360 * PPD), axis=1, dtype=np.int32)
    h = (q * (STEP_M / 1000)).astype(np.float32)
    return np.hstack([h[:, -1:], h, h[:, :1]])


def _height(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    """Height (km) at selenographic points, between the map's pixels."""
    z = _map()
    y = np.clip((90 - lat_deg) * PPD - 0.5, 0, z.shape[0] - 1.001)
    x = (lon_deg % 360) * PPD + 0.5
    i, j = y.astype(np.int32), x.astype(np.int32)
    fy, fx = (y - i).astype(np.float32), (x - j).astype(np.float32)
    return ((1 - fy) * ((1 - fx) * z[i, j] + fx * z[i, j + 1])
            + fy * ((1 - fx) * z[i + 1, j] + fx * z[i + 1, j + 1]))


def _sky_axes(ra_deg: float, dec_deg: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Unit vectors toward a point of the sky, and north and east there."""
    a, d = math.radians(ra_deg), math.radians(dec_deg)
    to = np.array([math.cos(d) * math.cos(a), math.cos(d) * math.sin(a), math.sin(d)])
    north = np.array([-math.sin(d) * math.cos(a), -math.sin(d) * math.sin(a), math.cos(d)])
    return to, north, np.array([-math.sin(a), math.cos(a), 0.0])


def _body_axes(t) -> np.ndarray:
    """The Moon's axes (rows: longitude 0, longitude 90 east, north pole) in the equatorial frame."""
    m = sm.moon_disc(t)
    to, north, east = _sky_axes(m["ra"], m["dec"])
    b, p, lib = (math.radians(m[k]) for k in ("libration_lat_deg", "P_deg", "libration_lon_deg"))
    pole = math.cos(b) * (math.cos(p) * north + math.sin(p) * east) - math.sin(b) * to
    front = -to - math.sin(b) * pole                              # the equator below the Earth, at longitude lib
    front /= np.linalg.norm(front)
    side = np.cross(pole, front)
    return np.stack([math.cos(lib) * front - math.sin(lib) * side, math.sin(lib) * front + math.cos(lib) * side, pole])


def profile(t, lat: float, lon: float, height_m: float = 0.0, pa: np.ndarray | None = None) -> Limb:
    """The Moon's limb at time t (UTC) seen from a site, at the given position angles (default: all round)."""
    pa = np.arange(0, 360, PA_STEP) if pa is None else np.asarray(pa, np.float64)
    ra, dec, dist = sm.positions(t, lat, lon, height_m)["moon"]
    axes = _body_axes(t)
    to, north, east = _sky_axes(ra, dec)
    d = np.radians(np.arange(-REACH, REACH + 1e-9, 0.5 / PPD))   # toward the observer from the 90 degree circle
    out = np.empty(pa.size)
    a = np.radians(pa)
    for k in range(0, pa.size, 1200):                            # in pieces: a few MB at a time
        edge = np.cos(a[k:k + 1200])[:, None] * north + np.sin(a[k:k + 1200])[:, None] * east
        v = (np.cos(d)[None, :, None] * edge[:, None, :] - np.sin(d)[None, :, None] * to) @ axes.T
        r = RADIUS_KM + _height(np.degrees(np.arcsin(np.clip(v[..., 2], -1, 1))), np.degrees(np.arctan2(v[..., 1], v[..., 0])))
        out[k:k + 1200] = np.arctan2(r * np.cos(d), dist - r * np.sin(d)).max(1)
    return Limb(pa, np.degrees(out))


@lru_cache(1)
def _positions() -> list[tuple[dt.datetime, float, float]]:
    rows = []
    for line in POSITIONS.read_text(encoding="ascii").splitlines():
        if line and line[0].isdigit():
            t, e, n = line.split(",")
            rows.append((dt.datetime.fromisoformat(t), float(e) / 3600, float(n) / 3600))
    return rows


def moon_shift(t) -> tuple[float, float]:
    """What to add to sunmoon's Moon, relative to its Sun, in the solar eclipse around time t: degrees to the
    east and to the north. (0, 0) outside the eclipses in the table."""
    for when, east, north in _positions():
        if abs((t - when).total_seconds()) < 12 * 3600:
            return east, north
    return 0.0, 0.0


def circumstances(t, lat: float, lon: float, height_m: float = 0.0) -> dict:
    """sunmoon.circumstances with the Moon's place corrected (moon_shift)."""
    c = sm.circumstances(t, lat, lon, height_m)
    east, north = moon_shift(t)
    pa = math.radians(c["pa_deg"])
    x, y = c["sep_deg"] * math.sin(pa) + east, c["sep_deg"] * math.cos(pa) + north
    return {**c, "sep_deg": math.hypot(x, y), "pa_deg": math.degrees(math.atan2(x, y)) % 360}


def exposed(c: dict, limb: Limb, sun_extra_deg: float = 0.0) -> np.ndarray:
    """How far (degrees) the Sun's edge stands above the Moon's limb at each of its position angles: sunlight
    shows where it is positive. c: from circumstances. sun_extra_deg widens the Sun's radius."""
    rs = c["sd_sun_deg"] + sun_extra_deg
    a = np.radians(limb.pa - c["pa_deg"] - 180)                  # the Sun seen from the Moon: the other way round
    across = c["sep_deg"] * np.sin(a)
    edge = c["sep_deg"] * np.cos(a) + np.sqrt(np.maximum(rs * rs - across * across, 0))
    return np.where(np.abs(across) < rs, edge, -np.inf) - limb.radius


def contacts(day_start, lat: float, lon: float, height_m: float = 0.0, hours: float = 24.0,
             mean: dict | None = None, sun_extra_deg: float = 0.0, window_s: float = 60.0) -> dict:
    """The middle of the eclipse ("max") and second and third contact (UTC) with the Moon's real limb and place:
    for a total eclipse when the last bead goes out and the first one shows, for an annular one when
    the ring closes and breaks. None where there is no eclipse, or no moment of totality or of a whole ring.
    mean: sunmoon.local_circumstances, if already worked out; window_s: how far from its contacts to look."""
    mean = mean or sm.local_circumstances(day_start, lat, lon, height_m, hours)
    out = {"max": None, "C2": None, "C3": None}
    if mean["max"] is None:
        return out
    t0 = mean["max"]

    def at(s):
        return circumstances(t0 + dt.timedelta(seconds=float(s)), lat, lon, height_m)

    s_mid = sm._golden_min(lambda s: at(s)["sep_deg"], -120.0, 120.0)
    mid = at(s_mid)
    out["max"] = t0 + dt.timedelta(seconds=s_mid)
    total = mid["sd_moon_deg"] >= mid["sd_sun_deg"]
    half = 0.5 * (mean["C3"] - mean["C2"]).total_seconds() if mean["C2"] and mean["C3"] else 0.0

    def inside(s, limb):                                         # totality, or the whole ring
        e = exposed(at(s), limb, sun_extra_deg)
        return e.max() <= 0 if total else e.min() > 0

    for name, way in (("C2", -1), ("C3", 1)):
        limb = profile(t0 + dt.timedelta(seconds=s_mid + way * half), lat, lon, height_m)
        lo, hi = s_mid, s_mid + way * (half + window_s)
        if not inside(lo, limb) or inside(hi, limb):
            continue
        while abs(hi - lo) > 0.02:
            m = 0.5 * (lo + hi)
            lo, hi = (m, hi) if inside(m, limb) else (lo, m)
        out[name] = t0 + dt.timedelta(seconds=0.5 * (lo + hi))
    return out

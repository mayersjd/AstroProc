"""The path of a solar eclipse over the Earth: where the Moon's shadow falls, minute by minute.

The Moon's shadow is a cone around the line from the Sun's centre through the Moon's. Where that line meets the
Earth is the centre line; the edge of the cone draws the limits of the path. Both are worked out here from the
Sun's and the Moon's places in astrocore.sunmoon, on the ellipsoid of the maps (WGS 84) at sea level, for a smooth
Moon. Everything works offline.

    axis(t)            the shadow at one moment
    centre(ax)         where its middle falls: latitude, longitude; None when it misses the Earth
    limits(t, ax)      the northern and southern limit at that moment
    path(day)          the whole path: when it begins and ends, and the points along it
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np
from astrocore import sunmoon as SM

A, F = SM.EARTH_A_KM, SM.EARTH_F
SPREAD_S = 5.0              # a limit is where the shadow's edge neither nears nor leaves the ground: looked at over 2 of these
AROUND = 240                # how many directions round the shadow's edge are tried first
SEARCH_H = 4.0              # the shadow's middle touches the Earth within this of the greatest eclipse


@dataclass
class Axis:
    """The Moon's shadow at one moment. Vectors are in km from the Earth's centre, x and y in the equator."""
    t: dt.datetime
    moon: np.ndarray        # where the Moon is
    along: np.ndarray       # the way the shadow points, a unit vector from the Sun to the Moon
    apex_km: float          # how far beyond the Moon the cone of the full shadow ends
    slope: float            # the sine of the cone's half angle
    gst: float              # Greenwich sidereal time (deg)


def vector(ra: float, dec: float, r: float) -> np.ndarray:
    a, d = math.radians(ra), math.radians(dec)
    return r * np.array([math.cos(d) * math.cos(a), math.cos(d) * math.sin(a), math.sin(d)])


def axis(t: dt.datetime) -> Axis:
    g = SM.geocentric(t)
    (ra_m, de_m, r_m), (ra_s, de_s, r_s) = g["moon"], g["sun"]
    east, north = SM.eclipse_moon_shift(t)               # to where JPL has the Moon in this eclipse
    moon = vector(ra_m + east / math.cos(math.radians(de_m)), de_m + north, r_m)
    sun = vector(ra_s, de_s, r_s)
    d = moon - sun
    dist = float(np.linalg.norm(d))
    k = SM.K_UMBRAL * A
    slope = (SM.SUN_RADIUS_KM - k) / dist
    return Axis(t, moon, d / dist, k / slope, slope, SM.positions(t, 0.0, 0.0)["lst"])


def _onto_earth(p: np.ndarray, way: np.ndarray) -> np.ndarray:
    """Where lines (a point and a direction each, n x 3) first meet the Earth; NaN where one misses it."""
    squash = np.array([1.0, 1.0, 1.0 / (1.0 - F)])       # makes the ellipsoid a ball
    q, w = p * squash, way * squash
    a, b, c = (w * w).sum(-1), (q * w).sum(-1), (q * q).sum(-1) - A * A
    disc = b * b - a * c
    with np.errstate(invalid="ignore"):
        s = (-b - np.sqrt(np.where(disc >= 0, disc, np.nan))) / a
    return p + s[..., None] * way


def to_place(v: np.ndarray, gst: float) -> tuple[np.ndarray, np.ndarray]:
    """Latitude and longitude (deg, east positive) of points on the ellipsoid."""
    lat = np.degrees(np.arctan2(v[..., 2], (1 - F) ** 2 * np.hypot(v[..., 0], v[..., 1])))
    lon = (np.degrees(np.arctan2(v[..., 1], v[..., 0])) - gst + 180) % 360 - 180
    return lat, lon


def to_vector(lat, lon, gst: float = 0.0) -> np.ndarray:
    """The other way: sea level at a latitude and longitude, in km (with gst 0, turning with the Earth)."""
    la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float) + gst)
    e2 = F * (2 - F)
    n = A / np.sqrt(1 - e2 * np.sin(la) ** 2)
    return np.stack([n * np.cos(la) * np.cos(lo), n * np.cos(la) * np.sin(lo), n * (1 - e2) * np.sin(la)], axis=-1)


def centre(ax: Axis) -> tuple[float, float] | None:
    """Where the middle of the shadow falls."""
    hit = _onto_earth(ax.moon[None], ax.along[None])[0]
    if np.isnan(hit[0]):
        return None
    lat, lon = to_place(hit, ax.gst)
    return float(lat), float(lon)


def outside(ax: Axis, p: np.ndarray) -> np.ndarray:
    """How far points are outside the shadow (km2: distance from its middle squared, less its radius squared)."""
    v = p - ax.moon
    s = v @ ax.along
    away = (v * v).sum(-1) - s * s
    r = (ax.apex_km - s) * ax.slope / math.sqrt(1 - ax.slope ** 2)
    return away - r * r


def _edge(ax: Axis, q: np.ndarray) -> np.ndarray:
    """Where the shadow's edge meets the ground, in directions q round its middle (radians from north in the plane
    across the shadow, through east)."""
    pole = np.array([0.0, 0.0, 1.0])
    north = pole - (pole @ ax.along) * ax.along
    north /= np.linalg.norm(north)
    east = np.cross(ax.along, north)
    side = np.cos(q)[:, None] * north + np.sin(q)[:, None] * east
    cos = math.sqrt(1 - ax.slope ** 2)
    ways = cos * ax.along - ax.slope * side
    return _onto_earth(np.broadcast_to(ax.moon + ax.apex_km * ax.along, ways.shape), ways)


def turn(p: np.ndarray, deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.stack([c * p[..., 0] - s * p[..., 1], s * p[..., 0] + c * p[..., 1], p[..., 2]], axis=-1)


def limits(t: dt.datetime, ax: Axis | None = None) -> tuple[tuple[float, float] | None, tuple[float, float] | None]:
    """The points of the northern and southern limit where the eclipse is greatest at t. There the edge of the shadow
    only touches the ground: it neither comes nearer nor leaves."""
    ax = ax or axis(t)
    before, after = axis(t - dt.timedelta(seconds=SPREAD_S)), axis(t + dt.timedelta(seconds=SPREAD_S))

    def leaving(q: np.ndarray) -> np.ndarray:
        p = _edge(ax, q)
        return (outside(after, turn(p, after.gst - ax.gst)) - outside(before, turn(p, before.gst - ax.gst)))

    q = np.linspace(0, 2 * math.pi, AROUND + 1)
    g = leaving(q)
    found = []
    for i in np.nonzero(np.signbit(g[:-1]) != np.signbit(g[1:]))[0]:
        if np.isnan(g[i]) or np.isnan(g[i + 1]):
            continue
        lo, hi, glo = q[i], q[i + 1], g[i]
        for _ in range(30):
            mid = (lo + hi) / 2
            gm = leaving(np.array([mid]))[0]
            lo, hi, glo = (mid, hi, gm) if np.signbit(gm) == np.signbit(glo) else (lo, mid, glo)
        p = _edge(ax, np.array([(lo + hi) / 2]))[0]
        if not np.isnan(p[0]):
            lat, lon = to_place(p, ax.gst)
            r_side = 1.0 if (ax.apex_km - (p - ax.moon) @ ax.along) > 0 else -1.0     # past the cone's end sides swap
            found.append((r_side * math.cos((lo + hi) / 2), (float(lat), float(lon))))
    north = max((f for f in found if f[0] > 0), default=None)
    south = min((f for f in found if f[0] <= 0), default=None)
    return (north[1] if north else None), (south[1] if south else None)


# ============================================================================ the whole path
@dataclass
class Path:
    """An eclipse's path. Each line is a list of (time, latitude, longitude), a minute or less apart."""
    middle: dt.datetime                 # the greatest eclipse: the shadow's middle nearest the Earth's
    centre: list
    north: list
    south: list

    @property
    def lines(self) -> dict[str, list]:
        return {"centre": self.centre, "north": self.north, "south": self.south}


def _line(where, middle: dt.datetime, step_s: float) -> list:
    """The points `where(t)` gives, from the first moment it gives one to the last, both to a tenth of a second."""
    n = int(SEARCH_H * 3600 / step_s)
    got = {k: where(middle + dt.timedelta(seconds=k * step_s)) for k in range(-n, n + 1)}
    ks = [k for k, p in got.items() if p]
    if not ks:
        return []

    def end(inside: int, outside: int) -> tuple:
        a, b = inside * step_s, outside * step_s
        at = got[inside]
        for _ in range(12):
            m = (a + b) / 2
            p = where(middle + dt.timedelta(seconds=m))
            a, b, at = (m, b, p) if p else (a, m, at)
        return (middle + dt.timedelta(seconds=a), *at)

    return [end(ks[0], ks[0] - 1), *((middle + dt.timedelta(seconds=k * step_s), *got[k]) for k in ks if got[k]),
            end(ks[-1], ks[-1] + 1)]


def path(middle: dt.datetime, step_s: float = 60.0) -> Path:
    """The path of the solar eclipse whose greatest moment is `middle` (sunmoon.solar_eclipse). A line is empty when
    the shadow misses the Earth there: a partial eclipse has none."""
    ends: dict[dt.datetime, tuple] = {}

    def both(t):
        if t not in ends:
            ends[t] = limits(t)
        return ends[t]
    return Path(middle, _line(lambda t: centre(axis(t)), middle, step_s), _line(lambda t: both(t)[0], middle, step_s),
                _line(lambda t: both(t)[1], middle, step_s))


def _arc_km(chord: np.ndarray) -> np.ndarray:
    """The way over the ground for a straight distance through the Earth."""
    return 2 * SM.EARTH_A_KM * np.arcsin(np.minimum(np.asarray(chord) / (2 * SM.EARTH_A_KM), 1.0))


def distance(lat: float, lon: float, line: list) -> tuple[float, float, float]:
    """How far a place is from a line (km, over the ground), and the latitude and longitude of the line's nearest point."""
    p = to_vector(lat, lon)
    pts = to_vector([q[1] for q in line], [q[2] for q in line])
    a, d = pts[:-1], np.diff(pts, axis=0)
    long = (d * d).sum(-1)
    f = np.clip(((p - a) * d).sum(-1) / np.where(long > 0, long, 1.0), 0.0, 1.0)
    near = a + f[:, None] * d
    away = np.linalg.norm(near - p, axis=1)
    i = int(np.argmin(away))
    la, lo = to_place(near[i] * (A / np.linalg.norm(near[i])), 0.0)       # a chord's middle lies under the ground
    return float(_arc_km(away[i])), float(la), float(lo)


def bearing(lat: float, lon: float, to_lat: float, to_lon: float) -> float:
    """The direction (deg from north through east) from one place to another."""
    la, lb, d = math.radians(lat), math.radians(to_lat), math.radians(to_lon - lon)
    return math.degrees(math.atan2(math.sin(d) * math.cos(lb),
                                   math.cos(la) * math.sin(lb) - math.sin(la) * math.cos(lb) * math.cos(d))) % 360

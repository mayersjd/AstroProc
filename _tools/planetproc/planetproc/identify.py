"""Which planet a capture shows, when no folder or file name says: from the capture time and the disc.

The capture time rules out the planets that couldn't be imaged then: those too close to the Sun and,
with a saved site, those below the horizon. The disc rules out the rest by its size (with the gear's
image scale) and its shape: Saturn's rings, and the phase Venus and Mercury show on that date. A planet
is named only when exactly one is left; otherwise the capture stays "Unknown" and the record says which
planets were left and why the others were ruled out.

Positions, sizes and phases are astrocore's built-in ephemeris (astrocore.planets), so this works
offline; they are within a few arcseconds of JPL Horizons, far finer than what is compared here.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from astrocore import planets as P

MIN_ELONGATION_DEG = 5.0    # closer to the Sun than this, a planet isn't imaged (Venus is, near this)
MIN_ALTITUDE_DEG = 0.0      # with a saved site: below the horizon, it isn't the planet
SIZE_TOLERANCE = 0.15       # measured / expected extent within this: the size fits (the gear check allows 10 %)
MIN_SHAPE_PX = 15           # smaller discs are too blurred for their shape to say anything
SHAPE_TOLERANCE = (0.15, 0.25)   # the shape's tolerance for discs of 30 px or more, and smaller ones
OPEN_RINGS_DEG = 10.0       # Saturn's rings tilted less than this: too thin to tell by shape (gearcheck's value)
MIN_SYMMETRY = 0.85         # a disc lit ROUND_LIT or more, or Saturn, overlaps itself turned half round by
                            # more than this (0.93 at 85 % lit, 1 whole); 70 % lit gives 0.84, half lit 0.7
ROUND_LIT = 0.85            # lit at least this: whole enough to be point-symmetric
UNKNOWN = (None, "", "Unknown", "unknown")


def is_unknown(planet) -> bool:
    return planet in UNKNOWN


def _angle(a, b) -> float:
    """The angle between two vectors, deg."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return math.degrees(math.acos(max(-1.0, min(1.0, dot / (na * nb)))))


def sky(planet: str, t: dt.datetime) -> dict:
    """Where the planet is at t (UTC): its distance from the Sun in the sky (elongation, deg), the
    share of its disc that is lit (phase angle, deg; lit 0..1), its equatorial diameter (arcsec) and
    its RA and Dec (J2000, deg)."""
    T = (P.jd(t) - 2451545.0) / 36525.0
    p, e = P.helio(planet, T), P.helio("Earth", T)
    g = tuple(p[i] - e[i] for i in range(3))                  # Earth -> planet
    sun = tuple(-x for x in e)                                # Earth -> Sun
    phase = _angle(p, g)                                      # at the planet, between the Sun's and our view
    b = P.builtin(planet, t)
    return {"elongation": _angle(g, sun), "phase_angle": phase, "lit": (1 + math.cos(math.radians(phase))) / 2,
            "ang_diam": b["ang_diam"], "ra": b["ra"], "dec": b["dec"]}


def phase_deg(planet: str | None, when) -> float | None:
    """The planet's phase angle (deg; 0: fully lit) at a time (UTC: a datetime, or ISO text with or without a
    time of day); None without a time or for a planet the ephemeris doesn't know."""
    try:
        t = when if isinstance(when, dt.datetime) else dt.datetime.strptime(str(when)[:10], "%Y-%m-%d")
        return float(sky(planet, t)["phase_angle"])
    except (KeyError, ValueError):
        return None


def altitude(ra: float, dec: float, t: dt.datetime, lat: float, lon: float) -> float:
    """Altitude (deg, no refraction) of RA, Dec (deg) at t (UTC) from latitude, east longitude (deg)."""
    d = P.jd(t) - 2451545.0
    lst = (280.46061837 + 360.98564736629 * d + lon) % 360.0
    h, la, de = math.radians(lst - ra), math.radians(lat), math.radians(dec)
    return math.degrees(math.asin(math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(h)))


def _by_time(names, t, site, ruled_out) -> list[str]:
    """The planets that could have been imaged at t (all of them without a time)."""
    if t is None:
        return list(names)
    left = []
    for n in names:
        s = sky(n, t)
        if s["elongation"] < MIN_ELONGATION_DEG:
            ruled_out[n] = f"{s['elongation']:.0f} deg from the Sun"
            continue
        if site is not None:
            alt = altitude(s["ra"], s["dec"], t, site["latitude"], site["longitude"])
            if alt < MIN_ALTITUDE_DEG:
                ruled_out[n] = f"below the horizon ({alt:.0f} deg)"
                continue
        left.append(n)
    return left


def _expected(planet: str, s: dict, ring_tilt: float) -> tuple[str, float, float | None]:
    """What to compare for this planet: the measured extent's key, its expected size (arcsec) and the
    expected ratio of the short to the long extent (None: the shape says nothing)."""
    ang = s["ang_diam"]
    if planet == "Saturn":
        b = abs(ring_tilt)
        if b >= OPEN_RINGS_DEG:
            sb, cb = math.sin(math.radians(b)), math.cos(math.radians(b))
            globe = math.sqrt((P.POLAR_RATIO["Saturn"] * cb) ** 2 + sb ** 2)
            return "span_major_px", ang * P.SATURN_RING_RATIO, max(globe, P.SATURN_RING_RATIO * sb) / \
                P.SATURN_RING_RATIO
        return "span_minor_px", ang * P.POLAR_RATIO["Saturn"], None
    # a phase narrows the disc across the terminator to about the lit share of its width
    return "major_px", ang, P.POLAR_RATIO.get(planet, 1.0) * s["lit"]


def symmetry(lum, threshold=0.2) -> float | None:
    """How much the disc (brighter than `threshold` of its peak, as gearcheck.measure_disc) overlaps
    itself turned half round about its centre of light: 1 for a whole disc or Saturn, lower for a phase."""
    import cv2
    a = np.asarray(lum, np.float32)
    if a.ndim != 2 or a.size < 100:
        return None
    a = a - float(np.percentile(a, 5))
    sm = cv2.GaussianBlur(a, (0, 0), 1.0)
    top = float(np.percentile(sm, 99.7))
    if not math.isfinite(top) or top <= 0:
        return None
    m = (sm > threshold * top).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    m = (lab == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.float32)
    ys, xs = np.nonzero(m)
    cx, cy = float(xs.mean()), float(ys.mean())
    turn = cv2.warpAffine(m, np.float32([[-1, 0, 2 * cx], [0, -1, 2 * cy]]), (m.shape[1], m.shape[0]),
                          flags=cv2.INTER_NEAREST) > 0.5
    both = float(np.count_nonzero(turn & (m > 0)))
    return both / float(np.count_nonzero((m > 0) | turn))


def _ratio(key: str, meas: dict) -> float:
    if key.startswith("span"):
        return meas["span_minor_px"] / max(meas["span_major_px"], 1e-6)
    return meas["minor_px"] / max(meas["major_px"], 1e-6)


def _by_disc(names, t, meas, scale, ruled_out) -> tuple[list[str], list[str]]:
    """The planets the disc's size and shape fit, and what was used ("size", "shape")."""
    if meas is None or t is None:
        return list(names), []
    used, left = set(), []
    for n in names:
        why = _disc_mismatch(n, t, meas, scale, used)
        if why is None:
            left.append(n)
        else:
            ruled_out[n] = why
    return left, sorted(used, key=["size", "shape"].index)


def _disc_mismatch(n: str, t, meas: dict, scale, used: set) -> str | None:
    """Why the disc can't be planet n by its size, shape or symmetry (None when it fits); what was
    used goes into `used`."""
    px = meas["major_px"]
    s = sky(n, t)
    key, size, ratio = _expected(n, s, P.saturn_ring_tilt(t) if n == "Saturn" else 0.0)
    if scale:
        used.add("size")
        want = size / scale
        if abs(meas[key] / want - 1) > SIZE_TOLERANCE:
            return f"would measure {want:.0f} px, not {meas[key]:.0f}"
    if ratio is not None and px >= MIN_SHAPE_PX:
        used.add("shape")
        tol = SHAPE_TOLERANCE[0] if px >= 30 else SHAPE_TOLERANCE[1]
        got = _ratio(key, meas)
        if abs(got - ratio) > tol:
            return _shape_reason(n, s, ratio, got)
    sym = meas.get("symmetry")
    if sym is not None and px >= 30 and sym < MIN_SYMMETRY and (n == "Saturn" or s["lit"] >= ROUND_LIT):
        used.add("shape")
        return f"it would look the same turned half round, but the disc is lopsided ({sym:.2f})"
    return None


def _shape_reason(planet: str, s: dict, want: float, got: float) -> str:
    if planet == "Saturn":
        return f"its rings would make it {want:.2f} as wide as long, not {got:.2f}"
    if s["lit"] < 0.95:
        return f"it would be {s['lit']:.0%} lit, {want:.2f} as wide as long, not {got:.2f}"
    return f"it would be round, {want:.2f} as wide as long, not {got:.2f}"


def identify(meas: dict | None, scale: float | None, t: dt.datetime | None, site: dict | None = None,
             names=None) -> dict:
    """Which planet the capture shows. `meas`: gearcheck.measure_disc of the disc (None: not measured),
    with "symmetry" (symmetry()) when known;
    `scale`: the gear's image scale, arcsec/px (None: unknown); `t`: the capture's middle, UTC (None:
    unknown); `site`: {"latitude", "longitude"} (None: unknown); `names`: the planets to choose from
    (planetproc's targets). Returns {"planet": the one left or None, "from": what told it, "left": the
    planets left, "ruled_out": {planet: why}}."""
    names = [n for n in (names or P.EQ_DIAMETER_KM) if n in P.EQ_DIAMETER_KM]
    if t is not None and t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    ruled_out: dict = {}
    by_time = _by_time(names, t, site, ruled_out)
    left, used = _by_disc(by_time, t, meas, scale, ruled_out)
    hows = _how_found(names, by_time, left, used, t)
    found = left[0] if len(left) == 1 and hows else None
    return {"planet": found, "from": " and ".join(hows) if found else None, "left": left,
            "ruled_out": ruled_out}


def _how_found(names, by_time, left, used, t) -> list[str]:
    """What narrowed the planets down: the capture time (when it ruled any out) and the disc's
    measures (when they did)."""
    disc = [u for u in used if len(left) < len(by_time)]
    return (["the capture time"] if t is not None and len(by_time) < len(names) else []) + \
        (["the disc's " + " and ".join(disc)] if disc else [])


def describe(found: dict) -> str:
    """One line on what identify found, for the log."""
    if found["planet"]:
        return f"{found['planet']}, from {found['from']}"
    if not found["left"]:
        return "none of the planets fits (" + "; ".join(f"{k}: {v}" for k, v in found["ruled_out"].items()) + ")"
    return "it could be " + ", ".join(found["left"]) + ": name it in the folder, the file or catalog.csv"

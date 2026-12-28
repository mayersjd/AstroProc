"""An eclipse shooting plan: what to photograph when, through which filter, at which exposures.

The eclipse is worked out offline (astrocore.sunmoon: the Sun and Moon from VSOP87/ELP main terms;
the 2024 total eclipse's contacts within seconds of the published ones), second and third contact with the
Moon's real edge (edge.py). Exposures follow F. Espenak's eclipse exposure guides (NASA eclipse bulletins; mreclipse.com):

    t = f^2 / (I * 2^Q)      f = focal ratio, I = ISO, Q = the subject's brightness exponent

Solar Q (Espenak 2006): partial phases through a solar filter of optical density 4.0: 11, 5.0: 8
(also for annular eclipses); Baily's beads 11; chromosphere 10; prominences 9; corona at 0.1, 0.2,
0.5, 1, 2, 4 and 8 solar radii from the limb: 7, 5, 3, 1, 0, -1, -3.
Lunar Q: full Moon 8; umbral contact 7; umbral magnitude 0.25, 0.50, 0.75: 6, 5, 4 (in between
7 - 4 x magnitude); totality by the Danjon brightness L = 4, 3, 2, 1, 0: -3, -5, -7, -9, -11
(the published table prints -8 for L = 1, but its own shutter times follow -9).
These are starting points: the sky's clarity and the Sun's or Moon's height change them, so every
exposure is bracketed.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, field

from astrocore import sunmoon as SM

from . import edge as E

ND_REFERENCE = (5.0, 8.0)           # Espenak: a filter of density 5.0 -> Q 8 (4.0 -> 11)
SOLAR_Q = {"beads": 11, "chromosphere": 10, "prominences": 9}
CORONA_Q = [(0.1, 7), (0.2, 5), (0.5, 3), (1.0, 1), (2.0, 0), (4.0, -1), (8.0, -3)]
DANJON_Q = {4: -3, 3: -5, 2: -7, 1: -9, 0: -11}
LUNAR_FULL_Q, LUNAR_UMBRAL_Q = 8, 7
BURST_LEAD_S = 10                  # the diamond ring's burst starts this long before the first beads
BURST_S = 15                       # ... or this long before second contact, where the beads aren't worked out
MOON_RATE_ARCSEC_S = 0.55          # the Moon against the stars (a tracking mount follows the stars)
SIDEREAL_ARCSEC_S = 15.04          # the sky on a fixed tripod, at the equator

# shutter speeds a camera offers (seconds), in third stops from 1/8000 to 30 s
_THIRDS = [1 / 8000, 1 / 6400, 1 / 5000, 1 / 4000, 1 / 3200, 1 / 2500, 1 / 2000, 1 / 1600, 1 / 1250, 1 / 1000,
           1 / 800, 1 / 640, 1 / 500, 1 / 400, 1 / 320, 1 / 250, 1 / 200, 1 / 160, 1 / 125, 1 / 100, 1 / 80, 1 / 60,
           1 / 50, 1 / 40, 1 / 30, 1 / 25, 1 / 20, 1 / 15, 1 / 13, 1 / 10, 1 / 8, 1 / 6, 1 / 5, 1 / 4, 0.3, 0.4,
           0.5, 0.6, 0.8, 1, 1.3, 1.6, 2, 2.5, 3.2, 4, 5, 6, 8, 10, 13, 15, 20, 25, 30]


class NoEclipse(ValueError):
    pass


# --------------------------------------------------------------------------------- exposures

def exposure_s(f_ratio: float, iso: float, q: float) -> float:
    """Espenak's exposure formula: t = f^2 / (I * 2^Q)."""
    return f_ratio ** 2 / (iso * 2.0 ** q)


def partial_q(filter_nd: float) -> float:
    """Q of the Sun's disc through a filter of optical density `filter_nd` (Espenak: 5.0 -> 8;
    each unit of density is log2(10) = 3.32 stops)."""
    return ND_REFERENCE[1] + (ND_REFERENCE[0] - filter_nd) / math.log10(2)


def shutter(t: float) -> str:
    """A shutter speed as a camera shows it: the nearest third stop up to 30 s, then whole seconds
    (bulb)."""
    if t > 30:
        return f"{t:.0f} s (bulb)" if t < 120 else f"{t / 60:.1f} min (bulb)"
    best = min(_THIRDS, key=lambda s: abs(math.log2(s / t)))
    if best >= 0.3:
        return f"{best:g} s"
    return f"1/{round(1 / best)}"


def lunar_q(umbral_magnitude: float) -> float:
    """Q of the Moon partly in the umbra: 7 at contact, 6 / 5 / 4 at magnitude 0.25 / 0.5 / 0.75
    (Espenak), carried on to 3 at 1.0; 8 outside the umbra."""
    if umbral_magnitude <= 0:
        return LUNAR_FULL_Q
    return LUNAR_UMBRAL_Q - 4 * min(umbral_magnitude, 1.0)


@dataclass
class Exposure:
    label: str
    q: float
    seconds: float
    shown: str
    note: str = ""


def bracket(label: str, q: float, f_ratio: float, iso: float, stops: int, fastest_s: float,
            longest_sharp_s: float | None = None) -> list[Exposure]:
    """The exposure for Q and `stops` whole stops either side."""
    out = []
    for k in range(-stops, stops + 1):
        t = exposure_s(f_ratio, iso, q - k)
        note = ""
        if t < fastest_s * 0.9:
            note = "faster than the shutter: stop down, lower the ISO or use a denser filter"
        elif longest_sharp_s is not None and t > longest_sharp_s * 1.1:
            note = f"longer than {shutter(longest_sharp_s)}: will trail"
        tag = label if k == 0 else f"{label} {'+' if k > 0 else ''}{k} EV"
        out.append(Exposure(tag, q - k, t, shutter(t), note))
    return out


# --------------------------------------------------------------------------------- times

def parse_offset(text: str | float | int | None) -> float:
    """The camera clock's offset from true time in seconds (camera fast: positive): 377, "+377",
    "+6m17s", "-45s", "+0:06:17", "-1h2m"."""
    if text is None or text == "":
        return 0.0
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text).strip().replace(" ", "")
    sign = -1.0 if s.startswith("-") else 1.0
    sec = _unsigned_offset(s.lstrip("+-"))
    if sec is None:
        raise ValueError(f"camera clock offset not understood: '{text}' (e.g. +6m17s, -45s, +0:06:17)")
    return sign * sec


def _unsigned_offset(s: str) -> float | None:
    """Seconds from "377", "0:06:17", "6:17" or "1h2m17s" (no sign, no spaces), or None."""
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    m = re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2}(?:\.\d+)?)", s) or re.fullmatch(r"()(\d+):(\d{1,2}(?:\.\d+)?)", s)
    if m:
        h = float(m[1] or 0)
        return h * 3600 + float(m[2]) * 60 + float(m[3])
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?", s)
    if m and any(m.groups()):
        return float(m[1] or 0) * 3600 + float(m[2] or 0) * 60 + float(m[3] or 0)
    return None


def fmt_offset(sec: float) -> str:
    sign = "-" if sec < 0 else "+"
    sec = abs(sec)
    m, s = divmod(sec, 60)
    return f"{sign}{int(m)}m{s:04.1f}s" if m else f"{sign}{s:.1f}s"


def to_local(t: dt.datetime, tzi) -> dt.datetime:
    """A UTC time in the plan's time zone; tzi None = this computer's zone, with its daylight-saving
    rules for that date."""
    return t.astimezone(tzi) if tzi is not None else t.astimezone()


# --------------------------------------------------------------------------------- the plan

@dataclass
class Step:
    t: dt.datetime                     # true time, UTC
    phase: str
    action: str
    filter: str                        # "on", "OFF", "-" (no filter: lunar)
    exposures: list[Exposure] = field(default_factory=list)
    alt_deg: float | None = None
    note: str = ""


@dataclass
class Plan:
    kind: str                          # "solar" or "lunar"
    eclipse_type: str                  # total / annular / partial / penumbral
    site: dict
    setup: str
    f_ratio: float
    iso: float
    clock_offset_s: float
    contacts: dict                     # name -> UTC datetime
    facts: list[str]
    steps: list[Step]
    warnings: list[str]
    moon_edge: str = ""                # solar: the Moon's edge that C2 and C3 are for, "real" or "smooth"
    contacts_smooth: dict = field(default_factory=dict)   # C2 and C3 for a smooth Moon, when they are for the real one


def _alt_sun(t, site) -> float:
    return SM.circumstances(t, site["lat"], site["lon"], site.get("h", 0.0))["sun_alt"]


def _alt_moon(t, site) -> float:
    return SM.moon_sky(t, site["lat"], site["lon"], site.get("h", 0.0))["alt"]


def _times(a: dt.datetime, b: dt.datetime, every_s: float) -> list[dt.datetime]:
    out, t = [], a
    while t <= b:
        out.append(t)
        t += dt.timedelta(seconds=every_s)
    return out


def find_eclipse(day: dt.date, site: dict, tzi) -> tuple[str, dict]:
    """The eclipse on a local date at the site: ("solar", local_circumstances) or ("lunar",
    lunar_eclipse). Raises NoEclipse."""
    midnight = dt.datetime(day.year, day.month, day.day)
    midnight = midnight.replace(tzinfo=tzi) if tzi is not None else midnight.astimezone()
    lc = SM.local_circumstances(midnight, site["lat"], site["lon"], site.get("h", 0.0), hours=24.0)
    if lc["type"]:
        if _ever_up(lc["C1"], lc["C4"], lambda t: _alt_sun(t, site)):
            return "solar", lc
        raise NoEclipse(f"the solar eclipse of {day.isoformat()} happens while the Sun is below this site's "
                        "horizon: it can't be seen from here (`astroplan eclipses` lists the ones you can)")
    le = SM.lunar_eclipse(midnight - dt.timedelta(hours=6), hours=36.0)
    if le["type"] and to_local(le["max"], tzi).date() in (day, day + dt.timedelta(days=1)):
        if _ever_up(le["P1"], le["P4"], lambda t: _alt_moon(t, site)):
            return "lunar", le
        raise NoEclipse(f"the lunar eclipse of {day.isoformat()} happens while the Moon is below this site's "
                        "horizon: it can't be seen from here (`astroplan eclipses` lists the ones you can)")
    g = SM.solar_eclipse(midnight - dt.timedelta(hours=12), hours=48.0)
    if g.get("type"):
        raise NoEclipse(f"the solar eclipse of {day.isoformat()} can't be seen from this site "
                        "(`astroplan eclipses` lists the ones you can)")
    raise NoEclipse(f"no eclipse on {day.isoformat()} (`astroplan eclipses` lists the ones ahead)")


def _ever_up(a: dt.datetime, b: dt.datetime, alt) -> bool:
    """Whether the body is above the horizon at some moment from a to b (every 2 minutes)."""
    return any(alt(t) > 0 for t in _times(a, b, 120) + [b])


def with_real_edge(lc: dict, site: dict) -> tuple[dict, E.Edge, list[str]]:
    """The eclipse at the site (local_circumstances `lc`) with second and third contact by the Moon's real
    edge: (lc for the plan, the contacts, warnings). It is planned as total only where both the real edge and a
    smooth Moon give totality at the same time. The plan's lc has the times that are safe by both as C2 and C3."""
    edge = E.contacts(lc, site["lat"], site["lon"], site.get("h", 0.0))
    warn = []
    if lc["type"] == "annular":
        if edge.kind == "real" and edge.c2 is None:
            warn.append("close to the limit of the ring's path: mountains on the Moon's edge break the ring, so it is "
                        "never whole here. The times of C2 and C3 are for a smooth Moon")
            edge = E.Edge("smooth", lc["C2"], lc["C3"])
        return dict(lc, C2=edge.c2, C3=edge.c3), edge, warn
    if edge.safe_c2:
        if edge.kind == "smooth":
            warn.append("totality's times are for a smooth Moon (its real edge is worked out for the eclipses of 1980 "
                        "to 2060): totality can end several seconds sooner than given here")
        return dict(lc, C2=edge.safe_c2, C3=edge.safe_c3), edge, warn
    if lc["type"] == "total" or edge.c2:
        warn.append("ON THE LIMIT OF TOTALITY: whether the Sun is ever fully covered here depends on the mountains at "
                    "the Moon's edge. Keep the eclipse glasses and the filter on all the time, or go nearer to the "
                    "middle of the path")
        lc = dict(lc, type="partial", C2=None, C3=None, sun_alt={k: v for k, v in lc["sun_alt"].items()
                                                                  if k not in ("C2", "C3")})
    return lc, E.Edge(edge.kind, None, None), warn


def _seconds_apart(a: dt.datetime, b: dt.datetime) -> str:
    """How much sooner or later a is than b, in words: "1.9 s sooner"."""
    d = (a - b).total_seconds()
    return f"{abs(d):.1f} s {'sooner' if d < 0 else 'later'}"


def _edge_facts(lc: dict, edge: E.Edge) -> list[str]:
    """How long totality or the ring lasts, for which edge of the Moon. lc: the eclipse with a smooth Moon."""
    d = edge.seconds
    if d is None:
        return []
    what = "annularity" if lc["type"] == "annular" else "totality"
    out = [f"{what} lasts {int(d // 60)} min {d % 60:04.1f} s"]
    if edge.kind == "real" and lc["C2"]:
        out[0] += " with the Moon's real edge"
        out.append(f"its mountains and valleys bring C2 {_seconds_apart(edge.c2, lc['C2'])} and C3 "
                   f"{_seconds_apart(edge.c3, lc['C3'])} than a smooth Moon would")
    return out


def _whole_second(t: dt.datetime, up: bool) -> dt.datetime:
    """t at a whole second, the next (up) or the last one: a plan shows whole seconds."""
    whole = t.replace(microsecond=0)
    return whole + dt.timedelta(seconds=1) if up and t > whole else whole


def solar_plan(lc: dict, site: dict, f_ratio: float, iso: float, opt: dict,
               edge: E.Edge | None = None) -> tuple[list[Step], list[str], list[str]]:
    """Steps for a solar eclipse seen from the site (`lc` and `edge` from with_real_edge)."""
    edge = edge or E.Edge("smooth", lc["C2"], lc["C3"], lc["C2"], lc["C3"])
    fastest = opt["fastest_shutter_s"]
    stops = opt["bracket_stops"]
    nd = opt["filter_nd"]
    q_part = partial_q(nd)
    steps, facts = [], []
    c1, c2, c3, c4, tmax = lc["C1"], lc["C2"], lc["C3"], lc["C4"], lc["max"]
    typ = lc["type"]
    partial_exp = bracket(f"Sun through ND {nd:g}", q_part, f_ratio, iso, stops, fastest)
    facts.append(f"{typ} solar eclipse here: magnitude {lc['magnitude']:.3f}, {lc['obscuration'] * 100:.1f} % "
                 f"of the Sun covered at maximum")
    warn = _sun_low_warnings(lc["sun_alt"])
    every = opt["partial_every_min"] * 60
    setup_t = c1 - dt.timedelta(minutes=opt["setup_min"])
    steps.append(Step(setup_t, "before", "Set up: solar filter ON the lens or telescope. Focus on the Sun's "
                      "edge or a sunspot; set ISO, manual exposure; check the camera clock", "on",
                      partial_exp, _alt_sun(setup_t, site)))
    total = typ == "total"
    off_before = dt.timedelta(seconds=opt["filter_off_before_s"])
    on_after = dt.timedelta(seconds=opt["filter_on_after_s"])
    part_end = (c2 - off_before) if total else c4
    for t in _times(c1, part_end, every):
        steps.append(Step(t, "partial", "C1: first contact - the Moon touches the Sun" if t == c1 else "partial phase",
                          "on", partial_exp, _alt_sun(t, site)))
    if typ == "annular":
        ring = bracket("ring through the filter", q_part, f_ratio, iso, stops, fastest)
        steps += _annular_steps(lc, site, ring)
    if total:
        steps += _totality_steps(lc, site, f_ratio, iso, opt, partial_exp, facts, (every, off_before, on_after), edge)
    elif typ == "partial":
        steps.append(Step(tmax, "partial", f"maximum: {lc['obscuration'] * 100:.0f} % of the Sun covered", "on",
                          partial_exp, _alt_sun(tmax, site)))
    steps.append(Step(c4, "end", "C4: last contact - the Moon leaves the Sun", "on", partial_exp, _alt_sun(c4, site)))
    steps.sort(key=lambda s: s.t)
    for s in steps:
        if s.alt_deg is not None and s.alt_deg < 0:
            s.note = "Sun below the horizon"
    return steps, facts, warn


def _sun_low_warnings(sun_alt: dict) -> list[str]:
    """A warning for each contact (C1, C2, max, C3, C4) with the Sun below the horizon or under 10 deg."""
    warn = []
    for k in ("C1", "C2", "max", "C3", "C4"):
        alt = sun_alt.get(k)
        if alt is not None and alt < 0:
            warn.append(f"the Sun is below the horizon at {k} ({alt:.1f} deg)")
        elif alt is not None and alt < 10:
            warn.append(f"the Sun is low at {k} ({alt:.1f} deg): haze dims it, so lengthen the exposures; "
                        "check the horizon in that direction")
    return warn


def _annular_steps(lc: dict, site: dict, ring: list) -> list[Step]:
    """The ring's three steps (forms at C2, most even at maximum, breaks at C3), the filter staying on."""
    c2, c3, tmax = lc["C2"], lc["C3"], lc["max"]
    return [Step(c2, "annular", "C2: the ring forms - burst; FILTER STAYS ON (the ring is the bare Sun)",
                 "on", ring, _alt_sun(c2, site)),
            Step(tmax, "annular", "maximum: the ring is most even", "on", ring, _alt_sun(tmax, site)),
            Step(c3, "annular", "C3: the ring breaks - burst; filter stays on", "on", ring,
                 _alt_sun(c3, site))]


def _beads_text(seconds: float, side: str) -> str:
    return f" (beads in the {max(round(seconds), 1)} s {side} it)" if seconds else ""


def _edge_brackets(f_ratio: float, iso: float, fastest: float) -> list:
    """The chromosphere and prominences brackets shot at the edge of totality."""
    return (bracket("chromosphere", SOLAR_Q["chromosphere"], f_ratio, iso, 0, fastest)
            + bracket("prominences", SOLAR_Q["prominences"], f_ratio, iso, 0, fastest))


def _totality_steps(lc: dict, site: dict, f_ratio: float, iso: float, opt: dict, partial_exp: list,
                    facts: list[str], timing: tuple, edge: E.Edge) -> list[Step]:
    """Totality's steps: filter off before C2, the diamond ring, the edge, as many corona brackets as fit
    (the fit goes into `facts`), maximum, the edge and diamond ring again, filter back on and the partial
    phase to C4. `timing`: the partial phase's step (s), and how long before C2 the filter comes off and
    after C3 it goes back on. The C2 and C3 of `lc` are those that are safe by the real edge and a smooth
    Moon; `edge` has the real ones, for the bursts."""
    fastest, stops = opt["fastest_shutter_s"], opt["bracket_stops"]
    c2, c3, c4, tmax = lc["C2"], lc["C3"], lc["C4"], lc["max"]
    every, off_before, on_after = timing
    steps = []
    beads = bracket("Baily's beads / diamond ring", SOLAR_Q["beads"], f_ratio, iso, stops, fastest)
    look = (c3 - c2).total_seconds() >= E.EYES_LEAST_S
    steps.append(Step(c2 - off_before, "diamond ring",
                      "FILTER OFF (camera only - your eyes keep their eclipse glasses until totality)", "OFF", beads,
                      _alt_sun(c2, site)))
    burst = max(edge.c2 - dt.timedelta(seconds=edge.beads_before_s + BURST_LEAD_S if edge.beads_before_s else BURST_S),
                c2 - off_before)
    steps.append(Step(burst, "diamond ring", "diamond ring and Baily's beads: burst until totality"
                      + _beads_text(edge.beads_before_s, "before"), "OFF", beads, _alt_sun(burst, site)))
    steps.append(Step(_whole_second(c2, up=True), "totality", "C2: totality begins - "
                      + ("glasses off, look; " if look else "KEEP YOUR GLASSES ON, it is too short; ")
                      + "chromosphere and prominences at the edge where the Sun disappeared", "OFF",
                      _edge_brackets(f_ratio, iso, fastest), _alt_sun(c2, site)))
    corona = [e for r, q in CORONA_Q for e in bracket(f"corona {r:g} R", q, f_ratio, iso, 0, fastest)]
    cycle = sum(e.seconds for e in corona) + opt["frame_overhead_s"] * len(corona)
    usable = (c3 - c2).total_seconds() - 2 * opt["edge_s"]
    n = max(int(usable // cycle), 0) if cycle > 0 else 0
    facts.append(f"one corona bracket ({len(corona)} frames, {corona[0].shown} to {corona[-1].shown}) takes "
                 f"about {cycle:.0f} s with {opt['frame_overhead_s']:g} s per frame: "
                 f"{n} brackets fit in totality" + ("" if n else " - shorten it (drop the longest)"))
    start = c2 + dt.timedelta(seconds=opt["edge_s"])
    for i in range(max(n, 1)):
        t = start + dt.timedelta(seconds=i * cycle)
        steps.append(Step(t, "totality", f"corona bracket {i + 1}" + (f" of {n}" if n else ""), "OFF", corona,
                          _alt_sun(t, site)))
    steps.append(Step(tmax, "totality", "maximum eclipse (middle of totality): look around - horizon glow, "
                      "planets, bright stars", "OFF", [], _alt_sun(tmax, site)))
    steps.append(Step(c3 - dt.timedelta(seconds=opt["edge_s"]), "totality",
                      "chromosphere and prominences at the edge where the Sun will return", "OFF",
                      _edge_brackets(f_ratio, iso, fastest), _alt_sun(c3, site)))
    if look:
        eyes = _whole_second(c3 - dt.timedelta(seconds=E.EYES_S), up=False)
        steps.append(Step(eyes, "totality", f"EYES: GLASSES BACK ON NOW - totality ends in {E.EYES_S} s", "OFF", [],
                          _alt_sun(c3, site)))
    steps.append(Step(c3, "diamond ring", "C3: totality ends - camera: Baily's beads and the diamond ring, burst"
                      + _beads_text(edge.beads_after_s, "after"), "OFF", beads, _alt_sun(c3, site)))
    steps.append(Step(c3 + on_after, "partial", "FILTER BACK ON", "on", partial_exp, _alt_sun(c3 + on_after, site)))
    for t in _times(c3 + on_after + dt.timedelta(seconds=every), c4, every):
        steps.append(Step(t, "partial", "partial phase", "on", partial_exp, _alt_sun(t, site)))
    return steps


def lunar_plan(le: dict, site: dict, f_ratio: float, iso: float, opt: dict, setup_fixed: bool,
               scale_arcsec_px: float | None) -> tuple[list[Step], list[str], list[str]]:
    """Steps for a lunar eclipse (contacts the same everywhere; heights from the site)."""
    fastest = opt["fastest_shutter_s"]
    stops = opt["bracket_stops"]
    steps = []
    facts, sharp = _lunar_facts(le, opt, setup_fixed, scale_arcsec_px)
    every = opt["lunar_every_min"] * 60
    first, last = le["P1"], le["P4"]
    t0 = first - dt.timedelta(minutes=opt["setup_min"])
    steps.append(Step(t0, "before", "Set up: focus on the Moon's limb or a crater edge; manual exposure; check "
                      "the camera clock. No filter is needed", "-",
                      bracket("full Moon", LUNAR_FULL_Q, f_ratio, iso, stops, fastest), _alt_moon(t0, site)))
    names = {"P1": "P1: the penumbral eclipse begins (hardly visible yet)",
             "U1": "U1: the partial eclipse begins - the umbra touches the Moon",
             "U2": "U2: totality begins", "max": "maximum eclipse",
             "U3": "U3: totality ends", "U4": "U4: the partial eclipse ends",
             "P4": "P4: the penumbral eclipse ends"}
    marks = {le[k]: k for k in names if le.get(k)}
    times = sorted(set(_times(first, last, every)) | set(marks))
    for t in times:
        k = marks.get(t)
        phase, ex = _lunar_exposures(SM.shadow(t), k, opt, f_ratio, iso, sharp)
        action = names[k] if k else f"{phase} phase"
        steps.append(Step(t, phase, action, "-", ex, _alt_moon(t, site)))
    warn = _lunar_warnings(le, site, opt, f_ratio, iso, sharp)
    for s in steps:
        if s.alt_deg is not None and s.alt_deg < 0:
            s.note = "Moon below the horizon"
    return steps, facts, warn


def _lunar_facts(le: dict, opt: dict, setup_fixed: bool, scale_arcsec_px: float | None) -> tuple[list[str], float | None]:
    """The eclipse's magnitudes, how long totality lasts, and the longest exposure that stays sharp
    (None without an image scale)."""
    facts = [f"{le['type']} lunar eclipse: umbral magnitude {le['umbral_magnitude']:.3f}, penumbral "
             f"{le['penumbral_magnitude']:.3f}"]
    if le["U2"] and le["U3"]:
        d = (le["U3"] - le["U2"]).total_seconds()
        facts.append(f"totality lasts {int(d // 60)} min {d % 60:02.0f} s")
    sharp = None
    if scale_arcsec_px:
        rate = SIDEREAL_ARCSEC_S if setup_fixed else MOON_RATE_ARCSEC_S
        sharp = opt["max_trail_px"] * scale_arcsec_px / rate
        facts.append(f"longest sharp exposure: {shutter(sharp)} ({opt['max_trail_px']:g} px of trail at "
                     f"{scale_arcsec_px:.2f}\"/px; the Moon moves {rate:g}\"/s "
                     f"{'across a fixed tripod' if setup_fixed else 'against the stars a tracking mount follows'})")
    return facts, sharp


def _lunar_exposures(c: dict, k: str | None, opt: dict, f_ratio: float, iso: float, sharp: float | None):
    """The phase at one moment (total, partial or penumbral) and its bracket of exposures; k is the
    contact at that moment, if any."""
    fastest = opt["fastest_shutter_s"]
    stops = opt["bracket_stops"]
    umag = (c["r_umbra"] + c["sd_moon"] - c["sep"]) / (2 * c["sd_moon"])
    inside = c["sep"] <= c["r_umbra"] - c["sd_moon"] + 1e-6 or k in ("U2", "U3")
    if inside:
        danjon = int(opt["danjon"])
        ex = [e for L in sorted({max(0, danjon - 1), danjon, min(4, danjon + 1)}, reverse=True)
              for e in bracket(f"totality L={L}", DANJON_Q[L], f_ratio, iso, 0, fastest, sharp)]
        return "total", ex
    if umag > 0 or k == "U1" or k == "U4":
        label = "umbral contact" if k in ("U1", "U4") or umag < 0.005 else f"umbral magnitude {umag:.2f}"
        q = LUNAR_UMBRAL_Q if label == "umbral contact" else lunar_q(umag)
        return "partial", bracket(label, q, f_ratio, iso, stops, fastest, sharp)
    return "penumbral", bracket("Moon in the penumbra", LUNAR_FULL_Q, f_ratio, iso, stops, fastest, sharp)


def _lunar_warnings(le: dict, site: dict, opt: dict, f_ratio: float, iso: float, sharp: float | None) -> list[str]:
    """Totality too dim to stay sharp at this ISO, and contacts with the Moon below the horizon."""
    warn = []
    if le["U2"] and sharp:
        L = int(opt["danjon"])
        t_tot = exposure_s(f_ratio, iso, DANJON_Q[L])
        if t_tot > sharp:
            need = f_ratio ** 2 / (sharp * 2.0 ** DANJON_Q[L])
            warn.append(f"totality (Danjon L={L}) needs {shutter(t_tot)} at ISO {iso:g}, longer than the "
                        f"{shutter(sharp)} that stays sharp: ISO {_iso_step(need)} or more keeps it sharp")
    for k in ("P1", "U1", "U2", "max", "U3", "U4", "P4"):
        if le.get(k):
            a = _alt_moon(le[k], site)
            if a < 0:
                warn.append(f"the Moon is below the horizon at {k} ({a:.1f} deg)")
    return warn


def _iso_step(iso: float) -> str:
    """The next standard ISO at or above `iso` (third stops from 100)."""
    steps = [100 * 2 ** (i / 3) for i in range(0, 25)]
    nice = [100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000, 5000,
            6400, 8000, 10000, 12800, 16000, 20000, 25600]
    for v, n in zip(steps, nice, strict=True):
        if v >= iso * 0.97:
            return str(n)
    return f"{iso:.0f}"


def make_plan(day: dt.date, site: dict, f_ratio: float, iso: float, setup_name: str, opt: dict, tzi,
              clock_offset_s: float = 0.0, setup_fixed: bool = False,
              scale_arcsec_px: float | None = None, fov_deg: tuple[float, float] | None = None) -> Plan:
    kind, e = find_eclipse(day, site, tzi)
    if kind == "solar":
        smooth = {k: e[k] for k in ("C2", "C3") if e[k]}
        lc, edge, edge_warn = with_real_edge(e, site)
        steps, facts, warn = solar_plan(lc, site, f_ratio, iso, opt, edge)
        facts[1:1] = _edge_facts(e, edge)
        warn = edge_warn + warn
        if lc["type"] == "total" and edge.safe_seconds < E.EYES_LEAST_S:
            warn.insert(0, f"totality lasts less than {E.EYES_LEAST_S} s here: too short and too uncertain to take the "
                        "eclipse glasses off by a clock. Watch through them, or go nearer to the middle of the path")
        contacts = {k: v for k, v in (("C1", e["C1"]), ("C2", edge.c2), ("max", e["max"]), ("C3", edge.c3),
                                      ("C4", e["C4"])) if v}
        etype = lc["type"]
        solar = {"moon_edge": edge.kind, "contacts_smooth": smooth if edge.kind == "real" else {}}
        if fov_deg:
            sd = SM.circumstances(e["max"], site["lat"], site["lon"], site.get("h", 0.0))["sd_sun_deg"]
            short = min(fov_deg)
            reach = (short / 2) / sd - 1
            facts.append(f"field {fov_deg[0]:.2f} x {fov_deg[1]:.2f} deg: the Sun fills {2 * sd / short * 100:.0f} % "
                         f"of the short side; the corona fits out to {reach:.1f} solar radii from the limb there")
            if reach < 0.2 and etype == "total":
                warn.append("the field is too narrow for the corona: a shorter focal length shows more of it")
    else:
        steps, facts, warn = lunar_plan(e, site, f_ratio, iso, opt, setup_fixed, scale_arcsec_px)
        contacts = {k: e[k] for k in ("P1", "U1", "U2", "max", "U3", "U4", "P4") if e.get(k)}
        etype = e["type"]
        solar = {}
    if clock_offset_s:
        facts.append(f"camera clock {fmt_offset(clock_offset_s)} from true time "
                     f"({'fast' if clock_offset_s > 0 else 'slow'}): the 'camera' column is what it will show")
    return Plan(kind, etype, site, setup_name, f_ratio, iso, clock_offset_s, contacts, facts, steps, warn,
                **solar)


# --------------------------------------------------------------------------------- output

def rows(plan: Plan, tzi) -> list[dict]:
    off = dt.timedelta(seconds=plan.clock_offset_s)
    out = []
    for s in plan.steps:
        loc = to_local(s.t, tzi)
        out.append({"time": loc.strftime("%H:%M:%S"), "camera": to_local(s.t + off, tzi).strftime("%H:%M:%S"),
                    "utc": s.t.strftime("%Y-%m-%d %H:%M:%S"), "phase": s.phase, "action": s.action,
                    "filter": s.filter, "alt_deg": None if s.alt_deg is None else round(s.alt_deg, 1),
                    "exposures": "; ".join(f"{e.shown}" + (f" ({e.note})" if e.note else "") for e in s.exposures),
                    "exposure_labels": "; ".join(e.label for e in s.exposures), "note": s.note})
    return out


def text(plan: Plan, tzi, day: dt.date) -> str:
    tzname = to_local(plan.steps[0].t, tzi).tzname()
    lines = [f"Shooting plan: {plan.eclipse_type} {plan.kind} eclipse of {day.isoformat()}",
             f"Site {plan.site['lat']:.4f}, {plan.site['lon']:.4f}, {plan.site.get('h', 0):.0f} m; "
             f"gear '{plan.setup}' at f/{plan.f_ratio:.1f}, ISO {plan.iso:g}; times {tzname}", ""]
    lines += [f"* {f}" for f in plan.facts]
    if plan.warnings:
        lines += [""] + [f"! {w}" for w in plan.warnings]
    lines += _contact_lines(plan, tzi) + _schedule_lines(plan, tzi)
    lines += ["", "Exposures: F. Espenak's eclipse exposure guides (t = f^2 / (ISO x 2^Q)); starting points to "
              "bracket around - haze and a low Sun or Moon need longer ones.",
              "Never look at the Sun, or through the camera at it, without a solar filter, except in totality."
              if plan.kind == "solar" else "No filter is needed for a lunar eclipse."]
    return "\n".join(lines) + "\n"


def _contact_lines(plan: Plan, tzi) -> list[str]:
    """The contact times, with the camera clock's beside them when it is off."""
    off = dt.timedelta(seconds=plan.clock_offset_s)
    lines = ["", "Contacts" + (" (true time / camera clock)" if plan.clock_offset_s else "")]
    for k, t in plan.contacts.items():
        cam = f"   camera {to_local(t + off, tzi):%H:%M:%S}" if plan.clock_offset_s else ""
        lines.append(f"  {k:4s} {to_local(t, tzi):%H:%M:%S}{cam}")
    return lines


def _schedule_lines(plan: Plan, tzi) -> list[str]:
    """Each step with its exposures; a step with the same exposures as the one before says so."""
    lines = ["", "Schedule" + (" (true time / camera clock)" if plan.clock_offset_s else "")]
    before = None
    for r, s in zip(rows(plan, tzi), plan.steps, strict=True):
        lines.append(_step_line(plan, r, s))
        now = [(e.label, e.shown, e.note) for e in s.exposures]
        if now and now == before:
            lines.append("      (the same exposures)")
        else:
            lines += [f"      {e.label:34s} {e.shown:>14s}" + (f"   {e.note}" if e.note else "") for e in s.exposures]
        before = now
    return lines


def _step_line(plan: Plan, r: dict, s: Step) -> str:
    cam = f" / {r['camera']}" if plan.clock_offset_s else ""
    alt = f"  alt {r['alt_deg']:.0f}" if r["alt_deg"] is not None else ""
    filt = f"  [filter {r['filter']}]" if r["filter"] != "-" else ""
    return f"{r['time']}{cam}  {s.action}{filt}{alt}" + (f"  ({s.note})" if s.note else "")


def jsonable(plan: Plan, tzi, day: dt.date) -> dict:
    solar = {"moon_edge": plan.moon_edge,
             "contacts_smooth": {k: v.isoformat() for k, v in plan.contacts_smooth.items()}} if plan.moon_edge else {}
    return {"date": day.isoformat(), "kind": plan.kind, "type": plan.eclipse_type, "site": plan.site,
            "setup": plan.setup, "f_ratio": plan.f_ratio, "iso": plan.iso, "clock_offset_s": plan.clock_offset_s,
            "contacts": {k: v.isoformat() for k, v in plan.contacts.items()},
            "contacts_local": {k: to_local(v, tzi).isoformat() for k, v in plan.contacts.items()},
            **solar,
            "facts": plan.facts, "warnings": plan.warnings,
            "steps": [dict(r, exposures=[{"label": e.label, "q": round(e.q, 2), "seconds": e.seconds,
                                          "shutter": e.shown, "note": e.note} for e in s.exposures])
                      for r, s in zip(rows(plan, tzi), plan.steps, strict=True)]}

"""The highlights ahead (#1251): the next weeks' close pairs of the Moon and the planets, oppositions, greatest
elongations, meteor shower peaks, eclipses and bright comets, each with whether and when it can be seen from the
site in the dark.

Worked out offline from the positions astroplan already has: the planets from JPL's approximate Keplerian elements
(orbits.py, good to about an arcminute for the inner planets and a few for the outer ones), the Moon from the
low-precision series in sky.py (a few arcminutes), the meteor showers from events.SHOWERS, the eclipses from
eclipses.py (with JPL Horizons when it answers; offline they are listed as possible) and comets from JPL's orbit list
when one has been downloaded (their brightness is a forecast, and comets often differ from it by a magnitude or
more).

Times of an event:
  close pair         the least separation (geocentric), found on an hourly grid and refined by a parabola through
                     the three hours around it; the Moon moves about half a degree an hour
  opposition         the planet's geocentric ecliptic longitude 180 degrees from the Sun's, by bisection
  greatest elong.    Mercury's and Venus's largest angle from the Sun, refined by golden-section search
  meteor peak        when the Sun reaches the shower's peak longitude (events.peak_time)
Each is then looked at from the site on the night it falls in: the hours when the Sun is below -12 degrees (or, for
Mercury and Venus, below -6: they are seen in twilight) and the body above `highlights.min_altitude_deg`.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import events as EV
from . import orbits as O
from . import sky

NAKED_EYE = ("Mercury", "Venus", "Mars", "Jupiter", "Saturn")
OUTER = ("Mars", "Jupiter", "Saturn", "Uranus", "Neptune")
INNER = ("Mercury", "Venus")
DARK_SUN = -12.0          # the Sun below this: dark enough for the sky's events
TWILIGHT_SUN = -6.0       # ... for Mercury and Venus, seen in twilight
NIGHT_STEP_MIN = 10
KINDS = ("close pair", "opposition", "greatest elongation", "meteor shower", "eclipse", "comet")


# ============================================================================ positions
def _geo(name: str, js: np.ndarray) -> np.ndarray:
    """Geocentric ecliptic J2000 vectors of a planet, with one light-time step (au)."""
    earth = O.earth_helio(js)
    p = O.planet_helio(name, js)
    d = np.linalg.norm(p - earth, axis=-1)
    return O.planet_helio(name, js - d * O.LIGHT_DAYS_PER_AU) - earth


def _lon(v: np.ndarray) -> np.ndarray:
    return np.degrees(np.arctan2(v[..., 1], v[..., 0])) % 360


def _wrap(a):
    return (np.asarray(a) + 180.0) % 360.0 - 180.0


def sun_minus_planet_lon(name: str, js) -> np.ndarray:
    """The planet's geocentric ecliptic longitude less the Sun's (deg, -180..180)."""
    js = np.asarray(js, float)
    sun = _lon(-O.earth_helio(js))
    return _wrap(_lon(_geo(name, js)) - sun)


def elongation(name: str, js) -> np.ndarray:
    """The planet's angle from the Sun as seen from the Earth (deg)."""
    js = np.asarray(js, float)
    g = _geo(name, js)
    s = -O.earth_helio(js)
    c = np.sum(g * s, axis=-1) / (np.linalg.norm(g, axis=-1) * np.linalg.norm(s, axis=-1))
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


def positions(names: list[str], js: np.ndarray) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """J2000 RA, Dec (deg) of each body ("Moon" or a planet) at the JDs js."""
    out = {}
    for n in names:
        o = O.moon_position(js) if n == "Moon" else O.planet(n, js)
        out[n] = (np.asarray(o["ra"], float), np.asarray(o["dec"], float))
    return out


def _sep(ra1, dec1, ra2, dec2) -> np.ndarray:
    r1, d1, r2, d2 = (np.radians(np.asarray(x, float)) for x in (ra1, dec1, ra2, dec2))
    c = np.sin(d1) * np.sin(d2) + np.cos(d1) * np.cos(d2) * np.cos(r1 - r2)
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


# ============================================================================ the events
def close_pairs(j0: float, j1: float, max_sep: float, bodies=("Moon", *NAKED_EYE, "Uranus", "Neptune"),
                step_h: float = 1.0) -> list[dict]:
    """Each least separation below max_sep (deg) between two bodies; the Moon only with the naked-eye planets,
    Uranus and Neptune only with each other and the naked-eye planets."""
    js = np.arange(j0, j1 + step_h / 24, step_h / 24)
    pos = positions(list(bodies), js)
    out = []
    names = list(bodies)
    for a in range(len(names)):
        for b in range(a + 1, len(names)):
            A, B = names[a], names[b]
            if "Moon" in (A, B) and ({A, B} - {"Moon"}) & {"Uranus", "Neptune"}:
                continue
            s = _sep(*pos[A], *pos[B])
            for k in range(1, len(s) - 1):
                if not (s[k] <= s[k - 1] and s[k] < s[k + 1]) or s[k] > max_sep + 0.5:
                    continue
                y0, y1, y2 = s[k - 1], s[k], s[k + 1]
                den = y0 - 2 * y1 + y2
                off = 0.5 * (y0 - y2) / den if den > 0 else 0.0
                off = max(-1.0, min(1.0, off))
                jm = js[k] + off * step_h / 24
                pm = positions([A, B], np.array([jm]))
                sep = float(_sep(*pm[A], *pm[B])[0])
                if sep <= max_sep:
                    out.append({"kind": "close pair", "a": A, "b": B, "jd": float(jm), "sep_deg": sep,
                                "bodies": [A, B]})
    return out


def _bisect(f, a: float, b: float, tol: float = 1e-4) -> float:
    fa = f(a)
    for _ in range(60):
        m = 0.5 * (a + b)
        fm = f(m)
        if (fm < 0) == (fa < 0):
            a, fa = m, fm
        else:
            b = m
        if b - a < tol:
            break
    return 0.5 * (a + b)


def oppositions(j0: float, j1: float, planets=OUTER) -> list[dict]:
    """When each outer planet's longitude is 180 degrees from the Sun's (opposition), by bisection on a daily grid."""
    out = []
    js = np.arange(j0 - 1, j1 + 2, 1.0)
    for p in planets:
        d = _wrap(sun_minus_planet_lon(p, js) - 180.0)
        for k in range(len(js) - 1):
            if d[k] > 0 >= d[k + 1] and abs(d[k]) < 30:      # the Sun overtakes it: the gap shrinks through 180
                jm = _bisect(lambda j, p=p: float(_wrap(sun_minus_planet_lon(p, j) - 180.0)), js[k], js[k + 1])
                if j0 <= jm <= j1:
                    o = O.planet(p, np.array([jm]))
                    out.append({"kind": "opposition", "planet": p, "jd": jm, "mag": float(o["mag"][0]),
                                "ang_diam_arcsec": float(o["ang_diam"][0]), "bodies": [p]})
    return out


def _golden_max(f, a: float, b: float, tol: float = 1e-4) -> float:
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    while b - a > tol:
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return 0.5 * (a + b)


def greatest_elongations(j0: float, j1: float, planets=INNER) -> list[dict]:
    """Each local maximum of Mercury's and Venus's angle from the Sun; east (evening) or west (morning)."""
    out = []
    js = np.arange(j0 - 1, j1 + 2, 1.0)
    for p in planets:
        e = elongation(p, js)
        for k in range(1, len(js) - 1):
            if e[k] >= e[k - 1] and e[k] > e[k + 1]:
                jm = _golden_max(lambda j, p=p: float(elongation(p, j)), js[k - 1], js[k + 1])
                if j0 <= jm <= j1:
                    side = "east" if float(sun_minus_planet_lon(p, jm)) > 0 else "west"
                    o = O.planet(p, np.array([jm]))
                    out.append({"kind": "greatest elongation", "planet": p, "jd": jm,
                                "elong_deg": float(elongation(p, jm)), "side": side,
                                "sky": "evening" if side == "east" else "morning", "mag": float(o["mag"][0]),
                                "bodies": [p]})
    return out


def meteor_peaks(j0: float, j1: float, min_zhr: float) -> list[dict]:
    """The showers whose peak falls in the span, from the Sun's longitude at their peak."""
    out = []
    t0, t1 = O.from_jd(j0), O.from_jd(j1)
    for s in EV.SHOWERS:
        if s.zhr < min_zhr:
            continue
        seen = set()
        near = t0
        while near <= t1 + dt.timedelta(days=365):
            pk = EV.peak_time(s, near)
            key = round(O.jd(pk), 1)
            if t0 <= pk <= t1 and key not in seen:
                seen.add(key)
                out.append({"kind": "meteor shower", "name": s.name, "jd": O.jd(pk), "zhr": s.zhr,
                            "radiant_ra": s.ra_h * 15, "radiant_dec": s.dec, "parent": s.parent, "bodies": []})
            near += dt.timedelta(days=120)
            if near > t1:
                break
    return out


def bright_comets(bodies, j0: float, j1: float, max_mag: float) -> list[dict]:
    """Comets from the orbit list forecast brighter than max_mag at least once in the span, each at its brightest
    (15 degrees or more from the Sun)."""
    if bodies is None or not len(bodies.q):
        return []
    from . import catalogs as C
    ok = np.where(C.sanity(bodies))[0]
    if not len(ok):
        return []
    days = np.arange(j0, j1 + 1, 1.0)
    mags = np.full((len(ok), len(days)), np.inf)
    for i, j in enumerate(days):
        o = C.observe(bodies, float(j), ok)
        m = np.where(np.isfinite(o["mag"]) & (o["elong"] > 15), o["mag"], np.inf)
        mags[:, i] = m
    best = mags.min(axis=1)
    out = []
    for k in np.where(best <= max_mag)[0]:
        i = int(np.argmin(mags[k]))
        idx = int(ok[k])
        out.append({"kind": "comet", "name": bodies.names[idx], "designation": bodies.designations[idx],
                    "jd": float(days[i]), "mag": float(best[k]), "forecast": True, "bodies": []})
    return sorted(out, key=lambda e: e["mag"])


# ============================================================================ seen from the site
def _night_of(t: dt.datetime, tzi) -> tuple[dt.date, list[dt.datetime]]:
    """The local night that t falls in (noon to noon) and its times every NIGHT_STEP_MIN."""
    loc = t.astimezone(tzi)
    day = (loc - dt.timedelta(hours=12)).date()
    start = dt.datetime(day.year, day.month, day.day, 12, tzinfo=tzi)
    n = 24 * 60 // NIGHT_STEP_MIN
    return day, [start + dt.timedelta(minutes=NIGHT_STEP_MIN * i) for i in range(n + 1)]


def _radec_at(e: dict, ts: list[dt.datetime]) -> tuple[np.ndarray, np.ndarray] | None:
    """Where the event's body is through the night (the first of a pair, which is close to the other): J2000."""
    js = np.array([O.jd(t) for t in ts])
    if e["kind"] == "meteor shower":
        return np.full(len(ts), e["radiant_ra"]), np.full(len(ts), e["radiant_dec"])
    if e.get("bodies"):
        b = e["bodies"][-1] if e["bodies"][0] == "Moon" else e["bodies"][0]
        ra, dec = positions([b], js)[b]
        return ra, dec
    if "ra" in e and "dec" in e:
        return np.full(len(ts), e["ra"]), np.full(len(ts), e["dec"])
    return None


def seen_from(e: dict, lat: float, lon: float, tzi, min_alt: float, horizon=None) -> dict:
    """Whether the event can be seen from the site on its night in the dark, and when: {"visible", "from", "to",
    "best", "best_alt", "dark_sun"}."""
    from .whatsup import alt_az_arrays
    t = O.from_jd(e["jd"])
    day, ts = _night_of(t, tzi)
    sun_lim = TWILIGHT_SUN if set(e.get("bodies") or []) & set(INNER) else DARK_SUN
    sun = np.array([sky.sun_alt(x, lat, lon) for x in ts])
    rd = _radec_at(e, ts)
    if rd is None:
        return {"night": day.isoformat(), "visible": None}
    # each time's own position: the Moon crosses several degrees in a night
    alts = np.empty(len(ts))
    azs = np.empty(len(ts))
    for i, x in enumerate(ts):
        a, z = alt_az_arrays(np.array([rd[0][i]]), np.array([rd[1][i]]), lat, lon, [x])
        alts[i], azs[i] = a[0, 0], z[0, 0]
    floor = np.array([sky.horizon_alt(horizon, z) for z in azs]) if horizon else 0.0
    ok = (sun < sun_lim) & (alts >= np.maximum(min_alt, floor))
    if not ok.any():
        best = int(np.argmax(np.where(sun < sun_lim, alts, -90)))
        return {"night": day.isoformat(), "visible": False, "dark_sun": sun_lim,
                "best_alt": float(alts[best]) if (sun < sun_lim).any() else None}
    idx = np.flatnonzero(ok)
    best = int(idx[np.argmax(alts[idx])])
    return {"night": day.isoformat(), "visible": True, "from": ts[int(idx[0])], "to": ts[int(idx[-1])],
            "best": ts[best], "best_alt": float(alts[best]), "dark_sun": sun_lim}


# ============================================================================ all together
def find(start: dt.datetime, days: float, settings: dict, comets=None, eclipses: list | None = None) -> list[dict]:
    """Every highlight from start for `days`, in time order, each seen from the site (settings["site"])."""
    hs = settings.get("highlights") or {}
    site = settings["site"]
    lat, lon = float(site["latitude"]), float(site["longitude"])
    tzi = start.tzinfo
    j0 = O.jd(start)
    j1 = j0 + float(days)
    kinds = set(hs.get("kinds") or KINDS)
    ev: list[dict] = []
    if "close pair" in kinds:
        ev += close_pairs(j0, j1, float(hs.get("close_pair_deg", 3.0)))
    if "opposition" in kinds:
        ev += oppositions(j0, j1)
    if "greatest elongation" in kinds:
        ev += greatest_elongations(j0, j1)
    if "meteor shower" in kinds:
        ev += meteor_peaks(j0, j1, float(settings.get("sky", {}).get("meteor_min_zhr", 5)))
    if "comet" in kinds:
        ev += bright_comets(comets, j0, j1, float(hs.get("comet_max_mag", 8.0)))
    min_alt = float(hs.get("min_altitude_deg", 10.0))
    for e in ev:
        e["time"] = O.from_jd(e["jd"])
        e["seen"] = seen_from(e, lat, lon, tzi, min_alt, site.get("horizon") or None)
        e["title"] = title(e)
    if "eclipse" in kinds:
        for x in eclipses or []:
            ev.append(_eclipse(x))
    return sorted(ev, key=lambda e: e["time"])


def _eclipse(x: dict) -> dict:
    """An eclipse from eclipses.find as a highlight; its visibility is the eclipse's own."""
    e = {"kind": "eclipse", "time": x["greatest"], "jd": O.jd(x["greatest"]), "eclipse": x["kind"],
         "type": x.get("type", ""), "confirmed": bool(x.get("confirmed")), "bodies": []}
    e["seen"] = {"visible": bool(x.get("visible")) if x.get("confirmed") else None,
                 "contacts": x.get("visible_contacts") or []}
    e["title"] = title(e)
    return e


def title(e: dict) -> str:
    k = e["kind"]
    if k == "close pair":
        a, b = e["a"], e["b"]
        return f"{a} and {b} {e['sep_deg']:.1f}° apart"
    if k == "opposition":
        return f"{e['planet']} at opposition (magnitude {e['mag']:.1f}, {e['ang_diam_arcsec']:.0f}\" across)"
    if k == "greatest elongation":
        return (f"{e['planet']} at greatest {e['side']}ern elongation, {e['elong_deg']:.1f}° from the Sun "
                f"({e['sky']} sky)")
    if k == "meteor shower":
        return f"{e['name']} meteor shower at its peak (ZHR {e['zhr']:g})"
    if k == "comet":
        return f"Comet {e['name']} at its brightest, forecast magnitude {e['mag']:.1f}"
    if k == "eclipse":
        what = f"{e['type']} {e['eclipse']} eclipse".strip() if e.get("type") else f"{e['eclipse']} eclipse"
        return what[0].upper() + what[1:] if e.get("confirmed") else f"Possible {e['eclipse']} eclipse"
    return k


def when_text(e: dict, tzi) -> str:
    """Whether and when it can be seen, in words, local time."""
    s = e.get("seen") or {}
    if e["kind"] == "eclipse":
        if s.get("visible") is None:
            return "whether it can be seen from here needs JPL Horizons (internet)"
        return ("seen from here: " + ", ".join(s.get("contacts") or [])) if s.get("visible") else "not seen from here"
    if s.get("visible") is None:
        return ""
    sky_ = "in twilight" if s.get("dark_sun") == TWILIGHT_SUN else "in the dark"
    if not s.get("visible"):
        return f"not seen from here {sky_} that night"
    return (f"seen from here {sky_}, {s['from'].astimezone(tzi):%H:%M} to {s['to'].astimezone(tzi):%H:%M}, best "
            f"{s['best'].astimezone(tzi):%H:%M} at {s['best_alt']:.0f}°")


def line(e: dict, tzi) -> str:
    t = e["time"].astimezone(tzi)
    w = when_text(e, tzi)
    note = " The brightness is a forecast." if e["kind"] == "comet" else ""
    return f"{t:%a %Y-%m-%d %H:%M}  {e['title']}." + (f" {w[0].upper()}{w[1:]}." if w else "") + note


def jsonable(e: dict, tzi) -> dict:
    def conv(v):
        if isinstance(v, dt.datetime):
            return v.astimezone(tzi).isoformat()
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        if isinstance(v, list):
            return [conv(x) for x in v]
        if isinstance(v, float):
            return round(v, 6)
        return v
    out = {k: conv(v) for k, v in e.items()}
    out["text"] = line(e, tzi)
    return out


# ============================================================================ the command
def run(settings: dict, start: dt.datetime, days: float, lib, out, rep, offline: bool = False) -> dict:
    """highlights.txt and highlights.json in out; the summary and the outputs."""
    from pathlib import Path

    from astrocore.events import write_json
    hs = settings.get("highlights") or {}
    kinds = set(hs.get("kinds") or KINDS)
    lib, out = Path(lib), Path(out)
    tzi = start.tzinfo
    comets, notes = None, []
    if "comet" in kinds:
        from . import targets as T
        from .whatsup import _orbit_lists
        bodies, lists_note = _orbit_lists(settings.get("catalogs") or {}, None, [T.COMET], lib, offline, rep, settings)
        comets = bodies.get(T.COMET)
        notes += [n for n in lists_note if n.startswith("comets")]
    ecl = []
    if "eclipse" in kinds:
        from .whatsup import upcoming_eclipses
        try:
            ecl = upcoming_eclipses(settings, start, float(days) / 30.44, lib, rep, offline=offline)
        except Exception as e:  # noqa: BLE001 - the rest of the calendar still stands
            notes.append(f"eclipses not worked out ({type(e).__name__}: {e})")
    ev = find(start, days, settings, comets, ecl)
    site = settings["site"]
    head = (f"Highlights from {start:%Y-%m-%d} for {days:g} days, seen from {float(site['latitude']):.3f}, "
            f"{float(site['longitude']):.3f} (times {start.tzname()})")
    lines = [head, ""] + [line(e, tzi) for e in ev]
    if not ev:
        lines.append("Nothing in this time.")
    lines += ["", "Close pairs are geocentric: from your site the Moon can be up to a degree off. Comets' brightness is "
              "a forecast from JPL's orbit list, and comets often differ from it by a magnitude or more."]
    lines += notes
    out.mkdir(parents=True, exist_ok=True)
    (out / "highlights.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(out / "highlights.json", {"start": start.isoformat(), "days": days, "site": site,
                                         "timezone": start.tzname(), "notes": notes,
                                         "events": [jsonable(e, tzi) for e in ev]})
    for ln in lines:
        rep.say(ln)
    counts = {k: sum(1 for e in ev if e["kind"] == k) for k in KINDS}
    return {"count": len(ev), "visible": sum(1 for e in ev if (e.get("seen") or {}).get("visible")),
            "by_kind": counts,
            "outputs": {"highlights": str(out / "highlights.txt"), "json": str(out / "highlights.json")}}

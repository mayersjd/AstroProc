"""Where to go for an eclipse: the path of a solar eclipse over the Earth, or where a lunar one can be seen whole, and
several places side by side (#1297). The geometry is in shadow.py, the map of the land in landmap.py.

`run` writes, into its folder:
    path.txt, path.json             the path and the places, to read and for programs
    path.csv, places.csv            the points along the path; the places
    path.kml, path.geojson          the lines, the points and the places, for other map programs
    map.png, places.png             the whole path; the places close up

The path is that of a smooth Moon at sea level. The times at a place are worked out with the Moon's real edge
(edge.py), as the shooting plan's are. Times are UT, or a place's own time where its time zone is known: a place that
is only coordinates has none, and never gets another site's.
"""
from __future__ import annotations

import csv
import datetime as dt
import functools
import json
import math
from pathlib import Path

import numpy as np
from astrocore import site as SITES
from astrocore import sunmoon as SM

from . import edge as E
from . import landmap as L
from . import shadow as S
from .sky import compass, tzinfo_for

LONGEST_S = 480.0           # second and third contact are within this of the middle on the centre line
NEAR_LIMIT_KM = 10.0        # closer to a limit than this, the Moon's mountains and the map's own error count
LUNAR = ("P1", "U1", "U2", "max", "U3", "U4", "P4")
CONTACT_TEXT = {"P1": "the outer shadow's first touch", "U1": "the partial eclipse begins", "U2": "totality begins",
                "max": "greatest eclipse", "U3": "totality ends", "U4": "the partial eclipse ends",
                "P4": "the outer shadow's last touch"}


class NoPath(ValueError):
    """No eclipse on that date."""


# ============================================================================ the places
def read_place(text: str, saved: dict | None = None) -> dict:
    """A place from the command line: "Luxor=25.69,32.64", with its height (m) and its time zone if you like
    ("Luxor=25.69,32.64,80,Africa/Cairo"), or the name of a saved site. Raises ValueError."""
    name, eq, rest = text.partition("=")
    if not eq:
        try:
            s = SITES.by_name(saved if saved is not None else SITES.load_all(), text.strip())
        except (KeyError, ValueError) as e:
            raise ValueError(f"'{text}' is neither a saved site nor NAME=LAT,LON: {e.args[0]}") from e
        return {"name": s["name"], "lat": s["latitude"], "lon": s["longitude"], "h": s["elevation_m"],
                "zone": s["timezone"]}
    parts = [p.strip() for p in rest.split(",")]
    zone = parts.pop() if parts and parts[-1] and not _is_number(parts[-1]) else None
    if not name.strip() or len(parts) not in (2, 3) or not all(_is_number(p) for p in parts):
        raise ValueError(f"'{text}': a place is NAME=LAT,LON (west negative), then its height in metres and its time "
                         "zone if you like: Luxor=25.69,32.64,80,Africa/Cairo")
    lat, lon, h = (*map(float, parts), 0.0)[:3]
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"'{text}': the latitude is -90 to 90 and the longitude -180 to 180, in that order")
    if zone:
        try:
            tzinfo_for(zone)
        except (KeyError, ValueError, OSError) as e:
            raise ValueError(f"'{text}': no time zone is called '{zone}' (they are like Africa/Cairo)") from e
    return {"name": name.strip(), "lat": lat, "lon": lon, "h": h, "zone": zone}


def _is_number(s: str) -> bool:
    try:
        return math.isfinite(float(s))
    except ValueError:
        return False


def own_site(site: dict) -> list[dict]:
    """The settings' site as the one place, when no place is named; none when there is no site."""
    if site.get("latitude") is None or site.get("longitude") is None:
        return []
    return [{"name": site.get("name") or "Your site", "lat": float(site["latitude"]), "lon": float(site["longitude"]),
             "h": float(site.get("elevation_m") or 0.0), "zone": site.get("timezone") or None}]


def place_tz(p: dict):
    return tzinfo_for(p["zone"]) if p.get("zone") else dt.timezone.utc


# ============================================================================ the eclipse
def find(day: dt.date) -> tuple[str, dict]:
    """("solar", sunmoon.solar_eclipse) or ("lunar", sunmoon.lunar_eclipse) for a date (UT, or a day either side of
    it for a place far from Greenwich). Raises NoPath, which names the next ones."""
    noon = dt.datetime(day.year, day.month, day.day, 12, tzinfo=dt.timezone.utc)
    start = noon - dt.timedelta(hours=26)
    sol = SM.solar_eclipse(start, hours=52)
    if sol["type"]:
        return "solar", sol
    lun = SM.lunar_eclipse(start, hours=52)
    if lun["type"]:
        return "lunar", lun
    raise NoPath(f"no eclipse on {day.isoformat()}{_next_ones(noon)}")


def _next_ones(after: dt.datetime) -> str:
    from .eclipses import candidates
    got = {}
    for c in candidates(after, after + dt.timedelta(days=420)):
        kind = c["kind"]
        if kind in got:
            continue
        e = (SM.solar_eclipse if kind == "solar" else SM.lunar_eclipse)(c["syzygy"] - dt.timedelta(hours=18), hours=36)
        if e["type"]:
            got[kind] = f"{e['max']:%Y-%m-%d}, {kind}"
    return f" (the next ones: {'; '.join(sorted(got.values()))})" if got else ""


# ============================================================================ a solar eclipse's path
def _full(lat: float, lon: float, t: dt.datetime) -> tuple[float, str]:
    """How long totality or the ring lasts at a point of the centre line (s), and which it is."""
    ground = S.to_vector(lat, lon)

    def out(sec: float) -> float:
        ax = S.axis(t + dt.timedelta(seconds=sec))
        return float(S.outside(ax, S.turn(ground, ax.gst)[None])[0])

    def cross(far: float) -> float:
        a, b = 0.0, far
        for _ in range(16):
            m = (a + b) / 2
            a, b = (m, b) if out(m) < 0 else (a, m)
        return (a + b) / 2
    ax = S.axis(t)
    end = ax.apex_km - float((S.turn(ground, ax.gst) - ax.moon) @ ax.along)
    return cross(LONGEST_S) - cross(-LONGEST_S), "total" if end > 0 else "annular"


def _row(t: dt.datetime, at: tuple[float, float], p: S.Path) -> dict:
    lat, lon = at
    seconds, kind = _full(lat, lon, t)
    c = SM.circumstances(t, lat, lon)
    north, south = S.limits(t) if t not in (p.centre[0][0], p.centre[-1][0]) else (None, None)     # none at its ends
    return {"time": t, "lat": lat, "lon": lon, "type": kind, "seconds": seconds, "sun_alt": max(c["sun_alt"], 0.0),
            "sun_az": c["sun_az"], "north": north, "south": south,
            "width_km": sum(S.distance(lat, lon, p.lines[k])[0] for k in ("north", "south")) if north and south else None}


def along(p: S.Path, step_min: float) -> list[dict]:
    """The centre line at whole steps of the clock, with its two ends."""
    if not p.centre:
        return []
    a, b = p.centre[0], p.centre[-1]
    step = step_min * 60
    first = math.ceil(a[0].timestamp() / step)
    times = [dt.datetime.fromtimestamp(k * step, dt.timezone.utc)
             for k in range(first, math.floor(b[0].timestamp() / step) + 1)]
    mids = [(t, S.centre(S.axis(t))) for t in times]
    return [_row(t, at, p) for t, at in ((a[0], a[1:]), *((t, c) for t, c in mids if c), (b[0], b[1:]))]


def longest(rows: list[dict], p: S.Path) -> dict:
    """Where on the centre line totality lasts longest (for an annular eclipse, where the ring does)."""
    i = max(range(len(rows)), key=lambda k: rows[k]["seconds"])
    a, b = rows[max(i - 1, 0)]["time"], rows[min(i + 1, len(rows) - 1)]["time"]
    span = (b - a).total_seconds()

    def lasts(sec: float) -> float:
        t = a + dt.timedelta(seconds=sec)
        c = S.centre(S.axis(t))
        return _full(*c, t)[0] if c else 0.0
    best = max(np.linspace(0, span, 13), key=lasts)
    t = a + dt.timedelta(seconds=round(float(best)))
    c = S.centre(S.axis(t))
    got = _row(t, c, p) if c else rows[i]
    return got if got["seconds"] >= rows[i]["seconds"] else rows[i]


def kind_of(rows: list[dict]) -> str:
    kinds = {r["type"] for r in rows}
    return "partial" if not kinds else kinds.pop() if len(kinds) == 1 else "hybrid"


# ============================================================================ a place in a solar eclipse
def at_place(pl: dict, middle: dt.datetime, p: S.Path) -> dict:
    """What a place gets of the solar eclipse. `kind`: total, annular, partial or None; second and third contact
    only where both the Moon's real edge and a smooth one give them, so that none is printed where they are unsure."""
    lat, lon, h = pl["lat"], pl["lon"], pl["h"]
    lc = SM.local_circumstances(middle - dt.timedelta(hours=5), lat, lon, h, hours=10)
    out = {**pl, "kind": lc["type"], "magnitude": lc["magnitude"], "obscuration": lc["obscuration"], "notes": [],
           "C1": lc["C1"], "C2": None, "max": lc["max"], "C3": None, "C4": lc["C4"], "seconds": None,
           "sun_alt": None, "sun_az": None, "centre_km": None, "limit_km": None}
    if p.centre and p.north and p.south:
        out.update(_from_lines(lat, lon, p))
    if not lc["type"]:
        out["notes"].append("No eclipse here.")
        return out
    c = SM.circumstances(lc["max"], lat, lon, h)
    out["sun_alt"], out["sun_az"] = c["sun_alt"], c["sun_az"]
    e = E.contacts(lc, lat, lon, h)
    ring = c["sd_moon_umbral_deg"] < c["sd_sun_deg"]
    if e.c2 and lc["C2"]:
        out.update(kind="annular" if ring else "total", C2=e.c2, C3=e.c3, seconds=e.seconds, edge=e.kind)
    elif e.c2 or lc["C2"]:
        out["kind"] = "partial"
        out["notes"].append(f"On the very limit: whether there is {'a whole ring' if ring else 'totality'} here depends on "
                            "the Moon's mountains. Go further in.")
    out["notes"] += _notes(out, ring, bool(p.centre))
    return out


def _from_lines(lat: float, lon: float, p: S.Path) -> dict:
    km, la, lo = S.distance(lat, lon, p.centre)
    side, lim = min(((k, S.distance(lat, lon, p.lines[k])) for k in ("north", "south")), key=lambda kv: kv[1][0])
    return {"centre_km": km, "centre_az": S.bearing(lat, lon, la, lo), "limit": side, "limit_km": lim[0]}


def _notes(x: dict, ring: bool, central: bool) -> list[str]:
    out = []
    what = "the ring" if ring else "totality"
    if x["sun_alt"] <= 0:
        out.append("The Sun is below the horizon at the greatest eclipse.")
    elif x["sun_alt"] < 10:
        out.append(f"The Sun is only {x['sun_alt']:.0f}° up: a clear, low horizon is needed.")
    if x["C2"] and x["limit_km"] is not None and x["limit_km"] < NEAR_LIMIT_KM:
        out.append(f"Close to the limit ({x['limit_km']:.0f} km): {what} is short, and a small error in the place or the "
                   "path changes its length a lot.")
    if x["kind"] == "partial" and central:
        out.append(f"Outside the path: no {'ring' if ring else 'totality'}. The solar filter and the eclipse glasses stay "
                   "on for the whole eclipse.")
    elif x["kind"] == "annular":
        out.append("The solar filter and the eclipse glasses stay on, during the ring too.")
    return out


# ============================================================================ a lunar eclipse
def _under(t: dt.datetime) -> tuple[np.ndarray, float]:
    g = SM.geocentric(t)
    return S.vector(*g["moon"]), SM.positions(t, 0.0, 0.0)["lst"]


def moon_up(e: dict, lat: np.ndarray, lon: np.ndarray, first: str = "U1", last: str = "U4") -> np.ndarray:
    """0 where nothing of the eclipse is seen, 1 where a part of it is, 2 where all of it is, from contact `first` to
    `last` (the Moon's middle above a flat horizon)."""
    a, b = (e[k] for k in (first, last))
    steps = 24
    up = np.zeros((steps + 1, *lat.shape), bool)
    ground = S.to_vector(lat, lon)
    normal = np.stack([np.cos(np.radians(lat)) * np.cos(np.radians(lon)), np.cos(np.radians(lat)) * np.sin(np.radians(lon)),
                       np.sin(np.radians(lat))], axis=-1)
    for k in range(steps + 1):
        moon, gst = _under(a + (b - a) * (k / steps))
        up[k] = ((S.turn(moon, -gst) - ground) * normal).sum(-1) > 0
    return np.where(up.all(0), 2, np.where(up.any(0), 1, 0))


def lunar_span(e: dict) -> tuple[str, str]:
    """The contacts that the whole eclipse lies between: the umbra's, or the outer shadow's for a penumbral one."""
    return ("U1", "U4") if e["U1"] else ("P1", "P4")


def at_place_lunar(pl: dict, e: dict) -> dict:
    alts = {k: SM.moon_sky(e[k], pl["lat"], pl["lon"], pl["h"]) for k in LUNAR if e[k]}
    first, last = lunar_span(e)
    seen = int(moon_up(e, np.array([pl["lat"]]), np.array([pl["lon"]]), first, last)[0])
    return {**pl, "seen": ("none", "part", "all")[seen], "alt": {k: v["alt"] for k, v in alts.items()},
            "az": {k: v["az"] for k, v in alts.items()}, **{k: e[k] for k in LUNAR if e[k]}, "notes": []}


# ============================================================================ in words
def lasts(seconds: float | None) -> str:
    if seconds is None:
        return "none"
    s = int(seconds)                                               # never longer than it is
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def deg(lat: float, lon: float) -> str:
    return f"{abs(lat):.3f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.3f}° {'E' if lon >= 0 else 'W'}"


def _delta_t_line(t: dt.datetime) -> str:
    return (f"Worked out offline with a delta T of {SM.delta_t(t.year + t.month / 12):.1f} s (the Earth's rotation: a second "
            "more moves the path 0.004° west)")


def solar_lines(e: dict, kind: str, rows: list[dict], best: dict | None, step: float) -> list[str]:
    t = e["max"]
    out = [f"{kind.capitalize()} solar eclipse of {t:%Y-%m-%d}, greatest at {t:%H:%M} UT."]
    if not rows:
        return [*out, "The middle of the Moon's shadow misses the Earth, so there is no path to stand in."]
    what = "The ring" if best["type"] == "annular" else "Totality"
    out += [f"{what} lasts longest, {lasts(best['seconds'])}, at {deg(best['lat'], best['lon'])} at {best['time']:%H:%M} "
            f"UT, with the Sun {best['sun_alt']:.0f}° up. The path is {best['width_km']:.0f} km wide there.",
            f"The path, every {step:g} minutes (UT), for a smooth Moon at sea level. The Moon's mountains move the limits "
            f"by up to about 3 km. {_delta_t_line(t)}.", "",
            "UT        centre line           northern limit        southern limit        lasts         Sun         width"]
    for r in rows:
        lim = [deg_short(r[k]) for k in ("north", "south")]
        long = lasts(r["seconds"]) + (" ring" if kind == "hybrid" and r["type"] == "annular" else "")
        out.append(f"{r['time']:%H:%M:%S}  {deg_short((r['lat'], r['lon'])):20}  {lim[0]:20}  {lim[1]:20}  "
                   f"{long:12}  {r['sun_alt']:2.0f}° {compass(r['sun_az']):3}  "
                   + (f"{r['width_km']:4.0f} km" if r["width_km"] else ""))
    return out


def deg_short(at: tuple[float, float] | None) -> str:
    if at is None:
        return "-"
    return f"{abs(at[0]):.2f} {'N' if at[0] >= 0 else 'S'} {abs(at[1]):.2f} {'E' if at[1] >= 0 else 'W'}"


def _clock(p: dict) -> str:
    zone = "this computer's time zone" if p.get("zone") == "local" else p.get("zone")
    return f"times in {zone}" if zone else "times in UT: this place has no time zone set"


def place_lines(x: dict) -> list[str]:
    """One place of a solar eclipse."""
    tz = place_tz(x)
    out = [f"{x['name']} ({deg(x['lat'], x['lon'])}; {_clock(x)})"]
    if x["kind"]:
        if x["C2"]:
            word = "Totality" if x["kind"] == "total" else "The ring"
            out.append(f"  {word}: {lasts(x['seconds'])}, {_hms(x['C2'], tz)} to {_hms(x['C3'], tz)}"
                       + (", with the Moon's real edge" if x.get("edge") == "real" else ", for a smooth Moon"))
        else:
            out.append(f"  Partial: {min(x['magnitude'], 0.999) * 100:.1f} % of the Sun's width covered at "
                       f"{_hms(x['max'], tz)}")
        out.append(f"  The partial eclipse runs {_hms(x['C1'], tz)} to {_hms(x['C4'], tz)}. At the greatest, the Sun is "
                   f"{x['sun_alt']:.0f}° up towards {compass(x['sun_az'])}.")
    if x["centre_km"] is not None:
        out.append(f"  The centre line is {x['centre_km']:.0f} km to the {compass(x['centre_az'])}, the {x['limit']}ern limit "
                   f"{x['limit_km']:.0f} km away.")
    return out + [f"  {n}" for n in x["notes"]]


def shown(x: dict) -> dict:
    """A place in a few words for a table: what happens here, for how long, when, how high, how far to the middle."""
    tz = place_tz(x)
    when = lambda t: f"{t.astimezone(tz):%Y-%m-%d %H:%M}" + ("" if x.get("zone") else " UT")   # noqa: E731
    if "seen" in x:
        return {"here": {"all": "All of it", "part": "Some of it", "none": "None of it"}[x["seen"]], "lasts": "",
                "when": when(x["max"]), "height": f"{x['alt']['max']:.0f}°", "centre": "", "limit": ""}
    if not x["kind"]:
        here, lasting = "No eclipse", ""
    elif x["C2"]:
        here, lasting = x["kind"].capitalize(), lasts(x["seconds"])
    else:
        here, lasting = f"Partial, {min(x['magnitude'], 0.999) * 100:.1f} %", ""
    km = x["centre_km"]
    return {"here": here, "lasts": lasting, "when": when(x["max"]) if x["max"] else "",
            "height": "" if x["sun_alt"] is None else f"{x['sun_alt']:.0f}°",
            "centre": "" if km is None else f"{km:.0f} km {compass(x['centre_az'])}",
            "limit": "" if km is None else f"{x['limit_km']:.0f} km"}


def _hms(t: dt.datetime, tz) -> str:
    return f"{t.astimezone(tz):%H:%M:%S}"


def lunar_lines(e: dict) -> list[str]:
    t = e["max"]
    out = [f"{e['type'].capitalize()} lunar eclipse of {t:%Y-%m-%d}, greatest at {t:%H:%M} UT. Its times are the same "
           "everywhere:"]
    out += [f"  {e[k]:%H:%M} UT  {CONTACT_TEXT[k]}" for k in LUNAR if e[k]]
    first, last = lunar_span(e)
    return [*out, "The map shows where the Moon is up for "
            + ("the whole of it" if first == "P1" else "all of the umbra's part, the part that is easy to see") + ", or for some of it."]


def place_lines_lunar(x: dict, e: dict) -> list[str]:
    tz = place_tz(x)
    seen = {"all": "All of it can be seen", "part": "A part of it can be seen", "none": "The Moon is down: none of it is seen"}
    return [f"{x['name']} ({deg(x['lat'], x['lon'])}; {_clock(x)})", f"  {seen[x['seen']]}.",
            "  The Moon's height: " + ", ".join(f"{e[k].astimezone(tz):%H:%M} {x['alt'][k]:.0f}° ({CONTACT_TEXT[k]})"
                                                for k in LUNAR if e[k])]


# ============================================================================ for other map programs
def _cut(line: list) -> list[list[tuple[float, float]]]:
    """(longitude, latitude) pieces of a line, cut where it crosses the date line."""
    out: list[list[tuple[float, float]]] = [[]]
    for _t, lat, lon in line:
        if out[-1] and abs(lon - out[-1][-1][0]) > 180:
            lo, la = out[-1][-1]
            edge = math.copysign(180.0, lo)
            f = (edge - lo) / (lon + 2 * edge - lo)
            out[-1].append((edge, la + f * (lat - la)))
            out.append([(-edge, la + f * (lat - la))])
        out[-1].append((lon, lat))
    return [[(round(a, 5), round(b, 5)) for a, b in p] for p in out if len(p) > 1]


LINE_NAMES = {"centre": "Centre line", "north": "Northern limit", "south": "Southern limit"}


def geojson(title: str, p: S.Path, rows: list[dict], places: list[dict]) -> dict:
    """The path for other programs, as RFC 7946 has it: longitude first, and lines cut at the date line."""
    fs = [{"type": "Feature", "properties": {"name": LINE_NAMES[k], "line": k},
           "geometry": {"type": "MultiLineString", "coordinates": _cut(line)}} for k, line in p.lines.items() if line]
    fs += [_point(f"{r['time']:%H:%M} UT", r["lat"], r["lon"], {"time": r["time"].isoformat(timespec="seconds"), "type": r["type"],
                  "seconds": round(r["seconds"], 1), "sun_alt_deg": round(r["sun_alt"], 1)}) for r in rows]
    fs += [_point(x["name"], x["lat"], x["lon"], {"place": True, "type": x["kind"],
                  "seconds": x["seconds"] and round(x["seconds"], 1)}) for x in places]
    return {"type": "FeatureCollection", "name": title, "features": fs}


def _point(name: str, lat: float, lon: float, more: dict) -> dict:
    return {"type": "Feature", "properties": {"name": name, **more},
            "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]}}


def kml(title: str, p: S.Path, rows: list[dict], places: list[dict]) -> str:
    """The same as KML, which Google Earth and many phone apps open."""
    from xml.sax.saxutils import escape

    def mark(name: str, about: str, lat: float, lon: float) -> str:
        return (f"<Placemark><name>{escape(name)}</name><description>{escape(about)}</description>"
                f"<Point><coordinates>{lon:.5f},{lat:.5f}</coordinates></Point></Placemark>")
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{escape(title)}</name>",
           '<Style id="centre"><LineStyle><color>ff32c8ff</color><width>3</width></LineStyle></Style>',
           '<Style id="limit"><LineStyle><color>ffffffff</color><width>2</width></LineStyle></Style>']
    for k, line in p.lines.items():
        parts = "".join("<LineString><tessellate>1</tessellate><coordinates>"
                        + " ".join(f"{a},{b}" for a, b in piece) + "</coordinates></LineString>" for piece in _cut(line))
        if parts:
            out.append(f"<Placemark><name>{LINE_NAMES[k]}</name><styleUrl>#{'centre' if k == 'centre' else 'limit'}</styleUrl>"
                       f"<MultiGeometry>{parts}</MultiGeometry></Placemark>")
    out.append("<Folder><name>Along the centre line</name>")
    out += [mark(f"{r['time']:%H:%M} UT", f"{r['type']}, {lasts(r['seconds'])}, the Sun {r['sun_alt']:.0f}° up", r["lat"], r["lon"])
            for r in rows]
    out.append("</Folder>")
    if places:
        out.append("<Folder><name>Places</name>")
        out += [mark(x["name"], "\n".join(place_lines(x)[1:]).strip(), x["lat"], x["lon"]) for x in places]
        out.append("</Folder>")
    return "\n".join([*out, "</Document></kml>", ""])


# ============================================================================ the pictures
PATH_COLOUR, CENTRE_COLOUR, PLACE_COLOUR, TEXT = (232, 170, 60), (255, 214, 120), (90, 220, 255), (235, 235, 235)
SEEN = {2: ("all of it is seen", (96, 128, 190)), 1: ("some of it is seen", (58, 78, 120))}
W, H = 1400, 960


def _label(d, xy: tuple[float, float], text: str, colour, font, taken: list, dot: float = 4.0) -> bool:
    """A name beside a dot, where it covers nothing named before; False when there is no room for it."""
    x, y = xy
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=font)
    w, h = x1 - x0, y1 - y0 + 4
    for a, b in ((x + dot + 4, y - h / 2), (x - dot - 4 - w, y - h / 2), (x - w / 2, y - dot - h - 3), (x - w / 2, y + dot + 3)):
        box = (a - 2, b - 1, a + w + 2, b + h + 1)
        if box[0] < 2 or box[2] > W - 2 or box[1] < 36 or box[3] > H - 34:
            continue
        if all(box[2] < t[0] or box[0] > t[2] or box[3] < t[1] or box[1] > t[3] for t in taken):
            taken.append(box)
            d.text((a, b - y0), text, fill=colour, font=font, stroke_width=2, stroke_fill=(12, 16, 26))
            return True
    return False


def _dots(d, view: L.View, items: list[tuple], font, taken: list) -> None:
    """Dots with names on the map: (lat, lon, name, colour, radius)."""
    shown = []
    for lat, lon, name, colour, r in items:
        x, y, far = (float(v) for v in view.to_px(lat, lon))
        if far < 120 and 0 <= x < W and 36 <= y < H - 34:
            taken.append((x - r, y - r, x + r, y + r))
            shown.append((x, y, name, colour, r))
    for x, y, name, colour, r in shown:
        d.ellipse([x - r, y - r, x + r, y + r], fill=colour, outline=(12, 16, 26))
        _label(d, (x, y), name, colour, font, taken, r)


def _towns(d, view: L.View, places: list[dict], font, taken: list, most: int = 60) -> None:
    """The largest cities on the map, each only where its name has room."""
    for c in L.cities():
        x, y, far = (float(v) for v in view.to_px(c["lat"], c["lon"]))
        if most and far < 120 and 0 <= x < W and 36 <= y < H - 34 and not any(c["name"] == p["name"] for p in places) \
                and _label(d, (x, y), c["name"], (178, 182, 190), font, taken, 2.5):
            d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=(178, 182, 190), outline=(12, 16, 26))
            most -= 1


def _captions(d, title: str, foot: str) -> None:
    from .charts import _font
    d.rectangle([0, 0, W, 34], fill=(8, 10, 18))
    d.rectangle([0, H - 32, W, H], fill=(8, 10, 18))
    d.text((14, 7), title, fill=TEXT, font=_font(17))
    d.text((14, H - 25), foot, fill=(170, 170, 180), font=_font(14))


def _band(img, view: L.View, p: S.Path):
    """The path, tinted, with its lines."""
    from PIL import Image, ImageDraw
    if p.north and p.south:
        edge = [*p.north, *reversed(p.south)]
        x, y, _far = view.to_px([q[1] for q in edge], [q[2] for q in edge])
        tint = Image.new("L", img.size, 0)
        ImageDraw.Draw(tint).polygon(list(zip(x.tolist(), y.tolist(), strict=True)), fill=90)
        img.paste(Image.new("RGB", img.size, PATH_COLOUR), (0, 0), tint)
    d = ImageDraw.Draw(img)
    for k, line in p.lines.items():
        if line:
            L.line(d, view, [q[1] for q in line], [q[2] for q in line], CENTRE_COLOUR if k == "centre" else PATH_COLOUR,
                   2 if k == "centre" else 1)
    return img, d


def _every(rows: list[dict], most: int) -> list[dict]:
    """At most so many of the points, at the roundest times."""
    for m in (5, 10, 15, 20, 30, 60):
        got = [r for r in rows if r["time"].minute % m == 0 and r["time"].second == 0]
        if len(got) <= most:
            return got
    return []


def solar_map(file: Path, title: str, p: S.Path, rows: list[dict], places: list[dict], close: bool = False) -> str:
    """The path over the land with its times; `close`: only around the places."""
    from .charts import _font
    if close:
        view = _around(places)
    else:
        mid = p.centre[len(p.centre) // 2]
        far = max(S.distance(mid[1], mid[2], [q, q])[0] for line in p.lines.values() for q in (line[0], line[-1]))
        view = L.View(mid[1], mid[2], min(far * 0.72, 9000), W, H)
    img, d = _band(L.draw(view), view, p)
    taken: list = []
    f = _font(14)
    _dots(d, view, [(x["lat"], x["lon"], x["name"], PLACE_COLOUR, 5) for x in places], _font(16), taken)
    ticks = rows if close else _every(rows, 12)
    _dots(d, view, [(r["lat"], r["lon"], f"{r['time']:%H:%M} UT, {lasts(r['seconds'])}", CENTRE_COLOUR, 4) for r in ticks], f, taken)
    _towns(d, view, places, f, taken)
    what = {"annular": "the ring lasts", "hybrid": "totality or the ring lasts"}.get(kind_of(rows), "totality lasts")
    _captions(d, title, f"Along the centre line: the time and how long {what}. A smooth Moon at sea level. Map: Natural Earth.")
    img.save(file)
    return str(file)


def _around(places: list[dict]) -> L.View:
    """A map with all the places on it, 300 km around the only one."""
    v = S.to_vector([x["lat"] for x in places], [x["lon"] for x in places])
    m = v.sum(0)
    lat, lon = S.to_place(m, 0.0)
    far = max(S.distance(float(lat), float(lon), [(None, x["lat"], x["lon"])] * 2)[0] for x in places)
    return L.View(float(lat), float(lon), min(max(300.0, far * 1.25), 12000.0), W, H)


def lunar_map(file: Path, title: str, e: dict, places: list[dict]) -> str:
    """Where the whole lunar eclipse is seen, and where some of it is."""
    from PIL import Image, ImageDraw

    from .charts import _font
    moon, gst = _under(e["max"])
    lat0, lon0 = (float(v) for v in S.to_place(moon * (S.A / np.linalg.norm(moon)), gst))
    view = L.View(lat0, lon0, 15500, W, H)
    img = L.draw(view)
    small = L.View(lat0, lon0, 1.0, W // 2, H // 2)
    small.px_km = view.px_km / 2
    lat, lon = small.places()
    ok = ~np.isnan(lat)
    zone = np.zeros(lat.shape, np.uint8)
    zone[ok] = moon_up(e, lat[ok], lon[ok], *lunar_span(e))
    for z, (_text, colour) in SEEN.items():
        tint = Image.fromarray(((zone == z) * 110).astype(np.uint8)).resize((W, H), Image.Resampling.BILINEAR)
        img.paste(Image.new("RGB", (W, H), colour), (0, 0), tint)
    d = ImageDraw.Draw(img)
    taken: list = [(0, H - 100, 260, H)]
    _dots(d, view, [(lat0, lon0, "the Moon overhead at the greatest eclipse", CENTRE_COLOUR, 4)], _font(14), taken)
    _dots(d, view, [(x["lat"], x["lon"], x["name"], PLACE_COLOUR, 5) for x in places], _font(16), taken)
    _towns(d, view, places, _font(14), taken, 40)
    for k, (text, colour) in enumerate(SEEN.values()):
        d.rectangle([14, H - 92 + 26 * k, 34, H - 76 + 26 * k], fill=tuple(min(255, c + 30) for c in colour))
        d.text((42, H - 93 + 26 * k), text[0].upper() + text[1:], fill=TEXT, font=_font(14))
    _captions(d, title, "The Moon above a flat horizon. Map: Natural Earth.")
    img.save(file)
    return str(file)


# ============================================================================ the command
def run(day: dt.date, places: list[dict], step_min: float, out: Path, rep) -> dict:
    """Everything the module's head lists, in `out`. Raises NoPath."""
    kind, e = find(day)
    out.mkdir(parents=True, exist_ok=True)
    got = (_solar if kind == "solar" else _lunar)(e, places, step_min, out)
    lines, title = got["lines"], got["title"]
    (out / "path.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    from astrocore.events import write_json
    for x in got["json"]["places"]:
        x["shown"] = shown(x)
        x["date"] = f"{(x.get('max') or e['max']).astimezone(place_tz(x)):%Y-%m-%d}"      # the eclipse's date there
    write_json(out / "path.json", jsonable({"title": title, "kind": kind, **got["json"]}))
    for ln in lines:
        rep.say(ln)
    files = {k: str(out / f) for k, f in (("path", "path.txt"), ("json", "path.json"), ("csv", "path.csv"),
             ("places", "places.csv"), ("kml", "path.kml"), ("geojson", "path.geojson")) if (out / f).is_file()}
    return {"kind": kind, "type": got["json"]["type"], "title": title, "lines": lines, "places": got["json"]["places"],
            "outputs": {**files, "images": got["images"]}}


@functools.lru_cache(maxsize=4)
def _worked(middle: dt.datetime, step: float) -> tuple[S.Path, list[dict], dict | None]:
    """The path, the points along it and where the eclipse lasts longest. Kept, so that comparing another place in
    the Planner is quick."""
    p = S.path(middle)
    rows = along(p, step)
    return p, rows, longest(rows, p) if rows else None


def _solar(e: dict, places: list[dict], step: float, out: Path) -> dict:
    p, rows, best = _worked(e["max"], step)
    kind = kind_of(rows)
    title = f"{kind.capitalize()} solar eclipse of {e['max']:%Y-%m-%d}"
    found = [at_place(pl, e["max"], p) for pl in places]
    lines = solar_lines(e, kind, rows, best, step)
    for x in found:
        lines += ["", *place_lines(x)]
    images = []
    if rows:
        images.append(solar_map(out / "map.png", title, p, rows, found))
        if found:
            images.append(solar_map(out / "places.png", f"{title}: the places", p, rows, found, close=True))
        _csv(out / "path.csv", [_flat_row(r) for r in rows])
        (out / "path.kml").write_text(kml(title, p, rows, found), encoding="utf-8")
        (out / "path.geojson").write_text(json.dumps(geojson(title, p, rows, found), ensure_ascii=False), encoding="utf-8")
    if found:
        _csv(out / "places.csv", [_flat_place(x) for x in found])
    return {"lines": lines, "title": title, "images": images,
            "json": {"type": kind, "greatest": e["max"], "delta_t_s": SM.delta_t(e["max"].year + e["max"].month / 12),
                     "longest": best, "path": rows, "places": found}}


def _lunar(e: dict, places: list[dict], _step: float, out: Path) -> dict:
    title = f"{e['type'].capitalize()} lunar eclipse of {e['max']:%Y-%m-%d}"
    found = [at_place_lunar(pl, e) for pl in places]
    lines = lunar_lines(e)
    for x in found:
        lines += ["", *place_lines_lunar(x, e)]
    if found:
        _csv(out / "places.csv", [{"name": x["name"], "lat": x["lat"], "lon": x["lon"], "seen": x["seen"],
                                   **{f"alt_{k}": round(v, 1) for k, v in x["alt"].items()}} for x in found])
    return {"lines": lines, "title": title, "images": [lunar_map(out / "map.png", title, e, found)],
            "json": {"type": e["type"], "greatest": e["max"], "contacts": {k: e[k] for k in LUNAR if e[k]},
                     "umbral_magnitude": e["umbral_magnitude"], "places": found}}


def _csv(file: Path, rows: list[dict]) -> None:
    with open(file, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _utc_text(t: dt.datetime | None) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds") if t else ""


def _flat_row(r: dict) -> dict:
    n, s = (r[k] or ("", "") for k in ("north", "south"))
    return {"time_utc": _utc_text(r["time"]), "lat": round(r["lat"], 4), "lon": round(r["lon"], 4), "type": r["type"],
            "seconds": round(r["seconds"], 1), "sun_alt": round(r["sun_alt"], 1), "sun_az": round(r["sun_az"], 1),
            "width_km": r["width_km"] and round(r["width_km"], 1), "north_lat": n[0] and round(n[0], 4),
            "north_lon": n[1] and round(n[1], 4), "south_lat": s[0] and round(s[0], 4), "south_lon": s[1] and round(s[1], 4)}


def _flat_place(x: dict) -> dict:
    return {"name": x["name"], "lat": x["lat"], "lon": x["lon"], "type": x["kind"] or "none",
            "seconds": "" if x["seconds"] is None else round(x["seconds"], 1), "magnitude": round(x["magnitude"], 4),
            **{f"{k}_utc": _utc_text(x[k]) for k in ("C1", "C2", "max", "C3", "C4")},
            "sun_alt": "" if x["sun_alt"] is None else round(x["sun_alt"], 1),
            "sun_az": "" if x["sun_az"] is None else round(x["sun_az"], 1),
            "centre_km": "" if x["centre_km"] is None else round(x["centre_km"], 1),
            "limit_km": "" if x["limit_km"] is None else round(x["limit_km"], 1), "notes": " ".join(x["notes"])}


def jsonable(v):
    if isinstance(v, dt.datetime):
        return _utc_text(v)
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, (float, np.floating)):
        return round(float(v), 5)
    return v

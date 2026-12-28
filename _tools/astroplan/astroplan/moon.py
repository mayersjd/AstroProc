"""The Moon's features: when a crater or a valley is well lit, when the Moon's tilt shows one at its edge best,
and what lies along the day-night line tonight.

A feature stands out while the Sun is low over it: a few hours after its sunrise and before its sunset, two weeks
apart. What counts is the Sun's height over the feature itself (astrocore.moonfeatures), not the colongitude alone.
A feature near the edge also needs the Moon to be tipped the right way (libration), seen from the site.

`windows` looks at every hour of the days asked for, and then every STEP_MIN minutes where the light may be right,
for times when the feature is well lit and the Moon is up over the site in a dark or twilight sky. Works offline.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from astrocore import moonfeatures as MF
from astrocore import sunmoon as SM

from . import sky

STEP_MIN = 10                # minutes between the looks at the sky
EDGE_DEG = 25.0              # a feature with the Earth lower than this over it, on average, is one of the edge
SEEN_DEG = 3.0               # the Earth at least this high over a feature for it to be seen at all
REACH_DEG = 10.5             # libration and the site's own shift together bring in this much of the far side
DARK = {"astronomical": -18.0, "nautical": -12.0, "civil": -6.0}
TILT_NIGHTS = 5              # how many of the best nights for a feature at the edge are listed
KINDS = {"Crater": "crater", "Mare": "sea", "Oceanus": "ocean", "Lacus": "lake", "Sinus": "bay", "Palus": "marsh",
         "Mons": "mountain", "Montes": "mountain range", "Promontorium": "cape", "Rupes": "scarp", "Vallis": "valley"}
RULE = "north up, the Moon's east (Mare Crisium) on the right, as the eye sees it from the northern half of the Earth"


class UnknownFeature(ValueError):
    pass


def resolve(name: str) -> dict:
    """The feature of that name; UnknownFeature says which names come close, or that it is on the far side."""
    f = MF.find(name)
    if f is None:
        near = MF.like(name)
        raise UnknownFeature(f"no feature of the Moon is called '{name}'"
                             + (f" (perhaps {', '.join(near)}?)" if near else ""))
    if mean_view(f) < -REACH_DEG:
        raise UnknownFeature(f"{f['name']} is on the Moon's far side: it can never be seen from the Earth")
    return f


def mean_view(f: dict) -> float:
    """The Earth's height over a feature with no libration (deg): 90 in the middle of the disc, 0 at its edge."""
    return float(MF.earth_altitude_deg(f["lat"], f["lon"], 0.0, 0.0))


def _sun(f: dict, m: dict) -> float:
    return float(MF.sun_altitude_deg(f["lat"], f["lon"], m["colongitude_deg"], m["subsolar_lat_deg"]))


def _place(site: dict) -> tuple[float, float, float]:
    return float(site["latitude"]), float(site["longitude"]), float(site.get("elevation_m") or 0.0)


def moon_from(t: dt.datetime, site: dict) -> dict:
    """The Moon at t with the libration as seen from the site, and its height and direction there."""
    lat, lon, h = _place(site)
    m = SM.moon_disc(t, {"lat": lat, "lon": lon, "h": h})
    m["libration_lon_deg"], m["libration_lat_deg"] = MF.site_libration(t, lat, lon, h)
    m["alt"], m["az"] = _up(t, site)
    return m


def _up(t: dt.datetime, site: dict) -> tuple[float, float]:
    """The Moon's height and direction (deg) at the site."""
    lat, lon, _h = _place(site)
    alt, ra, dec = sky.moon_alt(t, lat, lon)
    return alt, sky.alt_az(ra, dec, lat, lon, t, of_date=True)[1]


def _sky_ok(t: dt.datetime, site: dict, ms: dict) -> float | None:
    """The Moon's height when it stands high enough in a sky that is dark enough; None otherwise."""
    lat, lon, _h = _place(site)
    if sky.sun_alt(t, lat, lon) > DARK[ms["darkness"]]:
        return None
    alt, az = _up(t, site)
    floor = float(sky.horizon_alt(site["horizon"], az)) if site.get("horizon") else 0.0
    return alt if alt >= max(float(ms["min_altitude_deg"]), floor) else None


def _view(f: dict, t: dt.datetime, site: dict) -> float:
    """The Earth's height over the feature, from the site (deg)."""
    lon_, lat_ = MF.site_libration(t, *_place(site))
    return float(MF.earth_altitude_deg(f["lat"], f["lon"], lat_, lon_))


def _lit_spans(f: dict, start: dt.datetime, days: float, lo: float, hi: float) -> list[tuple[dt.datetime, dt.datetime]]:
    """When the Sun stands between lo and hi degrees over the feature, to the hour, an hour added at each end."""
    n = int(days * 24) + 1
    out, run = [], None
    for k in range(n + 1):
        t = start + dt.timedelta(hours=k)
        on = k < n and lo - 0.6 <= _sun(f, SM.moon_disc(t)) <= hi + 0.6
        if on and run is None:
            run = t
        elif not on and run is not None:
            out.append((max(start, run - dt.timedelta(hours=1)), t))
            run = None
    return out


def windows(f: dict, start: dt.datetime, days: float, site: dict, ms: dict) -> list[dict]:
    """The times from start on when the feature is well lit (the Sun moon.sun_min_deg to moon.sun_max_deg over it) and
    the Moon is up in a dark or twilight sky. Each: from, to and best (the Moon highest), when ("sunrise" or
    "sunset" on the feature), the Sun's height over it at the three, and moon_from's values at best."""
    lo, hi = float(ms["sun_min_deg"]), float(ms["sun_max_deg"])
    out = []
    step = dt.timedelta(minutes=STEP_MIN)
    end = start + dt.timedelta(days=days)
    for a, b in _lit_spans(f, start, days, lo, hi):
        run: list[tuple[dt.datetime, float, float]] = []
        t = a
        while t <= b + step:
            alt = _sky_ok(t, site, ms) if t <= min(b, end) else None
            sun = _sun(f, SM.moon_disc(t)) if alt is not None else None
            if alt is not None and lo <= sun <= hi and _view(f, t, site) >= SEEN_DEG:
                run.append((t, alt, sun))
            elif run:
                out.append(_window(f, run, site))
                run = []
            t += step
    return out


def _window(f: dict, run: list, site: dict) -> dict:
    best, _alt, sun = max(run, key=lambda r: r[1])
    m = moon_from(best, site)
    return {"from": run[0][0], "to": run[-1][0], "best": best,
            "when": "sunrise" if bool(MF.morning(f["lon"], m["colongitude_deg"])) else "sunset",
            "sun_from_deg": run[0][2], "sun_to_deg": run[-1][2], "sun_best_deg": sun,
            "moon_alt_deg": m["alt"], "moon_az_deg": m["az"], "illuminated": m["illuminated"],
            "earth_alt_deg": _view(f, best, site),
            "libration_lon_deg": m["libration_lon_deg"], "libration_lat_deg": m["libration_lat_deg"]}


def best_tilts(f: dict, start: dt.datetime, days: float, site: dict, ms: dict) -> list[dict]:
    """The nights when the Moon is tipped best towards a feature near its edge, with the Sun up over it and the Moon up
    in the dark: the best TILT_NIGHTS, best first."""
    out = []
    for k in range(int(days)):
        noon = start + dt.timedelta(days=k)
        got = _best_moment(noon, site, ms, step_min=30)
        if got is None:
            continue
        t, alt = got
        sun = _sun(f, SM.moon_disc(t))
        view = _view(f, t, site)
        if sun > 0 and view >= SEEN_DEG:
            out.append({"best": t, "moon_alt_deg": alt, "sun_best_deg": sun, "earth_alt_deg": view})
    return sorted(out, key=lambda r: -r["earth_alt_deg"])[:TILT_NIGHTS]


def _best_moment(noon: dt.datetime, site: dict, ms: dict, step_min: int = STEP_MIN) -> tuple[dt.datetime, float] | None:
    """When the Moon stands highest in the dark on the night after `noon`, and how high; None when it isn't up."""
    best = None
    for k in range(24 * 60 // step_min):
        t = noon + dt.timedelta(minutes=step_min * k)
        alt = _sky_ok(t, site, ms)
        if alt is not None and (best is None or alt > best[1]):
            best = (t, alt)
    return best


def tonight(day: dt.date, tzi, site: dict, ms: dict) -> dict | None:
    """What is on the day-night line when the Moon stands highest on that night: {"best", "moon", "features"}; None when
    the Moon isn't up in the dark."""
    got = _best_moment(dt.datetime(day.year, day.month, day.day, 12, tzinfo=tzi), site, ms)
    if got is None:
        return None
    m = moon_from(got[0], site)
    return {"best": got[0], "moon": m,
            "features": MF.near_terminator(m, int(ms["count"]), float(ms["sun_max_deg"]))}


# ============================================================================ the picture
def picture(path: Path, m: dict, title: str, features: list[dict], mark: dict | None = None) -> str:
    """The Moon at that moment (moon_from's values `m`), its north up, with the features named; `mark`: the one asked
    for, in another colour."""
    from PIL import Image, ImageDraw

    from . import targets as T
    from .charts import _font
    from .discs import CREDITS, Look, render
    W, H, R = 1000, 1060, 440
    img = Image.new("RGB", (W, H), (8, 10, 18))
    lk = Look("Moon", T.MOON, 1865.0, m["illuminated"], (m["bright_limb_pa_deg"] - m["P_deg"]) % 360,
              m["phase_angle_deg"], 0.0, m["libration_lat_deg"], m["libration_lon_deg"])
    disc = render(lk, R)
    cx, cy = W // 2, 40 + R + 20
    img.paste(disc, (cx - disc.width // 2, cy - disc.height // 2), disc)
    d = ImageDraw.Draw(img)
    f, fs = _font(17), _font(14)
    items = ([dict(mark, asked=True)] if mark else []) + [x for x in features if not mark or x["name"] != mark["name"]]
    marks = []
    for x in items:
        fx, fy, c = MF.disc_xy(x["lat"], x["lon"], m["libration_lat_deg"], m["libration_lon_deg"])
        if c > 0:
            rr = max(4.0, 0.5 * x["km"] / MF.MOON_RADIUS_KM * R) if x["type"] == "Crater" else 3.0
            marks.append((x["name"], cx + R * float(fx), cy - R * float(fy), rr,
                          (90, 220, 255) if x.get("asked") else (255, 200, 60)))
    taken = [(px - rr, py - rr, px + rr, py + rr) for _n, px, py, rr, _c in marks]      # no name on a mark
    for name, px, py, rr, colour in marks:
        d.ellipse([px - rr, py - rr, px + rr, py + rr], outline=colour, width=2)
        _name(d, name, px, py, rr, colour, fs, taken)
    d.text((20, 12), title, fill=(235, 235, 235), font=f)
    d.text((20, H - 48), RULE[0].upper() + RULE[1:] + ".", fill=(170, 170, 180), font=fs)
    d.text((20, H - 26), "A star diagonal mirrors it, and a Newtonian turns it upside down. " + CREDITS["Moon"],
           fill=(170, 170, 180), font=fs)
    img.save(path)
    return str(path)


def _name(d, name: str, px: float, py: float, rr: float, colour, font, taken: list) -> None:
    """The name beside its mark: right of it, else left, else a line above or below; left out with no room."""
    x0, y0, x1, y1 = d.textbbox((0, 0), name, font=font)
    w, h = x1 - x0, y1 - y0 + 4
    for x, y in ((px + rr + 5, py - h / 2), (px - rr - 5 - w, py - h / 2), (px - w / 2, py - rr - h - 4),
                 (px - w / 2, py + rr + 4)):
        box = (x - 2, y - 1, x + w + 2, y + h + 1)
        if box[0] < 4 or box[2] > 996:
            continue
        if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in taken):
            taken.append(box)
            d.text((x, y - y0), name, fill=colour, font=font, stroke_width=2, stroke_fill=(0, 0, 0))
            return


# ============================================================================ in words
def where_text(f: dict) -> str:
    ns, ew = "north" if f["lat"] >= 0 else "south", "east" if f["lon"] >= 0 else "west"
    return (f"{f['name']} ({KINDS.get(f['type'], f['type'])}, {f['km']:g} km across) lies at {abs(f['lat']):.1f}° {ns}, "
            f"{abs(f['lon']):.1f}° {ew} on the Moon")


def window_text(w: dict, tzi) -> str:
    """One time to look, in words, local time."""
    a, b, t = (w[k].astimezone(tzi) for k in ("from", "to", "best"))
    return (f"{a:%a %Y-%m-%d} {a:%H:%M} to {b:%H:%M}: {w['when']} on it, the Sun {w['sun_from_deg']:.0f}° to "
            f"{w['sun_to_deg']:.0f}° over it; best {t:%H:%M}, the Moon {w['moon_alt_deg']:.0f}° up towards "
            f"{sky.compass(w['moon_az_deg'])}, {w['illuminated'] * 100:.0f} % lit")


def tilt_text(w: dict, tzi) -> str:
    t = w["best"].astimezone(tzi)
    return (f"{t:%a %Y-%m-%d %H:%M}: the Earth {w['earth_alt_deg']:.0f}° over it, the Sun {w['sun_best_deg']:.0f}°, the "
            f"Moon {w['moon_alt_deg']:.0f}° up")


def jsonable(v, tzi):
    if isinstance(v, dt.datetime):
        return v.astimezone(tzi).isoformat(timespec="seconds")
    if isinstance(v, dict):
        return {k: jsonable(x, tzi) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x, tzi) for x in v]
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 4)
    return v


# ============================================================================ the command
def run(settings: dict, name: str, day: dt.date, days: int, tzi, out: Path, rep) -> dict:
    """moon.txt, moon.json and moon.png in out, for the feature `name` or, with none, for what is on the day-night line
    on the night of `day`; the summary and the outputs. Raises UnknownFeature."""
    from astrocore.events import write_json
    ms, site = settings["moon"], settings["site"]
    f = resolve(name) if name else None
    start = dt.datetime(day.year, day.month, day.day, 12, tzinfo=tzi)
    head = f"seen from {float(site['latitude']):.3f}, {float(site['longitude']):.3f} (times {start.tzname()})"
    res = _feature(f, start, days, site, ms, tzi, head) if f else _tonight(day, tzi, site, ms, head)
    out.mkdir(parents=True, exist_ok=True)
    images = {}
    if res["shown"]:
        images["moon"] = picture(out / "moon.png", res["shown"], res["title"], res["features"], f)
    lines = res["lines"]
    (out / "moon.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    keep = {k: res[k] for k in ("feature", "windows", "best_tilts", "night", "best", "moon", "features") if k in res}
    write_json(out / "moon.json", jsonable(dict(start=start, days=days, site=site, view=RULE, **keep), tzi))
    for ln in lines:
        rep.say(ln)
    return {"feature": f["name"] if f else None, "windows": len(res.get("windows") or []), "lines": lines,
            "outputs": {"moon": str(out / "moon.txt"), "json": str(out / "moon.json"), "images": list(images.values())}}


def _feature(f: dict, start: dt.datetime, days: int, site: dict, ms: dict, tzi, head: str) -> dict:
    """The coming times to look at one feature, for run()."""
    ws = windows(f, start, days, site, ms)
    view = mean_view(f)
    lines = [f"{where_text(f)}.", f"When to look, from {start:%Y-%m-%d} for {days} nights, {head}:", ""]
    lines += [window_text(w, tzi) for w in ws] or [
        f"No time in these nights: it is well lit only while the Moon is down, low or in daylight. Look further ahead "
        f"(--nights), or allow more light (moon.sun_max_deg, now {float(ms['sun_max_deg']):g}°)."]
    tilts = []
    if view < EDGE_DEG:
        tilts = best_tilts(f, start, days, site, ms)
        lines += ["", f"It is near the Moon's edge: on average the Earth stands {max(view, 0):.0f}° over it, and the "
                      "Moon's tilt (libration) changes that. The nights with the best view of it:"]
        lines += [tilt_text(w, tzi) for w in tilts] or ["None of these nights: it is behind the edge or in the dark."]
    first = ws[0]["best"] if ws else (tilts[0]["best"] if tilts else None)
    m = moon_from(first, site) if first else None
    title = f"{f['name']}, {first.astimezone(tzi):%Y-%m-%d %H:%M}" if first else ""
    return {"feature": dict(f, mean_earth_alt_deg=view), "windows": ws, "best_tilts": tilts, "lines": lines, "shown": m,
            "title": title, "features": []}


def _tonight(day: dt.date, tzi, site: dict, ms: dict, head: str) -> dict:
    """What is on the day-night line on one night, for run()."""
    got = tonight(day, tzi, site, ms)
    if got is None:
        return {"night": day.isoformat(), "features": [], "shown": None, "title": "",
                "lines": [f"On the night of {day.isoformat()} the Moon isn't at least "
                          f"{float(ms['min_altitude_deg']):g}° up in a dark enough sky, {head}."]}
    t, m = got["best"].astimezone(tzi), got["moon"]
    lines = [f"On the Moon's day-night line on the night of {day.isoformat()}, {head}.",
             f"At {t:%H:%M} the Moon stands highest: {m['alt']:.0f}° up towards {sky.compass(m['az'])}, "
             f"{m['illuminated'] * 100:.0f} % lit and {'waxing' if m['waxing'] else 'waning'}.", ""]
    lines += [f"{x['name']} ({KINDS.get(x['type'], x['type'])}, {x['km']:g} km): {x['when']}, "
              + (f"the Sun {x['sun_deg']:.0f}° over it" if x["sun_deg"] >= 0.5 else "the Sun on its horizon")
              for x in got["features"]] or ["No large feature is near the line."]
    return {"night": day.isoformat(), "best": got["best"], "moon": m, "features": got["features"], "lines": lines,
            "shown": m, "title": f"The Moon, {t:%Y-%m-%d %H:%M}"}

"""The night's weather at a site, from Open-Meteo (#1301): cloud, humidity, dew and wind hour by hour, and in words.

Off until weather.enabled says otherwise, because it sends a position to a forecast service. What is sent is the
latitude and longitude rounded to 0.1 degree (about 11 km) and nothing else: no name, no height, no time zone. The answers
are kept for a few hours without the position. Nothing here writes a position into a message.

Open-Meteo is free for non-commercial use only (https://open-meteo.com/en/terms) and its data is CC BY 4.0, so it is
credited wherever the forecast shows.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import urllib.parse
from pathlib import Path

HOST = "https://api.open-meteo.com/v1/forecast"
CREDIT = "Weather data by Open-Meteo.com (CC BY 4.0)"
SENT = ("The forecast comes from Open-Meteo, a free service for non-commercial use only. It gets your site's position, "
        "rounded to 0.1 degree (about 11 km), and the internet address it is asked from.")
DAYS = 16                       # the service's longest forecast
OLD_H = 24.0                    # a forecast older than this is marked as old
FIELDS = {"cloud": "cloud_cover", "low": "cloud_cover_low", "mid": "cloud_cover_mid", "high": "cloud_cover_high",
          "humidity": "relative_humidity_2m", "temp": "temperature_2m", "dew": "dew_point_2m",
          "wind": "wind_speed_10m", "gust": "wind_gusts_10m"}


class NoForecast(Exception):
    """Why there is no forecast, in words for the user."""


def rounded(lat: float, lon: float) -> tuple[float, float]:
    """The position that is sent: to 0.1 degree."""
    return round(float(lat), 1) + 0.0, round((float(lon) + 180) % 360 - 180, 1) + 0.0


def url(places: list[tuple[float, float]]) -> str:
    """The request for these (rounded) positions: hourly values in GMT for the whole forecast."""
    q = {"latitude": ",".join(f"{a:.1f}" for a, _ in places), "longitude": ",".join(f"{b:.1f}" for _, b in places),
         "hourly": ",".join(FIELDS.values()), "wind_speed_unit": "ms", "timeformat": "unixtime", "timezone": "GMT",
         "forecast_days": DAYS}
    return HOST + "?" + urllib.parse.urlencode(q, safe=",")


# ============================================================================ asking, and what is kept
def _fetch(address: str, timeout_s: float) -> bytes:
    import urllib.error

    from astrocore.skyimage import _download
    try:
        return _download(address, timeout_s)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise NoForecast("Open-Meteo has had too many questions from this internet address today") from None
        raise NoForecast(f"Open-Meteo answered with an error (HTTP {e.code})") from None
    except Exception as e:  # noqa: BLE001 - offline, blocked, too slow (never the address: it holds the position)
        raise NoForecast(f"Open-Meteo couldn't be reached ({type(e).__name__})") from None


def _read(place: dict) -> list[dict]:
    """One place's answer as hours: {"t": UTC time, "cloud": percent, ..., "temp": Celsius, "wind": m/s}."""
    try:
        h = place["hourly"]
        times = [dt.datetime.fromtimestamp(int(t), dt.timezone.utc) for t in h["time"]]
        cols = {k: h[name] for k, name in FIELDS.items()}
        rows = [{"t": t, **{k: (None if v[i] is None else float(v[i])) for k, v in cols.items()}} for i, t in enumerate(times)]
    except (KeyError, TypeError, ValueError, IndexError, OSError, OverflowError):
        rows = []
    if not rows:
        raise NoForecast("Open-Meteo's answer isn't in the form this version knows")
    return [r for r in rows if r["cloud"] is not None and r["temp"] is not None]


def ask(places: list[tuple[float, float]], timeout_s: float, fetch=None) -> list[list[dict]]:
    """The hours for each of these rounded positions, in one request."""
    try:
        body = json.loads((fetch or _fetch)(url(places), timeout_s).decode("utf-8", "replace"))
    except ValueError:
        raise NoForecast("Open-Meteo's answer isn't in the form this version knows") from None
    if isinstance(body, dict) and body.get("error"):
        limit = "limit" in str(body.get("reason", "")).lower()
        raise NoForecast("Open-Meteo has had too many questions from this internet address today" if limit
                         else "Open-Meteo answered with an error")
    answers = body if isinstance(body, list) else [body]
    if len(answers) != len(places) or not all(isinstance(a, dict) for a in answers):
        raise NoForecast("Open-Meteo's answer isn't in the form this version knows")
    return [_read(a) for a in answers]


def _file(folder: Path, place: tuple[float, float]) -> Path:
    return folder / (hashlib.sha256(f"{place[0]:.1f},{place[1]:.1f}".encode()).hexdigest()[:16] + ".json")


def _kept(folder: Path, place: tuple[float, float]) -> tuple[dt.datetime, list[dict]] | None:
    try:
        d = json.loads(_file(folder, place).read_text(encoding="utf-8"))
        return dt.datetime.fromisoformat(d["asked"]), [dict(r, t=dt.datetime.fromisoformat(r["t"])) for r in d["hours"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _keep(folder: Path, place: tuple[float, float], now: dt.datetime, hours: list[dict]) -> None:
    """Kept without the position; written beside and then moved, so that a stopped write leaves no broken file."""
    folder.mkdir(parents=True, exist_ok=True)
    f = _file(folder, place)
    part = f.with_suffix(".part")
    part.write_text(json.dumps({"credit": CREDIT, "asked": now.isoformat(), "hours": [dict(r, t=r["t"].isoformat()) for r in hours]}),
                    encoding="utf-8")
    part.replace(f)


def cache_dir(lib: Path) -> Path:
    return Path(lib) / "_calibration" / "astroplan" / "weather"


def forecasts(places: list[tuple[float, float]], ws: dict, lib: Path, offline: bool = False, fetch=None,
              now: dt.datetime | None = None) -> list[dict]:
    """For each (lat, lon): {"asked": when, "hours": [...], "note": why it isn't fresh, or ""}; "hours" is empty when
    there is no forecast, and "note" says why. Nothing is sent while weather.enabled is off, nor offline."""
    now = now or dt.datetime.now(dt.timezone.utc)
    folder = cache_dir(lib)
    if not ws["enabled"]:
        return [{"asked": None, "hours": [], "note": "the weather forecast is off (weather.enabled)"} for _ in places]
    spots = [rounded(*p) for p in places]
    have = {s: _kept(folder, s) for s in set(spots)}
    fresh = lambda s: have[s] is not None and now - have[s][0] < dt.timedelta(hours=float(ws["refresh_hours"]))      # noqa: E731
    want = [s for s in dict.fromkeys(spots) if not fresh(s)]
    note = "no forecast was asked for: working offline" if offline else ""
    if want and not offline:
        try:
            for s, hours in zip(want, ask(want, float(ws["timeout_s"]), fetch), strict=True):
                have[s] = (now, hours)
                _keep(folder, s, now, hours)
        except NoForecast as e:
            note = str(e)
        except OSError as e:
            note = f"the forecast couldn't be kept ({type(e).__name__})"
    return [{"asked": have[s][0] if have[s] else None, "hours": have[s][1] if have[s] else [],
             "note": note if s in want else ""} for s in spots]


# ============================================================================ a night of it, in words
def night_of(day: dt.date, tzi, lat: float, lon: float) -> tuple[dt.datetime, dt.datetime] | None:
    """Sunset and sunrise of this night (noon to noon), to a few minutes; None when the Sun doesn't set."""
    from . import sky
    noon = dt.datetime(day.year, day.month, day.day, 12, tzinfo=tzi)
    ts = [noon + dt.timedelta(minutes=5 * k) for k in range(289)]
    down = [t for t in ts if sky.sun_alt(t, lat, lon) < -0.8]
    return (down[0], down[-1]) if down else None


def _span(first: dt.datetime, last: dt.datetime, tzi) -> str:
    a, b = (f"{t.astimezone(tzi):%H:%M}" for t in (first, last))
    return f"around {a}" if a == b else f"from {a} to {b}"


def _runs(hours: list[dict], test) -> list[tuple[dt.datetime, dt.datetime]]:
    """The first and last hour of each stretch for which test is true."""
    out: list[list[dt.datetime]] = []
    going = False
    for r in hours:
        ok = test(r)
        if ok and going:
            out[-1][1] = r["t"]
        elif ok:
            out.append([r["t"], r["t"]])
        going = ok
    return [(a, b) for a, b in out]


def _temp(c: float, units: str) -> str:
    return f"{c * 9 / 5 + 32:.0f}\u00b0F" if units == "us" else f"{c:.0f}\u00b0C"


def _speed(ms: float, units: str) -> str:
    return f"{ms * 2.23694:.0f} mph" if units == "us" else f"{ms * 3.6:.0f} km/h"


def _sky_words(hours: list[dict], clear: float, tzi) -> str:
    """Cloud in words: when it is clear, or how it isn't."""
    good = _runs(hours, lambda r: r["cloud"] <= clear)
    if good and good[0] == (hours[0]["t"], hours[-1]["t"]):
        return "Clear all night."
    if good:
        good = sorted(sorted(good, key=lambda ab: ab[0] - ab[1])[:3])             # the three longest, in order
        return f"Clear {', '.join(_span(a, b, tzi) for a, b in good[:-1])}{' and ' if good[1:] else ''}{_span(*good[-1], tzi)}."
    thin = _runs(hours, lambda r: max(r["low"] or 0, r["mid"] or 0) <= clear)
    if thin:
        a, b = max(thin, key=lambda ab: ab[1] - ab[0])
        return f"Not clear, but only high cloud {_span(a, b, tzi)}."
    least = min(hours, key=lambda r: r["cloud"])
    return "Cloudy all night." if least["cloud"] > 75 else f"Not clear: {least['cloud']:.0f} % cloud at best, {_span(least['t'], least['t'], tzi)}."


def words(hours: list[dict], ws: dict, tzi) -> list[str]:
    """The night in a few sentences: cloud, dew or frost, and wind."""
    out = [_sky_words(hours, float(ws["clear_pct"]), tzi)]
    damp = next((r for r in hours if r["dew"] is not None and r["temp"] - r["dew"] <= float(ws["dew_spread_c"])), None)
    if damp:
        at = "all night" if damp is hours[0] else f"from {damp['t'].astimezone(tzi):%H:%M}"
        out.append(f"{'Frost' if damp['temp'] <= 0 else 'Dew'} likely {at}: use a dew heater.")
    windy = max(hours, key=lambda r: r["gust"] or 0)
    if (windy["gust"] or 0) >= float(ws["gust_ms"]):
        out.append(f"Gusts up to {_speed(windy['gust'], ws['units'])} around {windy['t'].astimezone(tzi):%H:%M}.")
    return out


def night(fc: dict, day: dt.date, site: dict, ws: dict, tzi, now: dt.datetime | None = None) -> dict:
    """The forecast of one night at a site: {"hours", "words", "note", "asked", "age_h", "old", "credit"}. `fc` is one of
    forecasts(). With no hours, the note says why."""
    now = now or dt.datetime.now(dt.timezone.utc)
    age = (now - fc["asked"]).total_seconds() / 3600 if fc["asked"] else None
    out = {"site": site.get("name") or "", "night": day.isoformat(), "hours": [], "words": [], "note": fc["note"],
           "asked": fc["asked"].isoformat() if fc["asked"] else None, "age_h": age, "old": age is not None and age > OLD_H,
           "credit": CREDIT}
    if not fc["hours"]:
        return out
    ends = night_of(day, tzi, float(site["latitude"]), float(site["longitude"]))
    if ends is None:
        return dict(out, note="the Sun doesn't set on this night")
    pad = dt.timedelta(minutes=30)
    hours = [r for r in fc["hours"] if ends[0] - pad <= r["t"] <= ends[1] + pad]
    if fc["hours"][-1]["t"] < ends[1] - dt.timedelta(hours=1):
        return dict(out, note=f"no forecast yet for this night: it reaches {DAYS} days ahead")
    if not hours:
        return dict(out, note="no forecast for this night: it has passed")
    out["hours"] = [dict(r, t=r["t"].astimezone(tzi).isoformat()) for r in hours]
    out["words"] = words(hours, ws, tzi)
    if out["old"]:
        out["words"].append(f"This forecast is old: it was asked for {age / 24:.0f} day{'s' if round(age / 24) != 1 else ''} ago.")
    return out


def lines(w: dict, tzi, units: str, table: bool = True) -> list[str]:
    """A night's forecast as text."""
    name = f" at {w['site']}" if w["site"] else ""
    if not w["hours"]:
        return [f"Weather{name}: {w['note']}."]
    out = [f"Weather{name}: " + " ".join(w["words"]) + (f" ({w['note']}.)" if w["note"] else "")]
    if table:
        out += ["  time   cloud   low  middle  high  humidity   temp  dew point      wind     gusts"]
        for r in w["hours"]:
            pct = lambda v: "-" if v is None else f"{v:.0f} %"                                       # noqa: E731
            t = dt.datetime.fromisoformat(r["t"]).astimezone(tzi)
            wind, gust = ("-" if v is None else _speed(v, units) for v in (r["wind"], r["gust"]))
            dew = "-" if r["dew"] is None else _temp(r["dew"], units)
            out.append(f"  {t:%H:%M} {pct(r['cloud']):>7} {pct(r['low']):>5} {pct(r['mid']):>7} {pct(r['high']):>5} "
                       f"{pct(r['humidity']):>9} {_temp(r['temp'], units):>6} {dew:>10} {wind:>9} {gust:>9}")
    asked = dt.datetime.fromisoformat(w["asked"]).astimezone(tzi)
    return out + [f"  {w['credit']}, asked {asked:%Y-%m-%d %H:%M}."]


def for_sites(sites: list[dict], day: dt.date, settings: dict, lib: Path, offline: bool = False, fetch=None,
              now: dt.datetime | None = None) -> list[dict]:
    """The night's forecast at each of these sites, each in its own time zone; those without a position are left out."""
    from .sky import tzinfo_for
    ws = settings["weather"]
    sites = [s for s in sites if s.get("latitude") is not None and s.get("longitude") is not None]
    got = forecasts([(s["latitude"], s["longitude"]) for s in sites], ws, lib, offline, fetch, now) if sites else []
    return [night(fc, day, s, ws, tzinfo_for(s.get("timezone") or "local"), now) for fc, s in zip(got, sites, strict=True)]


def for_nights(days: list[dt.date], settings: dict, lib: Path, offline: bool = False, fetch=None,
               now: dt.datetime | None = None) -> dict[str, dict]:
    """The settings' site on several nights, from one forecast: {date: night()}. Empty while the forecast is off."""
    from .sky import tzinfo_for
    ws, site = settings["weather"], settings["site"]
    if not ws["enabled"] or not days:
        return {}
    fc = forecasts([(site["latitude"], site["longitude"])], ws, lib, offline, fetch, now)[0]
    return {d.isoformat(): night(fc, d, site, ws, tzinfo_for(site.get("timezone") or "local"), now) for d in days}


def places_to_ask(site: dict, compare: bool) -> list[dict]:
    """The site in use, by its saved name when it is one of AstroProc's Site tab, and with compare the other saved
    ones after it. Without compare no other site's position goes anywhere."""
    from astrocore import site as _site
    try:
        saved = [s for s in _site.load_all()["sites"] if s.get("latitude") is not None and s.get("longitude") is not None]
    except ValueError:
        saved = []
    here = lambda s: (float(s["latitude"]), float(s["longitude"])) == (float(site["latitude"]), float(site["longitude"]))      # noqa: E731
    own = dict(site, name=site.get("name") or next((s["name"] for s in saved if here(s)), ""))
    return [own, *(s for s in saved if not here(s))] if compare else [own]

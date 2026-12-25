"""The time zone that the times on the pictures are given in.

The eclipse itself says how far the camera's clock is from UTC (composite._clock_offset). That offset is the clock's zone
plus its error (camera_zone_hours): the whole hour nearest to the offset, or a zone half or a quarter of an hour off it
that is in use near the site (#1218). The labels are in the site's own zone when it is known, else in the camera's
(label_zone_hours); a camera left on winter time, or on the time at home, isn't on the site's.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from functools import lru_cache
from zoneinfo import ZoneInfo

HALF_KM, QUARTER_KM = 2200.0, 500.0     # a zone off the whole hour counts this near to its place in the zone table: the
                                        # half hours are large countries, the quarters (Nepal, Eucla, Chatham) small ones
OFF_HOUR_MIN = 10.0                     # ...and must fit this many minutes better than the whole hour


@lru_cache(maxsize=1)
def _zone_places() -> tuple:
    """(name, latitude, longitude) of every zone in the time zone database's own table; empty without tzdata."""
    from importlib import resources
    try:
        text = resources.files("tzdata").joinpath("zoneinfo", "zone1970.tab").read_text(encoding="utf-8")
    except (ModuleNotFoundError, OSError):
        return ()
    out = []
    for line in text.splitlines():
        part = line.split("\t")
        m = re.fullmatch(r"([+-]\d{4,6})([+-]\d{5,7})", part[1]) if len(part) > 2 else None
        if m and not line.startswith("#"):
            out.append((part[2].strip(), _degrees(m[1], 2), _degrees(m[2], 3)))
    return tuple(out)


def _degrees(text: str, whole: int) -> float:
    """+-DDMM or +-DDMMSS (whole = 2, latitudes; 3, longitudes) in degrees."""
    d = text[1:].ljust(whole + 4, "0")
    return (-1 if text[0] == "-" else 1) * (int(d[:whole]) + int(d[whole:whole + 2]) / 60 + int(d[whole + 2:]) / 3600)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a, b, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def _hours(zone: dt.tzinfo, t_utc: dt.datetime) -> float:
    return t_utc.astimezone(zone).utcoffset().total_seconds() / 3600


def _off_hour_zones(site: dict, t_utc: dt.datetime) -> set[float]:
    """The zones off the whole hour that are in use near the site at that time (summer time included)."""
    out = set()
    for name, lat, lon in _zone_places():
        km = _km(site["lat"], site["lon"], lat, lon)
        if km > HALF_KM:
            continue
        try:
            h = _hours(ZoneInfo(name), t_utc)
        except Exception:  # noqa: BLE001 - this computer's database doesn't have it
            continue
        if h % 1 and (h % 0.5 == 0 or km <= QUARTER_KM):
            out.add(h)
    return out


def known_zone_hours(gen: dict, t_utc: dt.datetime) -> float | None:
    """The zone of general.timezone at that time, in hours: an IANA name, or an offset such as +9:30. None when it isn't
    set or isn't known here."""
    from astrocore.site import NO_TIMEZONE, fixed_zone
    name = gen.get("timezone")
    if name in NO_TIMEZONE:
        return None
    try:
        return _hours(fixed_zone(str(name)) or ZoneInfo(str(name).strip()), t_utc)
    except Exception:  # noqa: BLE001 - not a zone, or no time zone database (Windows without tzdata)
        return None


def camera_zone_hours(offset: dt.timedelta, t_utc: dt.datetime, site: dict | None, gen: dict, cs: dict) -> float:
    """The zone the camera's clock is set to, in hours from UTC, from how far it is ahead of UTC; the rest is its error.
    composite.camera_utc_offset_hours, when it is a zone (a multiple of a quarter hour) and not also the clock's error.
    Else the nearest whole hour, unless a zone off it fits clearly better: general.timezone, or whole hours from it (a
    camera left on winter time), or without that one in use near the site."""
    h = offset.total_seconds() / 3600
    known, stated = known_zone_hours(gen, t_utc), cs.get("camera_utc_offset_hours")
    if stated is not None and float(stated) * 4 % 1 == 0 and abs(float(stated) - h) <= 0.5:
        zone = float(stated)
    else:
        fit = {float(round(h)): abs(round(h) - h)}
        if known is not None:
            off_hour = {known + round(h - known)} if known % 1 else set()
        else:
            off_hour = _off_hour_zones(site, t_utc) if site else set()
        for z in off_hour:
            fit[z] = abs(z - h) + (0 if z == known else OFF_HOUR_MIN / 60)
        zone = min(fit, key=fit.get)
    return int(zone) if zone % 1 == 0 else zone


def label_zone_hours(offset: dt.timedelta, t_utc: dt.datetime, site: dict | None, gen: dict, cs: dict) -> float:
    """The zone the labels are in: general.timezone, else the camera's."""
    known = known_zone_hours(gen, t_utc)
    if known is None:
        return camera_zone_hours(offset, t_utc, site, gen, cs)
    return int(known) if known % 1 == 0 else known


def zone_text(hours: float) -> str:
    """UTC-4, UTC+9:30."""
    m = round(abs(hours) * 60)
    return f"UTC{'-' if hours < 0 else '+'}{m // 60}" + (f":{m % 60:02d}" if m % 60 else "")

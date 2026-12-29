"""The Moon's named features: where they are, how high the Sun stands over them, and how well the Moon's tilt
shows them.

The catalogue (data/lunar_features.csv) holds the IAU's named craters 20 km across or more (not the lettered
satellite craters), the maria, lakes, bays and marshes, the mountain ranges, the mountains 10 km across or more,
the scarps, the valleys and the promontories: name, selenographic latitude and east longitude (deg), size
(km) and type. It comes from Jonathan McDowell's lunar nomenclature lists (planet4589.org/astro/lunar), which
merge the NASA Catalog of Lunar Nomenclature (Andersson and Whitaker 1982) with the USGS Gazetteer of
Planetary Nomenclature; see DATA-CREDITS.md.

East is the Moon's own: Mare Crisium's side, the right one for an eye in the northern half of the Earth. On
the sky it is the western side.
"""
from __future__ import annotations

import csv
import difflib
import functools
import math
import unicodedata
from pathlib import Path

import numpy as np

CATALOGUE = Path(__file__).resolve().parent / "data" / "lunar_features.csv"
MOON_RADIUS_KM = 1737.4
SUN_MIN_DEG = -1.0          # a little past the terminator still counts: peaks and rims catch the Sun first
MIN_SIZE_PX = 4.0           # a feature smaller than this on the picture isn't listed

# names people use, for the catalogue's own
OTHER_NAMES = {
    "straight wall": "Rupes Recta", "alpine valley": "Vallis Alpes", "alps": "Montes Alpes",
    "apennines": "Montes Apenninus", "caucasus": "Montes Caucasus", "carpathians": "Montes Carpatus",
    "jura mountains": "Montes Jura", "altai scarp": "Rupes Altai", "bay of rainbows": "Sinus Iridum",
    "golden handle": "Sinus Iridum", "jewelled handle": "Sinus Iridum", "rheita valley": "Vallis Rheita",
    "sea of tranquility": "Mare Tranquillitatis", "sea of tranquillity": "Mare Tranquillitatis",
    "sea of serenity": "Mare Serenitatis", "sea of rains": "Mare Imbrium", "sea of crises": "Mare Crisium",
    "ocean of storms": "Oceanus Procellarum", "eastern sea": "Mare Orientale",
}


@functools.lru_cache(maxsize=1)
def catalogue() -> tuple[dict, ...]:
    """The bundled features, largest first: {"name", "lat", "lon" (east), "km", "type"}."""
    with CATALOGUE.open(encoding="utf-8", newline="") as f:
        rows = [{"name": r["name"], "lat": float(r["lat_deg"]), "lon": float(r["lon_deg"]),
                 "km": float(r["diameter_km"]), "type": r["type"]} for r in csv.DictReader(f)]
    return tuple(sorted(rows, key=lambda r: -r["km"]))


def plain(name: str) -> str:
    """The name without accents: Schrödinger -> Schrodinger."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def _key(name: str) -> str:
    return " ".join(plain(name).lower().replace("-", " ").replace("'", "").split())


@functools.lru_cache(maxsize=1)
def _by_key() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in catalogue():                                     # largest first: it keeps the name
        out.setdefault(_key(r["name"]), r)
    return out


def find(name: str) -> dict | None:
    """The feature of that name, whatever its capitals and accents; also by a common English name
    (OTHER_NAMES), or by the only one that holds these words."""
    k = _key(name)
    if not k:
        return None
    k = _key(OTHER_NAMES.get(k, k))
    if k in _by_key():
        return _by_key()[k]
    inside = [r for key, r in _by_key().items() if set(k.split()) <= set(key.split())]
    return inside[0] if len(inside) == 1 else None


def like(name: str, count: int = 5) -> list[str]:
    """Names close to one that isn't in the catalogue, the closest first."""
    k = _key(name)
    if not k:
        return []
    starts = [r["name"] for key, r in _by_key().items() if key.startswith(k) or k in key.split()]
    close = difflib.get_close_matches(k, list(_by_key()), n=count, cutoff=0.7)
    return list(dict.fromkeys(starts + [_by_key()[c]["name"] for c in close]))[:count]


def sun_altitude_deg(lat, lon, colongitude_deg: float, subsolar_lat_deg: float):
    """The Sun's altitude (deg) over selenographic (lat, east lon): sin h = sin b0 sin b + cos b0 cos b
    sin(c + lon), c the colongitude (Meeus, Astronomical Algorithms, ch. 53)."""
    b, ll = np.radians(lat), np.radians(lon)
    b0, c = math.radians(subsolar_lat_deg), math.radians(colongitude_deg)
    return np.degrees(np.arcsin(np.clip(np.sin(b0) * np.sin(b) + np.cos(b0) * np.cos(b) * np.sin(c + ll), -1, 1)))


def morning(lon, colongitude_deg: float):
    """Whether the Sun is in the eastern half of the sky over east longitude lon: rising, not setting."""
    hour = (colongitude_deg + np.asarray(lon) + 180.0) % 360.0 - 180.0
    return np.abs(hour) < 90


def disc_xy(lat, lon, lib_lat_deg: float, lib_lon_deg: float):
    """Orthographic view from the Earth: x towards the Moon's east limb (Mare Crisium's side; on the sky's west),
    y towards its north pole, in disc radii, and cos of the angle from the disc's centre (> 0: on the near side)."""
    b, ll = np.radians(lat), np.radians(lon)
    b0, l0 = math.radians(lib_lat_deg), math.radians(lib_lon_deg)
    x = np.cos(b) * np.sin(ll - l0)
    y = np.cos(b0) * np.sin(b) - np.sin(b0) * np.cos(b) * np.cos(ll - l0)
    cosc = np.sin(b0) * np.sin(b) + np.cos(b0) * np.cos(b) * np.cos(ll - l0)
    return x, y, cosc


def earth_altitude_deg(lat, lon, lib_lat_deg: float, lib_lon_deg: float):
    """The Earth's altitude (deg) over a feature: 90 in the middle of the disc, 0 at its edge, less behind it.
    For the view from a site, give the site's libration (site_libration)."""
    return np.degrees(np.arcsin(np.clip(disc_xy(lat, lon, lib_lat_deg, lib_lon_deg)[2], -1, 1)))


def site_libration(t, lat: float, lon: float, height_m: float = 0.0) -> tuple[float, float]:
    """The libration in longitude and latitude (deg) as seen from a site on the Earth: up to about a degree from
    the one for the Earth's centre that almanacs give."""
    from . import lunarlimb, sunmoon
    ra, dec, _dist = sunmoon.positions(t, lat, lon, height_m)["moon"]
    x, y, z = lunarlimb._body_axes(t) @ -lunarlimb._sky_axes(ra, dec)[0]
    return math.degrees(math.atan2(y, x)), math.degrees(math.asin(max(-1.0, min(1.0, float(z)))))


def near_terminator(moon: dict, count: int = 12, sun_max_deg: float = 10.0, r_px: float | None = None) -> list[dict]:
    """The `count` largest catalogued features on the near side with the Sun between SUN_MIN_DEG and
    sun_max_deg over them; moon: a report of the Moon (colongitude, subsolar latitude, libration: sunmoon.moon_disc).
    With the disc's radius on the picture, ones smaller than MIN_SIZE_PX are left out. Each: name, type, lat, lon,
    km, sun_deg (its altitude), when ("sunrise" or "sunset"), x and y (disc radii, east limb and north up)."""
    if count <= 0 or not moon:
        return []
    cat = catalogue()
    lat = np.array([r["lat"] for r in cat])
    lon = np.array([r["lon"] for r in cat])
    km = np.array([r["km"] for r in cat])
    h = sun_altitude_deg(lat, lon, moon["colongitude_deg"], moon["subsolar_lat_deg"])
    x, y, cosc = disc_xy(lat, lon, moon["libration_lat_deg"], moon["libration_lon_deg"])
    keep = (h >= SUN_MIN_DEG) & (h <= sun_max_deg) & (cosc > 0.05)
    if r_px:
        keep &= km / MOON_RADIUS_KM * r_px >= MIN_SIZE_PX
    rising = morning(lon, moon["colongitude_deg"])
    out = []
    for i in np.flatnonzero(keep)[:count]:
        r = cat[i]
        out.append({"name": r["name"], "type": r["type"], "lat": r["lat"], "lon": r["lon"], "km": r["km"],
                    "sun_deg": round(float(h[i]), 1), "when": "sunrise" if rising[i] else "sunset",
                    "x": round(float(x[i]), 4), "y": round(float(y[i]), 4)})
    return out

"""The named features near the terminator (#325): from a small bundled catalogue of the Moon's larger named
features, the ones the Sun has just risen or is about to set on at the capture's time, from the colongitude and
the subsolar latitude the report gives; and, optionally, the finished picture with them named
(final_labels.jpg), placed by the libration and the axis.

The catalogue (data/lunar_features.csv) holds the IAU's named craters 20 km across or more (not the lettered
satellite craters), the maria, lakes, bays and marshes, the mountain ranges, the mountains 10 km across or more,
the scarps, the valleys and the promontories: name, selenographic latitude and east longitude (deg), size
(km) and type. It comes from Jonathan McDowell's lunar nomenclature lists (planet4589.org/astro/lunar), which
merge the NASA Catalog of Lunar Nomenclature (Andersson and Whitaker 1982) with the USGS Gazetteer of
Planetary Nomenclature; see DATA-CREDITS.md.
"""
from __future__ import annotations

import csv
import functools
import math
import unicodedata
from pathlib import Path

import numpy as np

CATALOGUE = Path(__file__).resolve().parent / "data" / "lunar_features.csv"
MOON_RADIUS_KM = 1737.4
SUN_MIN_DEG = -1.0          # a little past the terminator still counts: peaks and rims catch the Sun first
MIN_SIZE_PX = 4.0           # a feature smaller than this on the picture isn't listed
YELLOW = (0, 210, 255)      # the labels' colour (BGR)


@functools.lru_cache(maxsize=1)
def catalogue() -> tuple[dict, ...]:
    """The bundled features, largest first: {"name", "lat", "lon" (east), "km", "type"}."""
    with CATALOGUE.open(encoding="utf-8", newline="") as f:
        rows = [{"name": r["name"], "lat": float(r["lat_deg"]), "lon": float(r["lon_deg"]),
                 "km": float(r["diameter_km"]), "type": r["type"]} for r in csv.DictReader(f)]
    return tuple(sorted(rows, key=lambda r: -r["km"]))


def sun_altitude_deg(lat, lon, colongitude_deg: float, subsolar_lat_deg: float):
    """The Sun's altitude (deg) over selenographic (lat, east lon): sin h = sin b0 sin b + cos b0 cos b
    sin(c + lon), c the colongitude (Meeus, Astronomical Algorithms, ch. 53)."""
    b, ll = np.radians(lat), np.radians(lon)
    b0, c = math.radians(subsolar_lat_deg), math.radians(colongitude_deg)
    return np.degrees(np.arcsin(np.clip(np.sin(b0) * np.sin(b) + np.cos(b0) * np.cos(b) * np.sin(c + ll), -1, 1)))


def disc_xy(lat, lon, lib_lat_deg: float, lib_lon_deg: float):
    """Orthographic view from the Earth: x towards the Moon's east limb (Mare Crisium's side; on the sky's west),
    y towards its north pole, in disc radii, and cos of the angle from the disc's centre (> 0: on the near side)."""
    b, ll = np.radians(lat), np.radians(lon)
    b0, l0 = math.radians(lib_lat_deg), math.radians(lib_lon_deg)
    x = np.cos(b) * np.sin(ll - l0)
    y = np.cos(b0) * np.sin(b) - np.sin(b0) * np.cos(b) * np.cos(ll - l0)
    cosc = np.sin(b0) * np.sin(b) + np.cos(b0) * np.cos(b) * np.cos(ll - l0)
    return x, y, cosc


def near_terminator(moon: dict, count: int = 12, sun_max_deg: float = 10.0, r_px: float | None = None) -> list[dict]:
    """The `count` largest catalogued features on the near side with the Sun between SUN_MIN_DEG and
    sun_max_deg over them; moon: lunarproc's report of the Moon (colongitude, subsolar latitude,
    libration). With the disc's radius on the picture, ones smaller than MIN_SIZE_PX are left out. Each:
    name, type, lat, lon, km, sun_deg (its altitude), when ("sunrise" or "sunset"), x and y (disc radii,
    east limb and north up)."""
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
    # the morning terminator is where the Sun rises: c + lon near 0; its hour angle tells the two apart
    hour = (moon["colongitude_deg"] + lon + 180.0) % 360.0 - 180.0
    out = []
    for i in np.flatnonzero(keep)[:count]:
        r = cat[i]
        out.append({"name": r["name"], "type": r["type"], "lat": r["lat"], "lon": r["lon"], "km": r["km"],
                    "sun_deg": round(float(h[i]), 1), "when": "sunrise" if abs(hour[i]) < 90 else "sunset",
                    "x": round(float(x[i]), 4), "y": round(float(y[i]), 4)})
    return out


def picture_xy(feature: dict, centre: tuple[float, float], r_px: float, orientation: str, p_deg: float):
    """Where a listed feature sits on the finished picture (px): `orientation` 'lunar' (the Moon's north up)
    or 'celestial' (north up, east left: the Moon's axis at position angle P, turned that far
    counter-clockwise)."""
    x, y = feature["x"], feature["y"]
    if orientation == "celestial":
        p = math.radians(p_deg)
        x, y = x * math.cos(p) - y * math.sin(p), x * math.sin(p) + y * math.cos(p)
    return centre[0] + r_px * x, centre[1] - r_px * y


def placement(result: dict, frep: dict) -> tuple | None:
    """The finished picture's disc (centre, radius in px) and orientation, when the features can be placed
    on it: a whole disc turned to the Moon's or the sky's north. None otherwise."""
    o = result.get("orientation") or {}
    crop, limb = frep.get("crop"), frep.get("limb") or {}
    if o.get("asked") not in ("lunar", "celestial") or o.get("rotation_deg") is None or not crop \
            or not limb.get("ok") or not limb.get("r"):
        return None
    half = crop["size"] / 2
    cx, cy = crop["disc_centre"]
    return (cx - (round(cx) - half), cy - (round(cy) - half)), float(limb["r"]), o["asked"]


def _ascii(name: str) -> str:
    """The name without accents (OpenCV's text draws ASCII only): Schrödinger -> Schrodinger."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def _free_spot(taken: list, px: float, py: float, rr: float, tw: int, th: int):
    """Where a name of tw x th px can go beside a mark at (px, py) of radius rr: right of it, else left of it,
    without covering a name already placed (the larger features are named first). The text's origin, or None."""
    for x0 in (px + rr + 4, px - rr - 4 - tw):
        box = (x0, py - th / 2 - 2, x0 + tw, py + th / 2 + 2)
        if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in taken):
            taken.append(box)
            return round(x0), round(py + th / 2)
    return None


def draw(final, features: list[dict], where: tuple, p_deg: float):
    """The finished picture (8-bit) with each feature marked and named."""
    import cv2
    img = np.asarray(final)
    img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img.copy()
    centre, r_px, how = where
    size = max(0.35, min(1.2, img.shape[0] / 1400))
    thick = max(1, round(size * 2))
    taken: list[tuple] = []
    for f in features:
        px, py = picture_xy(f, centre, r_px, how, p_deg)
        if f["type"] == "Crater":                          # a crater ringed at its size, anything larger dotted
            rr = max(3, round(0.5 * f["km"] / MOON_RADIUS_KM * r_px))
            cv2.circle(img, (round(px), round(py)), rr, YELLOW, thick, cv2.LINE_AA)
        else:
            rr = 2 + thick
            cv2.circle(img, (round(px), round(py)), rr, YELLOW, -1, cv2.LINE_AA)
        name = _ascii(f["name"])
        (tw, th), _base = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, size, thick + 2)
        at = _free_spot(taken, px, py, rr, tw, th)
        if at is None:                                   # no room beside it: marked, not named
            continue
        cv2.putText(img, name, at, cv2.FONT_HERSHEY_SIMPLEX, size, (0, 0, 0), thick + 2, cv2.LINE_AA)
        cv2.putText(img, name, at, cv2.FONT_HERSHEY_SIMPLEX, size, YELLOW, thick, cv2.LINE_AA)
    return img

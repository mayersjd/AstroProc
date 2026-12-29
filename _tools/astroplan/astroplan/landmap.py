"""A map of the land for the eclipse maps: Natural Earth's outlines and cities (data/land.xz and cities.csv, made by
dev/make_land_map.py), drawn offline around any point of the Earth.

The map shows equal areas true to size (Lambert's azimuthal equal-area projection), so it works as well over the pole
and the date line as over the equator. Each pixel looks up whether its place is land.
"""
from __future__ import annotations

import csv
import functools
import lzma
import math
import struct
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data"
R_KM = 6371.0
SEA, LAND, GRID = (24, 34, 54), (62, 66, 62), (46, 58, 84)
MASK_PX = 5000              # the look-up map of land is at most this many pixels wide


@functools.lru_cache(maxsize=1)
def outlines() -> tuple[tuple[int, np.ndarray], ...]:
    """The land (0) and the lakes (1): each kind and its points (longitude, latitude in degrees)."""
    raw = lzma.decompress((DATA / "land.xz").read_bytes())
    out, at = [], 0
    while at < len(raw):
        kind, n = struct.unpack_from("<HI", raw, at)
        steps = np.frombuffer(raw, "<i2", 2 * n, at + 6).reshape(2, n)
        out.append((kind, (np.cumsum(steps, axis=1, dtype=np.int16) / 100.0).T))
        at += 6 + 4 * n
    return tuple(out)


@functools.lru_cache(maxsize=1)
def cities() -> tuple[dict, ...]:
    """The world's large cities and capitals, the largest first: name, country, lat, lon, people."""
    with (DATA / "cities.csv").open(encoding="utf-8", newline="") as f:
        return tuple({**r, "lat": float(r["lat"]), "lon": float(r["lon"]), "people": int(r["people"])}
                     for r in csv.DictReader(f))


class View:
    """A map `w` by `h` pixels around a point, `half_km` from its middle to its nearer edge."""

    def __init__(self, lat: float, lon: float, half_km: float, w: int, h: int):
        self.lat, self.lon, self.w, self.h = lat, lon, w, h
        # the edge's distance over the ground, as the projection shows it
        self.px_km = min(w, h) / 2 / (2 * R_KM * math.sin(min(half_km / R_KM, math.pi * 0.95) / 2))

    def to_px(self, lat, lon) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Where places are on the picture, and how far each is from its middle (deg)."""
        la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float) - self.lon)
        s0, c0 = math.sin(math.radians(self.lat)), math.cos(math.radians(self.lat))
        cos = np.clip(s0 * np.sin(la) + c0 * np.cos(la) * np.cos(lo), -1.0, 1.0)
        k = R_KM * np.sqrt(2.0 / np.maximum(1.0 + cos, 1e-9)) * self.px_km
        return (self.w / 2 + k * np.cos(la) * np.sin(lo),
                self.h / 2 - k * (c0 * np.sin(la) - s0 * np.cos(la) * np.cos(lo)), np.degrees(np.arccos(cos)))

    def places(self) -> tuple[np.ndarray, np.ndarray]:
        """The latitude and longitude at each pixel; NaN outside the globe."""
        x = (np.arange(self.w) + 0.5 - self.w / 2) / self.px_km
        y = (self.h / 2 - np.arange(self.h) - 0.5) / self.px_km
        x, y = np.meshgrid(x, y)
        rho = np.hypot(x, y)
        with np.errstate(invalid="ignore", divide="ignore"):
            c = 2 * np.arcsin(np.where(rho <= 2 * R_KM, rho / (2 * R_KM), np.nan))
            s0, c0 = math.sin(math.radians(self.lat)), math.cos(math.radians(self.lat))
            near = np.where(rho > 0, rho, 1.0)
            lat = np.arcsin(np.clip(np.cos(c) * s0 + y * np.sin(c) * c0 / near, -1, 1))
            lon = np.arctan2(x * np.sin(c), near * c0 * np.cos(c) - y * s0 * np.sin(c))
        return np.degrees(lat), (np.degrees(lon) + self.lon + 180) % 360 - 180


def _land(lat: np.ndarray, lon: np.ndarray, mid_lon: float) -> np.ndarray:
    """How much land (0 to 1) is at each place."""
    from PIL import Image, ImageDraw
    off = (lon - mid_lon + 180) % 360 - 180
    lo0, lo1 = float(np.nanmin(off)) - 0.1, float(np.nanmax(off)) + 0.1
    la0, la1 = float(np.nanmin(lat)) - 0.1, float(np.nanmax(lat)) + 0.1
    k = min(MASK_PX / (lo1 - lo0), MASK_PX / (la1 - la0), 100.0)
    size = (max(2, int((lo1 - lo0) * k)), max(2, int((la1 - la0) * k)))
    img = Image.new("L", size, 0)
    d = ImageDraw.Draw(img)
    for want, fill in ((0, 255), (1, 0)):                          # the land, then the lakes in it
        for kind, p in outlines():
            if kind != want or p[:, 1].max() < la0 or p[:, 1].min() > la1:
                continue
            for turn in (-360.0, 0.0, 360.0):
                x = p[:, 0] - mid_lon + turn
                if x.max() >= lo0 and x.min() <= lo1:
                    d.polygon(list(zip(((x - lo0) * k).tolist(), ((la1 - p[:, 1]) * k).tolist(), strict=True)), fill=fill)
    m = np.asarray(img)
    ok = ~np.isnan(lat)
    out = np.zeros(lat.shape, np.float32)
    ix = np.clip(((off[ok] - lo0) * k).astype(int), 0, size[0] - 1)
    iy = np.clip(((la1 - lat[ok]) * k).astype(int), 0, size[1] - 1)
    out[ok] = m[iy, ix] / 255.0
    return out


def draw(view: View, grid_deg: float | None = None):
    """The map as a Pillow picture: sea, land and a grid of latitude and longitude."""
    from PIL import Image, ImageDraw
    two = View(view.lat, view.lon, 1.0, view.w * 2, view.h * 2)     # twice as large, then halved: a smooth coast
    two.px_km = view.px_km * 2
    lat, lon = two.places()
    land = _land(lat, lon, view.lon)[..., None]
    rgb = np.asarray(SEA, np.float32) * (1 - land) + np.asarray(LAND, np.float32) * land
    rgb[np.isnan(lat)] = (8, 10, 18)
    img = Image.fromarray(rgb.astype(np.uint8)).resize((view.w, view.h), Image.Resampling.BOX)
    d = ImageDraw.Draw(img)
    step = grid_deg or _grid_step(view)
    for g in np.arange(-90 + step, 90, step):
        line(d, view, np.full(181, g), np.linspace(-180, 180, 181), GRID, 1)
    for g in np.arange(-180, 180, step):
        line(d, view, np.linspace(-90 + step, 90 - step, 91), np.full(91, g), GRID, 1)
    return img


def _grid_step(view: View) -> float:
    across = max(view.w, view.h) / view.px_km / 111.2
    return next((s for s in (1, 2, 5, 10, 15) if across / s <= 10), 30)


def line(d, view: View, lat, lon, colour, width: int) -> None:
    """A line over the map; the parts more than 150 degrees from its middle are left out."""
    x, y, far = view.to_px(lat, lon)
    run: list[tuple[float, float]] = []
    for px, py, f in zip(x.tolist(), y.tolist(), far.tolist(), strict=True):
        if f < 150:
            run.append((px, py))
            continue
        if len(run) > 1:
            d.line(run, fill=colour, width=width)
        run = []
    if len(run) > 1:
        d.line(run, fill=colour, width=width, joint="curve")

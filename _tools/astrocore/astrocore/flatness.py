"""How evenly sharp the stars are across a stack's field: tilt and field curvature.

`measure` splits the field into GRID x GRID zones and finds the stars in each (astrocore.stars, up to
MAX_STARS in all): each zone's median star size (FWHM, pixels) and elongation. A fit of
star size over the field,

    fwhm = a + b u + c v + d (u^2 + v^2)      u, v from -1 at one edge to 1 at the other,

gives the two patterns this can tell apart, compared where the outer zones' middles are (EDGE). A slope (b, c) is **tilt**: stars grow toward one side,
the sensor isn't square to the light path. A bowl (d) is **field curvature**: stars grow toward
every corner alike, as when the spacing between a flattener or reducer and the sensor (the back
focus) is off. Each is stated as a pattern only ("stars toward the top-left are 30 % larger than
toward the bottom-right"); which screw to turn, or whether the spacing is too short or too long,
can't be read reliably from one stack.

`heat_map` draws the zones (flatness.png) and `corners` cuts the four corners, the edges' middles
and the centre at full size into one 3 x 3 tile (flatness_corners.jpg), as PixInsight's
AberrationInspector does. `report` does all three for a stack; it only reports and never changes
the stack.
"""
from __future__ import annotations

import math
import textwrap
from pathlib import Path

import numpy as np

from . import layout
from . import stars as _stars
from .chart import _font
from .health import direction

GRID = 5               # zones across and down
MAX_STARS = 1500       # stars measured
MIN_STARS = 30         # fewer: no verdict
MIN_ZONE = 3           # stars a zone needs to be drawn
ODD = 1.5              # a zone whose "stars" are this many times as wide as most zones' holds something else
LIMIT = 0.15           # a pattern is named when stars differ by this share (15 %)
TILE = 256             # each piece of the corners tile, pixels
EDGE = 1 - 1 / GRID    # where the outer zones' middles are (u, v), where sizes are compared


def _good(st: dict) -> np.ndarray:
    """Stars fit to measure: unsaturated, well above the noise, wider than a pixel."""
    return ~st["sat"] & (st["peak"] >= 15) & (st["fwhm"] > 0.8)


def zones(x, y, v, shape, grid: int = GRID) -> list[list[float | None]]:
    """Median of v per zone (rows top to bottom), None where a zone has fewer than MIN_ZONE stars."""
    h, w = shape
    r = np.clip((np.asarray(y) * grid / h).astype(int), 0, grid - 1)
    c = np.clip((np.asarray(x) * grid / w).astype(int), 0, grid - 1)
    out = []
    for i in range(grid):
        row = []
        for j in range(grid):
            sel = (r == i) & (c == j)
            row.append(round(float(np.median(np.asarray(v)[sel])), 2) if sel.sum() >= MIN_ZONE else None)
        out.append(row)
    return out


def fit(x, y, fwhm, shape) -> np.ndarray | None:
    """a, b, c, d of fwhm = a + b u + c v + d (u^2 + v^2), u and v from -1 to 1 across the image, fitted
    twice (the second time without stars 3 MADs off the first fit). None with too few stars."""
    h, w = shape
    u = (np.asarray(x, float) - w / 2) / (w / 2)
    v = (np.asarray(y, float) - h / 2) / (h / 2)
    f = np.asarray(fwhm, float)
    a = np.column_stack([np.ones_like(u), u, v, u * u + v * v])
    keep = np.ones(len(f), bool)
    p = None
    for _ in range(2):
        if keep.sum() < MIN_STARS:
            return None
        p = np.linalg.lstsq(a[keep], f[keep], rcond=None)[0]
        res = f - a @ p
        mad = float(np.median(np.abs(res[keep] - np.median(res[keep])))) * 1.4826
        keep = np.abs(res) <= 3 * mad if mad > 0 else keep
    return p


def _opposite(side: str) -> str:
    words = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}
    return "the " + "-".join(words[s] for s in side.removeprefix("the ").split("-"))


def _patterns(p: np.ndarray, corners_elong: float, centre_elong: float) -> tuple[dict, list[str]]:
    """The tilt and curvature the fit shows, and the sentences that name them."""
    a, b, c, d = (float(t) for t in p)
    g = math.hypot(b, c) * EDGE
    tilt = (a + g) / (a - g) - 1 if a > g else float("inf")
    curve = (a + 2 * EDGE * EDGE * d) / a - 1 if a > 0 else 0.0
    side = direction(b, c)
    found = {"centre_fwhm_px": round(a, 2), "tilt": round(tilt, 3), "tilt_toward": side if g > 0 else None,
             "curvature": round(curve, 3), "corners_elong": round(corners_elong, 2),
             "centre_elong": round(centre_elong, 2)}
    says = []
    if tilt >= LIMIT:
        says.append(f"stars toward {side} are {round(100 * tilt)} % larger than toward {_opposite(side)}: "
                    f"tilt (the sensor isn't square to the light path)")
    if curve >= LIMIT:
        stretched = (f", and more stretched (elongation {corners_elong:.2f} against {centre_elong:.2f})"
                     if corners_elong - centre_elong >= 0.1 else "")
        says.append(f"stars in the corners are {round(100 * curve)} % larger than in the centre, about evenly"
                    f"{stretched}: field curvature, often the spacing between a flattener or reducer and the "
                    f"sensor (back focus)")
    elif curve <= -LIMIT:
        says.append(f"stars in the centre are {round(-100 * curve)} % larger than in the corners: focused "
                    f"for the edges rather than the middle")
    return found, says


def _ring(x, y, shape) -> tuple[np.ndarray, np.ndarray]:
    """Stars in the corners (outer quarter of each side, both ways) and in the middle third."""
    h, w = shape
    u, v = np.abs(np.asarray(x) / w - 0.5) * 2, np.abs(np.asarray(y) / h - 0.5) * 2
    return (u > 0.5) & (v > 0.5), (u < 1 / 3) & (v < 1 / 3)


def _med(v: np.ndarray, sel: np.ndarray) -> float:
    return float(np.median(v[sel])) if sel.sum() >= MIN_ZONE else float("nan")


def _zone_stars(lum: np.ndarray, valid: np.ndarray | None, grid: int) -> tuple[np.ndarray, ...]:
    """x, y, fwhm and elongation of the good stars, found zone by zone (so a large sensor's stack is never
    copied whole, and a bright zone can't take every star)."""
    h, w = lum.shape
    parts = []
    for i in range(grid):
        for j in range(grid):
            y0, y1, x0, x1 = i * h // grid, (i + 1) * h // grid, j * w // grid, (j + 1) * w // grid
            v = None if valid is None else valid[y0:y1, x0:x1]
            if v is not None and v.mean() < 0.5:
                continue
            st = _stars.detect(lum[y0:y1, x0:x1], sigma=8, max_stars=MAX_STARS // (grid * grid), valid=v,
                               noise_in_valid=v is not None)
            good = _good(st)
            parts.append(np.column_stack([st["x"][good] + x0, st["y"][good] + y0, st["fwhm"][good],
                                          st["elong"][good]]))
    a = np.concatenate(parts) if parts else np.zeros((0, 4))
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def _verdict(says: list[str], zf: list[list[float | None]]) -> str:
    """The patterns found, or how evenly sized the zones' stars are."""
    if says:
        return "; ".join(says)
    vals = [z for row in zf for z in row if z]
    if not vals:
        return "even"
    stars = [z for z in vals if z <= ODD * float(np.median(vals))]
    other = len(vals) - len(stars)
    return f"even: star size within {round(100 * (max(stars) / min(stars) - 1))} % across the field" + (
        f", but for {other} of its {len(vals)} parts, where something wider than stars was measured, such as a galaxy" if other else "")


def measure(lum: np.ndarray, valid: np.ndarray | None = None, grid: int = GRID) -> dict:
    """The stack's flatness from its brightness (2-D, linear). ok False with a note when there are
    too few stars or the field isn't covered enough to say."""
    shape = lum.shape
    if valid is not None and valid.mean() < 0.6:
        return {"ok": False, "note": f"only {round(100 * float(valid.mean()))} % of the field is covered"}
    x, y, fw, el = _zone_stars(lum, valid, grid)
    if len(x) < MIN_STARS:
        return {"ok": False, "stars": int(len(x)), "note": f"too few stars to measure ({len(x)})"}
    p = fit(x, y, fw, shape)
    if p is None or p[0] <= 0:
        return {"ok": False, "stars": int(len(x)), "note": "star size couldn't be fitted over the field"}
    corner, centre = _ring(x, y, shape)
    found, says = _patterns(p, _med(el, corner), _med(el, centre))
    zf = zones(x, y, fw, shape, grid)
    return {"ok": True, "stars": int(len(x)), "grid": grid, "zones_fwhm_px": zf,
            "zones_elong": zones(x, y, el, shape, grid), **found, "flat": not says, "verdict": _verdict(says, zf)}


# --------------------------------------------------------------------------- pictures
def _colour(ratio: float) -> tuple[int, int, int]:
    """A zone's colour from its size against the centre's: blue (smaller) through grey to red (50 % larger)."""
    t = max(-1.0, min(1.0, (ratio - 1) / 0.5))
    if t >= 0:
        return (int(90 + 165 * t), int(95 - 45 * t), int(105 - 55 * t))
    return (int(90 + 10 * t), int(95 + 40 * -t), int(105 + 120 * -t))


def heat_map(path: Path, m: dict, shape: tuple[int, int], title: str = "") -> str | None:
    """flatness.png: the zones coloured by star size against the centre's, each with its size in pixels,
    an arrow toward the larger stars when there is tilt, and the verdict underneath."""
    if not m.get("ok"):
        return None
    from PIL import Image, ImageDraw
    h, w = shape
    W = 600
    H = max(1, round(W * h / w))
    g = m["grid"]
    img = Image.new("RGB", (W, H + 92), (14, 16, 24))
    d = ImageDraw.Draw(img)
    f, fs = _font(16), _font(13)
    centre = m["centre_fwhm_px"]
    for i, row in enumerate(m["zones_fwhm_px"]):
        for j, z in enumerate(row):
            box = (j * W // g, i * H // g, (j + 1) * W // g - 2, (i + 1) * H // g - 2)
            d.rectangle(box, fill=_colour(z / centre) if z else (40, 42, 50))
            if z:
                d.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), f"{z:.1f}", fill=(240, 240, 245),
                       font=f, anchor="mm")
    _tilt_arrow(d, m, W, H)
    d.text((8, H + 8), (title + ": " if title else "") + f"star size (FWHM, px) by zone, {m['stars']} stars",
           fill=(225, 225, 230), font=fs)
    d.multiline_text((8, H + 30), textwrap.fill(m["verdict"], 88, max_lines=3, placeholder=" …"),
                     fill=(200, 200, 210), font=fs, spacing=4)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return str(path)


def _tilt_arrow(d, m: dict, W: int, H: int) -> None:
    """An arrow from the centre toward the larger stars, when the tilt is named."""
    if m["tilt"] < LIMIT or not m.get("tilt_toward"):
        return
    names = {"right": 0, "top-right": 45, "top": 90, "top-left": 135, "left": 180, "bottom-left": 225,
             "bottom": 270, "bottom-right": 315}
    a = math.radians(names[m["tilt_toward"].removeprefix("the ")])
    cx, cy, r = W / 2, H / 2, min(W, H) * 0.3
    ex, ey = cx + r * math.cos(a), cy - r * math.sin(a)
    d.line((cx, cy, ex, ey), fill=(255, 255, 255), width=3)
    for s in (0.45, -0.45):
        d.line((ex, ey, ex - 14 * math.cos(a + s), ey + 14 * math.sin(a + s)), fill=(255, 255, 255), width=3)


def _stretch(crops: list[np.ndarray]) -> list[np.ndarray]:
    """The crops brightened alike: background to black, the 99.8th percentile to white, an asinh curve."""
    allv = np.concatenate([c.reshape(-1, c.shape[-1]) for c in crops])
    allv = allv[np.isfinite(allv).all(axis=1)]
    if not len(allv):
        return [np.zeros(c.shape, np.uint8) for c in crops]
    bg = np.median(allv, axis=0)
    top = float(np.percentile(allv - bg, 99.8)) or 1.0
    out = []
    for c in crops:
        v = np.clip(np.nan_to_num(c - bg) / top, 0, None)
        out.append((np.clip(np.arcsinh(10 * v) / np.arcsinh(10), 0, 1) * 255).astype(np.uint8))
    return out


def corners(path: Path, rgb: np.ndarray, size: int = TILE) -> str | None:
    """flatness_corners.jpg: the four corners, the middle of each edge and the centre, each size x size at full
    resolution, in a 3 x 3 tile with thin gaps."""
    h, w = rgb.shape[:2]
    s = int(min(size, h // 3, w // 3))
    if s < 16:
        return None
    ys, xs = (0, (h - s) // 2, h - s), (0, (w - s) // 2, w - s)
    crops = [rgb[y:y + s, x:x + s].astype(np.float32) for y in ys for x in xs]
    crops = _stretch([c if c.ndim == 3 else c[..., None].repeat(3, axis=2) for c in crops])
    gap = 4
    tile = np.full((3 * s + 2 * gap, 3 * s + 2 * gap, 3), 40, np.uint8)
    for k, c in enumerate(crops):
        i, j = divmod(k, 3)
        tile[i * (s + gap):i * (s + gap) + s, j * (s + gap):j * (s + gap) + s] = c[..., :3]
    from PIL import Image
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(tile).save(path, quality=92)
    return str(path)


def report(out_dir: Path, rgb: np.ndarray, valid: np.ndarray | None = None, title: str = "") -> dict:
    """measure, heat_map and corners for one stack (linear RGB) in out_dir. The measurement, with the
    pictures written under "images"; never raises (a failure is a note)."""
    try:
        lum = np.nan_to_num(rgb.mean(axis=2) if rgb.ndim == 3 else rgb).astype(np.float32)
        m = measure(lum, valid)
        pics = [p for p in (heat_map(layout.to(out_dir, "flatness.png"), m, lum.shape, title),
                            corners(layout.to(out_dir, "flatness_corners.jpg"), rgb)) if p]
        return {**m, "images": pics}
    except Exception as e:  # noqa: BLE001 - a report must not stop the stack
        return {"ok": False, "note": f"not measured ({type(e).__name__}: {e})", "images": []}


def message(group: str, m: dict) -> str:
    """The log line for a stack's flatness."""
    return f"{group}: field flatness: " + (m["verdict"] if m.get("ok") else m.get("note", "not measured"))

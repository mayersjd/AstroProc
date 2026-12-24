"""Dust that a flat from another session has and the lights don't (calibrate.flat_dust).

A dust grain near the sensor or on a filter throws a soft shadow at one place on the sensor. A flat records it,
and dividing by the flat takes it out of the lights. Dust moves, though: when the camera was taken off or a filter
changed between the flat and the lights, the flat still has shadows that the lights don't, and dividing by it
prints each one into every light as a bright spot. The vignetting in that flat is as good as ever.

repair() looks at each shadow of the flat in the median of several lights, calibrated but not divided by any
flat. How much of the shadow the lights have is one number, `share`: the flat's shadow profile fitted to the
lights by least squares, 1 when the lights have it and 0 when they don't. The same profile fitted at places
around the spot, where there is no dust, gives that number's error. A shadow whose share is surely below a half
(share + 2 x error) is filled in from the flat around it, with the pixels' own differences and the vignetting
kept. All others stay, also when the lights can't tell.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import calcheck as _cc

LIGHTS = 12                # at most this many lights, evenly spread over the group, are looked at
MIN_LIGHTS = 3             # with fewer their stars don't go away in the median
MAX_SPOTS = 60             # at most this many shadows of a flat are looked at
GONE = 0.5                 # filled in when share + 2 x its error is below this
CORE, EDGE, RING = 1.5, 2.2, 3.5   # x a spot's radius: filled fully to CORE, fading out to EDGE; the field around it to RING


def _reduced(mosaic: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """A mosaic as 2x2 means, and those in blocks of k: about calcheck.WORK_WIDTH pixels across."""
    lum, ok = _cc._superpixel_lum(mosaic)
    return _cc._block(lum, ok, k) if k > 1 else (lum, ok)


def _step(shape) -> int:
    return max(1, int(math.ceil(shape[1] // 2 / _cc.WORK_WIDTH)))


def flat_shadows(flat: np.ndarray) -> tuple[list[dict], np.ndarray, np.ndarray]:
    """A master flat's dust shadows (calcheck.spots, darker than their surroundings), its smooth vignetting and
    where it is lit, all at the working size."""
    lum, ok = _cc._flat_lit(flat, True, None)
    k = _step(flat.shape)
    if k > 1:
        lum, ok = _cc._block(lum, ok, k)
    with np.errstate(invalid="ignore", divide="ignore"):
        smooth = np.exp(_cc.vignetting_model(np.log(np.maximum(lum, 1e-3)), ok))
        rel = np.where(ok & (smooth > 0), lum / np.maximum(smooth, 1e-6) - 1, 0)
    dark = _cc.spots(rel, ok, max_spots=MAX_SPOTS).get("dark", [])
    return dark, smooth, ok


def _small_stars_out(img: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.medianBlur(img.astype(np.float32), 5)


def lights_median(paths: list[str], calib_fn, read, smooth: np.ndarray, k: int) -> tuple[np.ndarray | None, int]:
    """The median of up to LIGHTS lights, each calibrated without a flat, at the working size, divided by the
    flat's smooth vignetting and by its own sky; and how many there were. Small stars go in a 5 x 5 median of
    each light, the others in the median of the lights when the frames moved."""
    n = min(LIGHTS, len(paths))
    picks = [paths[i] for i in sorted({round(j * (len(paths) - 1) / max(n - 1, 1)) for j in range(n)})]
    got = []
    for p in picks:
        try:
            mosaic, meta = read(Path(p))
        except Exception:  # noqa: BLE001 - an unreadable light: the others decide
            continue
        small, _ok = _reduced(calib_fn(mosaic, meta), k)
        if small.shape != smooth.shape:
            continue
        img = (_small_stars_out(small) / np.maximum(smooth, 1e-3)).astype(np.float32)
        sky = float(np.median(img[::3, ::3]))
        if sky > 0:
            got.append(img / sky)
    return (np.median(got, axis=0) if len(got) >= MIN_LIGHTS else None), len(got)


def _window(img: np.ndarray, x: float, y: float, radius: float) -> tuple[np.ndarray, np.ndarray] | None:
    """The square around (x, y) out to RING x radius, NaN outside the picture, and each pixel's distance in radii.
    None when the spot itself reaches outside or more than half of the ring around it does."""
    half = int(math.ceil(RING * radius))
    cx, cy = int(round(x)), int(round(y))
    y0, y1, x0, x1 = cy - half, cy + half + 1, cx - half, cx + half + 1
    win = np.full((2 * half + 1, 2 * half + 1), np.nan, np.float32)
    ya, yb, xa, xb = max(y0, 0), min(y1, img.shape[0]), max(x0, 0), min(x1, img.shape[1])
    if ya >= yb or xa >= xb:
        return None
    win[ya - y0:yb - y0, xa - x0:xb - x0] = img[ya:yb, xa:xb]
    g = np.arange(-half, half + 1)
    dist = np.hypot(*np.meshgrid(g, g)) / radius
    seen = np.isfinite(win)
    if not seen[dist <= CORE].all() or seen[(dist > EDGE) & (dist <= RING)].mean() < 0.5:
        return None
    return win, dist


def _profile(win: np.ndarray, dist: np.ndarray) -> np.ndarray:
    """The window as a share above (or below) a plane through the ring around the spot; 0 outside the picture."""
    ring = (dist > EDGE) & (dist <= RING) & np.isfinite(win)
    yy, xx = np.mgrid[:win.shape[0], :win.shape[1]]
    a = np.stack([np.ones(win.shape), xx, yy], -1)
    c, *_ = np.linalg.lstsq(a[ring], win[ring], rcond=None)
    plane = a @ c
    return np.nan_to_num(win / np.where(np.abs(plane) > 1e-6, plane, 1e-6) - 1)


def shadow_share(light: np.ndarray, rel: np.ndarray, spot: dict) -> tuple[float, float] | None:
    """How much of the flat's shadow the lights have (1 all, 0 none) and that number's error, from the same fit
    at 12 places around the spot. None at the edge of the field."""
    h, w = rel.shape
    x, y, r = spot["x"] * w, spot["y"] * h, spot["radius_px"]
    got = _window(rel, x, y, r)
    if got is None:
        return None
    dist = got[1]
    shape = _profile(got[0], dist) * (dist <= EDGE)
    power = float((shape * shape).sum())
    if power <= 0:
        return None

    def fit(px, py):
        win = _window(light, px, py, r)
        return None if win is None else float((_profile(win[0], dist) * shape).sum()) / power
    here = fit(x, y)
    around = [fit(x + d * r * math.cos(t), y + d * r * math.sin(t))
              for d in (4.5, 6.5) for t in np.arange(6) * math.pi / 3 + (0 if d < 5 else math.pi / 6)]
    around = [v for v in around if v is not None]
    if here is None or len(around) < 4:
        return None
    return here, 1.4826 * float(np.median(np.abs(np.array(around) - np.median(around))))


def _fill(flat: np.ndarray, rel: np.ndarray, spots: list[dict], k: int) -> np.ndarray:
    """The flat with these shadows taken out: divided by each shadow's own smoothed profile, which fades to 1
    around it."""
    import cv2
    h, w = rel.shape
    corr = np.ones((h, w), np.float32)
    for s in spots:
        x, y, r = s["x"] * w, s["y"] * h, s["radius_px"]
        win, dist = _window(rel, x, y, r)
        fade = np.clip((EDGE - dist) / (EDGE - CORE), 0, 1)
        half = win.shape[0] // 2
        cx, cy = int(round(x)), int(round(y))
        prof = cv2.GaussianBlur(_profile(win, dist).astype(np.float32), (0, 0), 0.8)
        mult = 1 + prof * fade.astype(np.float32)
        y0, x0 = max(cy - half, 0), max(cx - half, 0)
        y1, x1 = min(cy + half + 1, h), min(cx + half + 1, w)
        corr[y0:y1, x0:x1] *= mult[y0 - cy + half:y1 - cy + half, x0 - cx + half:x1 - cx + half]
    size = 2 * k
    full = cv2.resize(corr, (w * size, h * size), interpolation=cv2.INTER_LINEAR)
    out = flat.astype(np.float32, copy=True)
    m = (min(out.shape[0], full.shape[0]), min(out.shape[1], full.shape[1]))
    out[:m[0], :m[1]] /= full[:m[0], :m[1]]
    return out


def repair(flat: np.ndarray, paths: list[str], calib_fn, read,
           shadows: tuple | None = None) -> tuple[np.ndarray | None, dict]:
    """The flat without the dust that the lights don't have, or None when nothing was filled in, and what was
    found: {"spots", "filled", "kept", "unsure", "lights", "list": [{"where", "x", "y", "across_px", "depth",
    "share", "error", "filled"}], "why"}. paths: the group's lights; calib_fn(mosaic, meta): the light calibrated
    without a flat; read(path): (mosaic, meta). shadows: flat_shadows(flat), when it is known already."""
    info: dict = {"spots": 0, "filled": 0, "kept": 0, "unsure": 0, "lights": 0, "list": []}
    spots, smooth, ok = flat_shadows(flat) if shadows is None else shadows
    info["spots"] = len(spots)
    if not spots:
        return None, {**info, "why": "the flat has no dust"}
    k = _step(flat.shape)
    light, info["lights"] = lights_median(paths, calib_fn, read, smooth, k)
    if light is None:
        return None, {**info, "unsure": len(spots), "why": f"fewer than {MIN_LIGHTS} lights to compare with"}
    lum, _ = _reduced(flat, k)
    rel = np.where(ok, lum / np.maximum(smooth, 1e-3), 1.0).astype(np.float32)
    gone = []
    seen = _small_stars_out(rel)                         # the lights' shadows went through the same filter
    for s in spots:
        got = shadow_share(light, seen, s)
        row = {"where": s["where"], "x": s["x"], "y": s["y"], "across_px": round(2 * s["radius_px"] * 2 * k),
               "depth": s["depth"], "share": None, "error": None, "filled": False}
        if got is None or got[1] > GONE / 2:
            info["unsure"] += 1
        elif got[0] + 2 * got[1] < GONE:
            row["filled"] = True
            gone.append(s)
        else:
            info["kept"] += 1
        if got is not None:
            row.update(share=round(got[0], 3), error=round(got[1], 3))
        info["list"].append(row)
    info["filled"] = len(gone)
    if not gone:
        return None, {**info, "why": "the lights have the flat's dust" if not info["unsure"] else
                      "the lights don't show that any of the flat's dust is gone"}
    return _fill(flat, rel, gone, k), {**info, "why": ""}

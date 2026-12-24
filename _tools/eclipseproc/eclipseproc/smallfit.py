"""The Sun and the Moon fitted precisely when they are small (#318): an annular eclipse through a short lens,
where the ring of fire is a pixel or two wide.

At that size the limb points that disks.fit_discs takes (where the brightness crosses half its level) are
pulled by the blur: the ring's two edges merge, the Sun comes out about a pixel too large and the Moon a pixel
and a half too small, and the Moon's offset from the Sun's centre is off by a pixel near the contacts. So the
picture is fitted whole instead: a limb-darkened Sun less a dark Moon, each an anti-aliased disc, blurred by a
Gaussian, on a flat sky, adjusted by least squares (both centres and radii, the level, the blur and the sky)
from fit_discs' answer. On the synthetic check the offset comes out within a few hundredths of a pixel in
annularity and the radii within 0.1 px, where fit_discs is 1 to 1.5 px off.

It works at full resolution: each colour of the Bayer mosaic is scaled to the others by its own level (behind
a solar filter the Sun has one colour), which doubles the half-size picture's detail.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage, optimize

SMALL_R_PX = 80.0          # a Sun smaller than this radius (full-resolution px) is fitted this way
LIMB_DARKENING = 0.6       # the Sun's linear limb darkening in visible light


def mosaic_lum(img: np.ndarray, cfa) -> np.ndarray:
    """A full-resolution brightness from a calibrated Bayer mosaic: each of the four positions of the 2x2 cell
    scaled by its own level (the 99th percentile) to their mean, so the cell's colours line up and the frame
    keeps its brightness (haze and exposure still tell frames apart)."""
    out = np.asarray(img, np.float32).copy()
    cells = [(dy, dx) for dy in (0, 1) for dx in (0, 1)]
    levels = [float(np.percentile(out[dy::2, dx::2], 99)) for dy, dx in cells]
    mean = float(np.mean(levels))
    for (dy, dx), lv in zip(cells, levels, strict=True):
        out[dy::2, dx::2] *= mean / (lv if lv > 1e-9 else 1.0)
    return out


def _model(p, yy, xx, ld: float, moon: bool = True):
    scx, scy, sr = p[0], p[1], p[2]
    lvl, sig, sky = p[-3], p[-2], p[-1]
    rs = np.hypot(xx - scx, yy - scy)
    mu = np.sqrt(np.clip(1 - (rs / sr) ** 2, 0, 1))
    img = lvl * np.clip(sr - rs + 0.5, 0, 1) * (1 - ld * (1 - mu))
    if moon:
        img = img * (1 - np.clip(p[5] - np.hypot(xx - p[3], yy - p[4]) + 0.5, 0, 1))
    return ndimage.gaussian_filter(img, max(sig, 0.05)) + sky


def refine(lum: np.ndarray, fit: dict, ld: float = LIMB_DARKENING) -> dict:
    """fit_discs' answer refined by fitting the picture whole (with the Moon when the answer has one). Returns
    the same layout: {"ok", "sun": {cx, cy, r}, "moon": {cx, cy, r} or None, "blur_px", "rms"}; `ok` False
    (and the input kept) when the fit doesn't settle."""
    s, m = fit["sun"], fit.get("moon")
    pad = int(s["r"] * 1.3) + 4
    h, w = lum.shape
    x0, y0 = int(max(0, s["cx"] - pad)), int(max(0, s["cy"] - pad))
    x1, y1 = int(min(w, s["cx"] + pad)), int(min(h, s["cy"] + pad))
    crop = np.asarray(lum[y0:y1, x0:x1], np.float64)
    if crop.size < 400:
        return {**fit, "ok": False, "reason": "too small a crop"}
    yy, xx = np.mgrid[0:crop.shape[0], 0:crop.shape[1]].astype(np.float64)
    sky = float(np.percentile(crop, 5))
    lvl = max(float(np.percentile(crop, 99.5)) - sky, 1e-9)
    p0 = [s["cx"] - x0, s["cy"] - y0, s["r"]] + ([m["cx"] - x0, m["cy"] - y0, m["r"]] if m else []) + [lvl, 1.0, sky]
    scale = [1.0] * (6 if m else 3) + [lvl, 0.5, lvl]
    try:
        res = optimize.least_squares(lambda p: (_model(p, yy, xx, ld, bool(m)) - crop).ravel(), p0, method="trf",
                                     x_scale=scale, diff_step=1e-3, max_nfev=200)
    except (ValueError, np.linalg.LinAlgError) as e:
        return {**fit, "ok": False, "reason": f"model fit failed: {e}"}
    p = res.x
    moved = np.hypot(p[0] - p0[0], p[1] - p0[1]) + abs(p[2] - p0[2])
    if m:
        moved += np.hypot(p[3] - p0[3], p[4] - p0[4])
    if not res.success or p[2] <= 0 or (m and p[5] <= 0) or moved > 0.5 * s["r"]:
        return {**fit, "ok": False, "reason": "model fit didn't settle"}
    return {"ok": True, "sun": {"cx": float(p[0] + x0), "cy": float(p[1] + y0), "r": float(p[2])},
            "moon": {"cx": float(p[3] + x0), "cy": float(p[4] + y0), "r": float(p[5])} if m else None,
            "blur_px": round(float(p[-2]), 3), "rms": float(np.sqrt(np.mean(res.fun ** 2))) / lvl}

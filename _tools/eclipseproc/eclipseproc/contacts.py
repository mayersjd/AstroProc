"""The contact (diamond ring and Baily's beads) frames: where the Moon is in each.

Used by the HDR stage's contact pictures (render.py), the timelapse and the real-time video.
"""
from __future__ import annotations

import math

import numpy as np

from . import imaging as im

CONTACT_RADIUS_TOL = 0.02    # a contact frame's Moon fit further than this from the Moon's size found something else
CONTACT_TOL_PX = 1.5         # ...but never below this: a small Moon's fits are off by up to about a pixel, whatever
                             # its size (#1026); one that glare has fooled is off by more
CONTACT_NEAR_S = 15.0        # frames this close in time say where the Moon is in one whose own fit fails


def moon_line(good: list[tuple[float, float, float]], t: float) -> tuple[float, float] | None:
    """Where the Moon should be at time t (s) by the (t, x, y) of the frames near it: their middle, or a line in
    time when the Moon clearly drifts across the frame. None without any."""
    near = sorted((g for g in good if abs(g[0] - t) <= CONTACT_NEAR_S), key=lambda g: abs(g[0] - t))[:6]
    if not near:
        return None
    g = np.array(near)
    out = np.median(g[:, 1:], axis=0)
    if len(g) >= 4:
        ts = g[:, 0] - g[:, 0].mean()
        for k in (0, 1):
            slope, c0 = np.polyfit(ts, g[:, k + 1], 1)
            err = np.std(g[:, k + 1] - (slope * ts + c0), ddof=2) / max(np.sqrt(np.sum(ts * ts)), 1e-9)
            if abs(slope) > 4 * max(err, 0.02):
                out[k] = slope * (t - g[:, 0].mean()) + c0
    return float(out[0]), float(out[1])


def contact_tol(r: float) -> float:
    """How far (px) a contact frame's Moon fit may be from the radius r the Moon has, or from where it should be."""
    return max(CONTACT_RADIUS_TOL * r, CONTACT_TOL_PX)


def contact_moons(pics: list, times: list[float], r_exp: list[float]) -> list[tuple | None]:
    """The Moon (x, y, radius) in each contact frame's small picture, None where nothing says where it is.

    A free fit first. The diamond ring's glare hides most of the limb, and a very short exposure shows only a part of
    it: such a frame gets a second fit, with the Moon's size known and starting where the frames next to
    it have the Moon, and that place itself when the fit doesn't hold (#1012)."""
    out: list[tuple | None] = []
    for pic, r in zip(pics, r_exp, strict=True):
        g = im.initial_moon(pic)
        if g is not None and not 0.7 * r < g[2] < 1.3 * r:
            g = (g[0], g[1], r)
        mo = im.fit_moon(pic, g) if g is not None else {"ok": False}
        out.append((mo["cx"], mo["cy"], mo["r"]) if mo["ok"] and abs(mo["r"] - r) < contact_tol(r) else None)
    good = [(t, m[0], m[1]) for t, m in zip(times, out, strict=True) if m]
    for k, m in enumerate(out):
        at = None if m else moon_line(good, times[k])
        if at is None:
            continue
        r = r_exp[k]
        mo = im.fit_moon_fixed_radius(pics[k], at, r, search=0.05)
        held = mo["ok"] and math.hypot(mo["cx"] - at[0], mo["cy"] - at[1]) < contact_tol(r)
        out[k] = (mo["cx"], mo["cy"], r) if held else (at[0], at[1], r)
    return out


def contact_picture(row, cal) -> tuple[np.ndarray, int] | None:
    """A contact frame as a small brightness picture (saturated pixels at their brightest) and its reduction,
    None when it can't be read."""
    from .hdr import _f, load_calibrated
    try:
        img, (sat, _o), meta = load_calibrated(row["path"], int(_f(row["iso"], 100)), _f(row["exposure_s"]), cal,
                                               split=True)
    except Exception:  # noqa: BLE001
        return None
    lum = im.luminance(im.superpixel_rgb(img, meta["cfa"]))
    satg = im.mask_to_rgb_grid(sat, False)[:lum.shape[0], :lum.shape[1]]
    lum = np.where(satg, max(float(lum.max()), 1.0), lum)
    f = max(1, int(round(lum.shape[1] / 1000)))
    return im.block_mean(lum, f), f

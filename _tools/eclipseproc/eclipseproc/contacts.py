"""The contact (diamond ring and Baily's beads) frames: where the Moon is in each, and how one is drawn on the
HDR corona.

Used by the HDR stage's contact and diamond-ring pictures (render.py, diamond.py), the timelapse and the real-time
video.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import imaging as im
from . import render as rd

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


def contact_pictures(rows: list, cal, requested: int = 0, rep=None) -> list:
    """contact_picture for each row, in the rows' order: a frame each in a pool of workers when there are two or
    more, as many as the memory plan allows (workers.count's "moon" step; requested: the workers setting), else
    one after another (#1202). Each frame's picture is made on its own, so the pictures are the same either way."""
    rows = list(rows)
    if len(rows) < 2:
        return [contact_picture(r, cal) for r in rows]
    from .workers import count, pool, sensor_pixels
    n = count("moon", sensor_pixels(rows), int(requested or 0), len(rows), rep)
    if n <= 1:
        return [contact_picture(r, cal) for r in rows]
    with pool(max_workers=n) as p:
        return list(p.map(contact_picture, rows, [cal] * len(rows)))


GLARE_ON_MOON = (0.45, 0.9)  # a contact photograph's glare shows on the Moon from this brightness in the picture, fully from the other
GLARE_REACH = (0.03, 0.6)   # ...and only this far from the bead: full to the first, gone at the second (Moon radii)


MOON_SNR = (15.0, 40.0)      # light on the Moon shows when, smoothed, it is this many times its noise: none below the first, all from
                             # the other. (At 5 to 10 times it is real, but the picture's contrast there makes spots of the noise)
PIXEL_SNR = (2.0, 6.0)       # ...and shown pixel by pixel, not smoothed, when it is this many times a single pixel's

KEEP_FALL = (0.15, 1.5)      # where the glare is held back, how it weakens from the bead: 1 / (1 + distance / the first)^the second


GLARE_COVER = 0.5            # the glare is measured at the distances where the photograph is good on this share of what it shows
GLARE_SLOPE = -2.0           # farther out it falls at least this steeply (a power of the distance)
GLARE_NEUTRAL = 2.5          # ...and has lost its colour at this many times the last distance measured


def _glare_fall(extra: np.ndarray, good: np.ndarray, seen: np.ndarray, d: np.ndarray, r_moon: float) -> np.ndarray:
    """The glare at every pixel, from the light a contact photograph has over the corona (extra, where good): its
    median at each distance d from the bead in each colour, smoothed, and a power of the distance beyond the last,
    turning neutral.

    A distance counts only when at least half of what the photograph shows there (seen) is good. Farther out just the
    brightest spots are, which with a small bead are the red chromosphere: their light isn't glare, and carried on over
    the whole corona it turned it pink (#1194)."""
    edges = r_moon * np.geomspace(0.05, 6.0, 33)
    mid, k = np.sqrt(edges[1:] * edges[:-1]), np.digitize(d, edges) - 1
    out = np.zeros_like(extra)
    inside = (k >= 0) & (k < 32)
    n, of = (np.bincount(k[m & inside], minlength=32) for m in (good, seen))
    v = np.array([np.median(extra[good & (k == j)], axis=0) if n[j] >= max(50, GLARE_COVER * of[j]) else (np.nan,) * 3
                  for j in range(32)], np.float64)
    ok = np.isfinite(v).all(1) & (v > 0).all(1)                  # the same distances in every colour, or its hue would jump
    if ok.sum() < 4:
        return out
    x, y = np.log(mid[ok]), np.log(v[ok])
    far = x > x[-1] - math.log(2.5)                             # the slope of the outer part
    slope = min(float(np.polyfit(x[far], y[far].mean(1), 1)[0]), GLARE_SLOPE) if far.sum() >= 3 else GLARE_SLOPE
    q = np.log(np.maximum(d, edges[0]))
    # a smooth curve through them: the red limb and prominences make single distances stand out as rings
    fits = np.stack([np.polyval(np.polyfit(x, y[:, c], 2 if len(x) >= 6 else 1), np.clip(q, x[0], x[-1]))
                     for c in range(3)], axis=-1)
    grey = fits.mean(axis=-1, keepdims=True)
    hue = 1 - rd._smooth01((q - x[-1]) / math.log(GLARE_NEUTRAL))[..., None]
    out[:] = np.exp(grey + (fits - grey) * hue + slope * np.maximum(q - x[-1], 0)[..., None])
    return out


def _light_on_moon(fr: np.ndarray, on: np.ndarray, sig: float) -> tuple[np.ndarray, ...]:
    """The light on the Moon in a contact photograph: smoothed over sig px from where it is dark and clear of its edge
    and the beads (on), the share of that round each pixel, how far it is glare rather than noise (0..1), and how far
    single pixels stand above their noise (0..1). A very short exposure is raised so much to the HDR's brightness that
    its read noise alone is as bright as glare (#1195)."""
    share = cv2.GaussianBlur(on, (0, 0), sig)[..., None]
    smooth = cv2.GaussianBlur(fr * on, (0, 0), sig) / np.maximum(share, 1e-3)
    lum, o = im.luminance(fr), on[..., 0] > 0
    pair = o[:, 1:] & o[:, :-1]
    if pair.sum() < 100:
        return smooth, share, np.ones_like(share), np.ones_like(share)
    noise = max(1.4826 * float(np.median(np.abs(np.diff(lum, axis=1)[pair]))) / math.sqrt(2), 1e-12)
    snr = im.luminance(smooth)[..., None] / noise                    # of a pixel; smoothed, the noise is this much less:
    glare = rd._smooth01((snr * 2 * math.sqrt(math.pi) * sig - MOON_SNR[0]) / (MOON_SNR[1] - MOON_SNR[0]))
    return smooth, share, glare, rd._smooth01((snr - PIXEL_SNR[0]) / (PIXEL_SNR[1] - PIXEL_SNR[0]))


def contact_look(fr, hdr, hv, lw, cov, w, st, moon, tone_r, keep=None) -> np.ndarray:
    """A contact photograph's picture: its beads, its glare and the corona, with no hard edges (#1014).

    The photosphere is not in the HDR, so what is saturated stays white, fading in over the raw levels just below
    clipping. Where the photograph is too faint to show the corona the HDR fills in, plus the glare the photograph
    has round there, so that the two meet without a step. The Moon is black except near a bead, where the glare on
    it is bright in the picture; it fades out with the distance from the bead, or a large ring's would hide the Moon.

    keep: (a, b) in Moon radii, to hold the glare back: it weakens with the distance from the bead (KEEP_FALL), and
    on the corona it fades out from a to none at b. A large ring's glare is brighter than the corona everywhere,
    which is how it was, but it hides the corona, and brighter than white it shows as an even disc."""
    H, W = lw.shape
    white = (rd._smooth01((lw - 0.8) / 0.15) * cov).astype(np.float32)
    fr = fr + white[..., None] * (np.maximum(fr, 50.0 * st["hdr_max"]) - fr)
    mx, my, mr = moon
    yy, xx = np.indices((H, W), dtype=np.float32)
    past = np.clip(np.hypot(xx - mx, yy - my) - mr + 0.5, 0, 1)      # 0 on the Moon, 1 past its edge
    # on the Moon only the photograph counts: the HDR's Moon stood elsewhere, and its corona would show as a crescent.
    # (hdr_filled: also where the HDR's own Moon hid the corona and it was filled in)
    own = np.where(st.get("hdr_filled", hv), w, 1.0)
    w, fill = (1 - (1 - own) * past) * cov, past * (1 - own * cov)       # across the Moon's soft edge the two add up to 1
    dark = ((1 - past) * (1 - np.clip(white * 4, 0, 1)))[..., None]           # the glare on the Moon has no detail, only noise
    inner = np.clip((mr - np.hypot(xx - mx, yy - my) - 4) / 6, 0, 1)[..., None] * dark
    # (neither the bright limb nor the beads are mixed in)
    beads = cv2.dilate((white > 0.01).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    on = ((np.hypot(xx - mx, yy - my) < mr - 2) & ~beads).astype(np.float32)[..., None]
    smooth, share, is_glare, clear = _light_on_moon(fr, on, max(2.5, 0.015 * mr))
    inner = np.maximum(inner * on, (1 - clear) * dark) * rd._smooth01(share / 0.5)     # up to the edge where pixels are noisy
    fr = fr + inner * (smooth - fr)
    fr = fr * (1 - dark * (1 - is_glare) * rd._smooth01(share / 0.1))
    # the glare's fall with the distance from the bead, measured where the photograph is good (a prominence is no
    # glare), and carried on to where it is too faint
    bead = white > 0.5
    if not bead.any():
        bead = np.zeros((H, W), bool)
        bead[np.unravel_index(int(np.argmax(np.where(past > 0, im.luminance(fr), 0))), (H, W))] = True
    by, bx = (float(c.mean()) for c in np.nonzero(bead))
    seen = hv & (cov > 0.99) & (white < 0.01) & (past > 0.99) & (hdr[..., 0] < 1.25 * hdr[..., 1])
    glare = _glare_fall(fr - hdr, seen & (w > 0.5), seen, np.hypot(xx - bx, yy - by), mr)
    if keep is not None:
        dist = np.hypot(xx - bx, yy - by) / mr
        near = np.where(past > 0, 1 - rd._smooth01((dist - keep[0]) / (keep[1] - keep[0])), 1.0)
        near = (near * (1 + dist / KEEP_FALL[0]) ** -KEEP_FALL[1]).astype(np.float32)[..., None]
        under = hdr * (hv * past)[..., None]                 # no corona on the Moon
        fr = under + (fr - under) * np.maximum(near, white[..., None])
        glare = glare * near
    out = w[..., None] * fr + fill[..., None] * (hdr + glare)
    y = rd.apply_natural(np.maximum(out, 0), st["params"], tone_r)
    y *= np.maximum(st["alpha"], white)[..., None]
    # (the brightest glare is one colour, clipped: by its luminance it would darken again towards the bead)
    lum = y.max(axis=-1)
    y = y + 0.3 * ((1 - past) * lum)[..., None] * (1 - y / np.maximum(lum, 1e-6)[..., None])
    far = cv2.GaussianBlur(cv2.distanceTransform((~bead).astype(np.uint8), cv2.DIST_L2, 5), (0, 0), 0.06 * mr)
    lit = rd._smooth01((lum - GLARE_ON_MOON[0]) / (GLARE_ON_MOON[1] - GLARE_ON_MOON[0])) * \
        (1 - rd._smooth01((far / mr - GLARE_REACH[0]) / (GLARE_REACH[1] - GLARE_REACH[0])))
    return y * np.maximum(past, lit)[..., None]

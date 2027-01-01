"""Rendering the HDR corona: looks, Moon treatments, contact images, writers.

Looks
  natural    global asinh tone curve on luminance, colour preserved: smooth
             glow, white corona, pink prominences, like the eye's impression
  enhanced   radial normalisation (NRGF) plus adaptive multi-scale detail in
             log space (in the spirit of Druckmueller's processing) to show
             streamers, loops and fine structure at every distance

Moon
  black       classic black disk at the Moon's mid-totality position
  earthshine  the Moon's Earth-lit surface from the longest exposures, aligned
              on the Moon itself (it moves against the Sun) and composited in
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage

from . import imaging as im
from .imaging import smoothstep as _smooth01
from .workers import count as worker_count
from .workers import pool as worker_pool
from .workers import sensor_pixels


# --------------------------------------------------------------------------- writers

# astrocore's (16-bit TIFF, JPEG, float TIFF; RGB in, written as the files expect)
from astrocore import layout as _layout
from astrocore.render import _bgr, write_float, write_jpeg, write_tiff16  # noqa: E402,F401
from astrocore.stack import in_order, split_frames  # noqa: E402


# --------------------------------------------------------------------------- helpers

def radius_map(shape, center) -> np.ndarray:
    yy, xx = np.indices(shape, dtype=np.float32)
    return np.hypot(xx - center[0], yy - center[1])


def white_balance(rad, valid, center, r_moon) -> np.ndarray:
    """Per-channel gains making the inner corona (1.15-1.5 lunar radii) neutral."""
    r = radius_map(valid.shape, center)
    ring = valid & (r > 1.15 * r_moon) & (r < 1.5 * r_moon)
    if ring.sum() < 1000:
        ring = valid
    med = np.array([np.median(rad[..., c][ring]) for c in range(3)], np.float64)
    med = np.where(med > 0, med, 1.0)
    return (med[1] / med).astype(np.float32)


def nblur(x: np.ndarray, w: np.ndarray, sigma: float) -> np.ndarray:
    """Normalised convolution with OpenCV (fast); x may have channels."""
    if sigma <= 0:
        return x
    den = cv2.GaussianBlur(w.astype(np.float32), (0, 0), sigma)
    if x.ndim == 3:
        num = cv2.GaussianBlur((x * w[..., None]).astype(np.float32), (0, 0), sigma)
        return num / np.maximum(den, 1e-6)[..., None]
    num = cv2.GaussianBlur((x * w).astype(np.float32), (0, 0), sigma)
    return num / np.maximum(den, 1e-6)


_HP_UNIT = None


def _hp_unit() -> float:
    """Median |x - blur(x)| of unit white noise (to turn the residual into a noise level)."""
    global _HP_UNIT
    if _HP_UNIT is None:
        z = np.random.default_rng(0).standard_normal((512, 512)).astype(np.float32)
        _HP_UNIT = float(np.median(np.abs(z - cv2.GaussianBlur(z, (0, 0), 1.0))))
    return _HP_UNIT


def block_snr(lum: np.ndarray, valid: np.ndarray, block: int = 8) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Signal-to-noise, mean brightness and a usable flag per block of block x block pixels.

    The noise is the robust median of the pixel-scale residual (the image minus a 1 px blur), scaled
    to the noise of one pixel, so it is measured from the image itself. A block is usable when more
    than half its pixels are valid and its noise could be measured.
    """
    h, w = lum.shape
    hb, wb = h // block, w // block
    d = np.abs(lum - cv2.GaussianBlur(lum, (0, 0), 1.0)).astype(np.float32)
    d[~valid] = np.nan
    blk = d[:hb * block, :wb * block].reshape(hb, block, wb, block).transpose(0, 2, 1, 3).reshape(hb, wb, -1)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        sig = np.nanmedian(blk, axis=-1) / _hp_unit()
    vb = im.block_mean(valid.astype(np.float32), block)[:hb, :wb]
    lb = im.block_mean(np.where(valid, lum, 0).astype(np.float32), block)[:hb, :wb] / np.maximum(vb, 1e-6)
    ok = (vb > 0.5) & np.isfinite(sig) & (sig > 0)
    snr = np.where(ok, lb / np.where(ok, sig, 1.0), 0.0).astype(np.float32)
    return snr, lb.astype(np.float32), ok


def dynamic_range(lum: np.ndarray, valid: np.ndarray, snr_min: float = 10.0, block: int = 8) -> float:
    """Brightest corona over the faintest corona still well above the noise.

    The top is the 99.9th percentile of the valid pixels. The bottom is the 1st percentile of the
    mean brightness of the 8 x 8 blocks whose signal-to-noise is at least snr_min, so noise around
    zero (behind the Moon's edge, at the image circle) can't set it. 0 when no block qualifies.
    """
    if not valid.any():
        return 0.0
    snr, lb, ok = block_snr(lum, valid, block)
    good = ok & (snr >= snr_min) & (lb > 0)
    if not good.any():
        return 0.0
    top = float(np.percentile(lum[valid], 99.9))
    bottom = float(np.percentile(lb[good], 1))
    return top / bottom if bottom > 0 else 0.0


def _edge_radius(cov: np.ndarray, center, r_moon: float, n_angles: int = 720) -> np.ndarray:
    """Per pixel, how far from the Sun the covered data reaches in that pixel's direction.

    Along each of n_angles rays from the Sun's centre, the edge is where the coverage first stops
    beyond 1.1 lunar radii (gaps inside that are the Moon's). Across directions, the edge takes the
    lowest value within 3 degrees, then is smoothed over 3 degrees, so a ragged or noisy rim can't
    reach in. Returned as a full-size map of radii (pixels).
    """
    h, w = cov.shape
    cx, cy = float(center[0]), float(center[1])
    r_max = float(np.hypot(max(cx, w - cx), max(cy, h - cy))) + 2
    n_r = int(np.ceil(r_max))
    r_px = np.arange(n_r) * (r_max / n_r)
    th = np.arange(n_angles) * (2 * np.pi / n_angles)
    map_x = (cx + np.cos(th)[:, None] * r_px[None, :]).astype(np.float32)
    map_y = (cy + np.sin(th)[:, None] * r_px[None, :]).astype(np.float32)
    # rows: angle, columns: radius (an explicit remap: cv2.warpPolar's output varied from run to run)
    pol = cv2.remap(cov.astype(np.uint8) * 255, map_x, map_y, cv2.INTER_NEAREST,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    gap = (pol < 128) & (r_px >= 1.1 * r_moon)[None, :]
    # the edge is the start of the first gap at least 0.1 lunar radii long: small holes (a
    # saturated spot) don't end a ray
    min_len = max(2, int(round(0.1 * r_moon / (r_max / n_r))))
    run = ndimage.uniform_filter1d(gap.astype(np.float32), min_len, axis=1, origin=-(min_len // 2))
    long_gap = run > 0.999
    first = np.where(long_gap.any(axis=1), long_gap.argmax(axis=1), n_r - 1)
    edge = r_px[first].astype(np.float64)
    k = max(1, int(round(3.0 / 360.0 * n_angles)))
    edge = ndimage.minimum_filter1d(edge, 2 * k + 1, mode="wrap")
    edge = ndimage.gaussian_filter1d(edge, k, mode="wrap")
    yy, xx = np.mgrid[0:h, 0:w]
    ang = (np.arctan2(yy - cy, xx - cx) % (2 * np.pi)) * (n_angles / (2 * np.pi))
    i0 = np.floor(ang).astype(np.int64) % n_angles
    f = (ang - np.floor(ang)).astype(np.float32)
    e = edge.astype(np.float32)
    return (1 - f) * e[i0] + f * e[(i0 + 1) % n_angles]


def quality_map(lum: np.ndarray, valid: np.ndarray, r_moon: float, hs: dict, block: int = 8,
                center=None) -> dict:
    """Signal-to-noise per pixel, and an alpha that fades out where data gets noisy.

    The noise is measured from the image itself (robust median of the
    pixel-scale residual in 8x8 blocks), so it also works on any linear file.
    Near the edge of the image circle only the faint fringe of one or two runs
    is left; there the SNR drops to ~1 and colour noise takes over. Those areas
    fade smoothly to black instead of ending in coloured speckle.
    """
    h, w = lum.shape
    hb, wb = h // block, w // block
    snr, _, ok = block_snr(lum, valid, block)
    lsnr = np.log10(np.clip(snr, 0.1, 1e5)).astype(np.float32)
    lsnr = nblur(lsnr, ok.astype(np.float32), 2.0)
    lo, hi = (math.log10(max(v, 0.1)) for v in hs.get("fade_snr", [6.0, 25.0]))
    q = _smooth01((lsnr - lo) / max(hi - lo, 1e-6)) * ok
    up = lambda a: cv2.resize(a.astype(np.float32), (wb * block, hb * block), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    q_full = np.zeros((h, w), np.float32)
    q_full[:hb * block, :wb * block] = up(q)
    ls_full = np.zeros((h, w), np.float32)
    ls_full[:hb * block, :wb * block] = up(lsnr)
    # soften the hard edge of the data as well (frame border, image circle)
    feather = max(4.0, hs.get("fade_edge", 0.25) * r_moon)
    if center is None:
        dist = cv2.distanceTransform(valid.astype(np.uint8), cv2.DIST_L2, 5)
        alpha = (q_full * _smooth01(dist / feather)).astype(np.float32)
    else:
        # around the Sun: fade in toward the Sun from a smooth edge that follows the data's reach in
        # each direction, so the corona doesn't end in the ragged, noisy rim of the image circle
        edge = _edge_radius(valid & (q_full > 0.5), center, r_moon)
        if hs.get("edge_shape", "data") == "circle":
            # one radius all round: as far as the data reaches in its shortest direction
            e = float(edge.min())
            cap = float(hs.get("edge_circle_radius", 0.0)) * r_moon
            edge = np.full_like(edge, min(e, cap) if cap > 0 else e)
        rr = radius_map(lum.shape, center)
        alpha = (q_full * _smooth01((edge - rr) / feather)).astype(np.float32)
        dist = cv2.distanceTransform(valid.astype(np.uint8), cv2.DIST_L2, 5)
        alpha *= _smooth01(dist / max(4.0, 0.04 * r_moon))        # holes inside the data
    if center is not None:
        # the inner corona is always bright; its steep gradient only looks like
        # noise to the estimate above, so it is never faded
        rr = radius_map(lum.shape, center) / r_moon
        quality = alpha.copy()
        alpha = np.maximum(alpha, 1 - _smooth01((rr - 1.2) / 0.2))
    alpha[~valid] = 0
    if center is None:
        quality = alpha
    quality[~valid] = 0
    # alpha: what the pictures show; quality: the same before the inner corona is forced visible
    return {"alpha": alpha, "quality": quality, "log_snr": ls_full, "snr_blocks": snr}


def chroma(rad_wb: np.ndarray, valid: np.ndarray, log_snr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Per-pixel colour (channel / luminance), smoothed more where the signal is weak.

    The corona is nearly white, so colour can be averaged over a wide area
    where it is noisy; prominences are bright, keep their sharp colour.
    """
    lum = im.luminance(rad_wb)
    w = (valid & (lum > 0)).astype(np.float32) * np.maximum(alpha, 0.02)
    # colour from sums, not averages of ratios (stable in faint pixels)
    fine = nblur(rad_wb, w, 1.2) / np.maximum(nblur(lum, w, 1.2), 1e-12)[..., None]
    coarse = nblur(rad_wb, w, 24.0) / np.maximum(nblur(lum, w, 24.0), 1e-12)[..., None]
    m = _smooth01((log_snr - math.log10(40)) / (math.log10(400) - math.log10(40)))[..., None]
    out = m * fine + (1 - m) * coarse
    return np.clip(out, 0, 4).astype(np.float32)


def crop_box(valid: np.ndarray, margin: float = 0.02) -> tuple[slice, slice]:
    ys, xs = np.nonzero(valid)
    if ys.size == 0:
        return slice(None), slice(None)
    h, w = valid.shape
    my, mx = int(margin * h), int(margin * w)
    return (slice(max(0, ys.min() - my), min(h, ys.max() + my + 1)),
            slice(max(0, xs.min() - mx), min(w, xs.max() + mx + 1)))


def colorize(rad_wb: np.ndarray, y: np.ndarray, saturation: float = 1.0, ratio: np.ndarray | None = None) -> np.ndarray:
    """Apply a tone-mapped luminance y while keeping each pixel's colour."""
    if ratio is None:
        lum = np.maximum(im.luminance(rad_wb), 1e-12)
        ratio = rad_wb / lum[..., None]
    ratio = 1.0 + saturation * (ratio - 1.0)
    out = ratio * y[..., None]
    peak = np.maximum(out.max(axis=-1, keepdims=True), 1.0)    # soft gamut clip: keep hue
    return np.clip(out / peak, 0, 1)


# --------------------------------------------------------------------------- looks

def radial_log_profile(lum, valid, center, r_min, bin_px=2.0):
    """Mean log brightness versus distance from `center` (smoothed), and the bin map."""
    r = radius_map(lum.shape, center)
    use = valid & (r > r_min) & (lum > 0)
    rb = (r / bin_px).astype(np.int32)
    nb = int(rb.max()) + 1
    e = np.log(np.maximum(lum, 1e-12))
    cnt = np.bincount(rb[use], minlength=nb).astype(np.float64)
    s1 = np.bincount(rb[use], weights=e[use], minlength=nb)
    prof = np.where(cnt > 0, s1 / np.maximum(cnt, 1), np.nan)
    good = np.isfinite(prof)
    if good.sum() > 2:                                    # fill gaps (e.g. inside the Moon)
        prof = np.interp(np.arange(nb), np.nonzero(good)[0], prof[good])
    prof = ndimage.uniform_filter1d(np.nan_to_num(prof), 9)
    return prof, rb, r


def natural_params(rad_wb, valid, hs, center=None, r_moon=None, qm: dict | None = None) -> dict:
    """The natural look's tone curve, measured once (so other images can use the same one)."""
    lum = np.maximum(im.luminance(rad_wb), 0)
    good = valid if qm is None else (valid & (qm["alpha"] > 0.5))
    if good.sum() < 1000:
        good = valid
    p: dict = {"beta": 0.0}
    beta = hs.get("natural_radial_compression", 0.0)
    if beta > 0 and center is not None and r_moon:
        # flatten a fraction of the corona's steep radial falloff, so the inner
        # corona keeps its structure instead of burning out to white
        prof, rb, r = radial_log_profile(lum, good, center, 1.0 * r_moon)
        ref = prof[min(int(1.5 * r_moon / 2.0), len(prof) - 1)]
        # compress only across the corona; beyond r_cut the gain stays constant,
        # so the sky is not lifted into a grey haze
        r_cut = hs.get("natural_compression_radius", 2.2) * r_moon
        p.update(beta=beta, prof=prof, ref=float(ref), r_cut=float(r_cut), r_moon=float(r_moon), bin_px=2.0)
        lum = lum * _radial_gain(p, r)
    v = lum[good]
    black = float(np.percentile(v, 0.5))
    if center is not None and r_moon:
        # black point from the sky far from the Sun, not from noisy edge pixels
        rr = radius_map(lum.shape, center)
        sky = good & (rr > hs.get("natural_compression_radius", 2.2) * r_moon * 1.15)
        if sky.sum() > 5000:
            black = float(np.percentile(lum[sky], 5))
    l0 = max(float(np.percentile(v, 25)) - black, 1e-9) * hs["natural_softness"]
    white = float(np.percentile(v, 99.97))
    cap = float(hs.get("natural_white_cap", 0.0))
    if cap > 0 and center is not None and r_moon:
        # the brightest pixels are the chromosphere and prominences, from the shortest runs, whose
        # exposure factors are the least certain: hold the white point to the inner corona's brightness
        rr = radius_map(lum.shape, center)
        ring = good & (rr > 1.05 * r_moon) & (rr < 1.3 * r_moon)
        if ring.sum() > 1000:
            white = min(white, cap * float(np.percentile(lum[ring], 99)))
    lmax = max(white - black, l0 * 10)
    p.update(black=black, l0=l0, lmax=lmax, gamma=float(hs["natural_gamma"]),
             saturation=float(hs["natural_saturation"]))
    return p


def _radial_gain(p: dict, r: np.ndarray) -> np.ndarray:
    """Radial compression gain at distance r (same units the profile was measured in)."""
    prof = p["prof"]
    rb = (r / p["bin_px"]).astype(np.int32)
    rb_c = np.minimum(rb, int(p["r_cut"] / p["bin_px"]))
    gain = np.exp(-p["beta"] * (prof[np.clip(rb_c, 0, len(prof) - 1)] - p["ref"]))
    gain[r < p["r_moon"]] = 1.0
    return gain.astype(np.float32)


def apply_natural(rad_wb, p: dict, r: np.ndarray | None = None, ratio: np.ndarray | None = None) -> np.ndarray:
    """Tone-map with fixed natural-look parameters. r: distance from the Sun's centre
    in the units the parameters were measured in (needed when radial compression is on)."""
    lum = np.maximum(im.luminance(rad_wb), 0)
    if p["beta"] > 0 and r is not None:
        g = _radial_gain(p, r)
        lum = lum * g
        rad_wb = rad_wb * g[..., None]
    x = np.maximum(lum - p["black"], 0)
    y = np.arcsinh(x / p["l0"]) / np.arcsinh(p["lmax"] / p["l0"])
    y = np.clip(y, 0, 1) ** p["gamma"]
    return colorize(rad_wb, y, p["saturation"], ratio)


def look_natural(rad_wb, valid, hs, center=None, r_moon=None, qm: dict | None = None,
                 ratio: np.ndarray | None = None, gain: np.ndarray | None = None) -> np.ndarray:
    """The natural look. gain (from natural_local_contrast) multiplies the brightness after the tone
    curve's black point and range have been measured on the image without it, so the tones match."""
    p = natural_params(rad_wb, valid, hs, center, r_moon, qm)
    r = radius_map(valid.shape, center) if (p["beta"] > 0 and center is not None) else None
    out = apply_natural(rad_wb if gain is None else rad_wb * gain[..., None], p, r, ratio)
    out[~valid] = 0
    if qm is not None:
        out *= qm["alpha"][..., None]
    return out


def _smooth_profile(u_bins, val, cnt, sig_small, sig_large, u_blend):
    """Count-weighted Gaussian smoothing in log radius; narrow near the limb, wide outside."""
    have = cnt > 0
    if have.sum() < 3:
        return np.zeros_like(val)
    du = u_bins[1] - u_bins[0]
    v = np.where(have, val, 0.0)
    out = []
    for sg in (sig_small, sig_large):
        num = ndimage.gaussian_filter1d(v * cnt, sg / du, mode="nearest")
        den = ndimage.gaussian_filter1d(cnt.astype(np.float64), sg / du, mode="nearest")
        sm = np.where(den > 1e-9 * cnt.max(), num / np.maximum(den, 1e-30), np.nan)
        ok = np.isfinite(sm)
        sm = np.interp(u_bins, u_bins[ok], sm[ok])       # flat beyond the data (faded out anyway)
        out.append(sm)
    b = _smooth01(u_bins / max(u_blend, 1e-6))
    return (1 - b) * out[0] + b * out[1]


SECTORS = 72                  # directions round the Sun (5 degrees each) that the fall with distance is followed in
WHOLE = 0.98                  # this share of them with data counts as the whole circle


def _fall_by_steps(e: np.ndarray, ub: np.ndarray, th: np.ndarray, r_moon: float, du: float, nb: int):
    """The corona's fall with distance from steps between neighbouring distances, each step from the directions
    that have data at both, and the share of all directions with data at each distance; per bin of du.

    A mean over whatever directions have data moves when one drops out, though the corona doesn't (#1624).
    e, ub, th: brightness, distance bin and direction (0 to 1 round the Sun) of the pixels."""
    k = max(1, int(np.ceil(2.0 / (r_moon * du))))                      # bins at least 2 px deep on a small Moon
    nc = nb // k + 1
    cell = (ub // k) * SECTORS + np.minimum((th * SECTORS).astype(np.int64), SECTORS - 1)
    n = np.bincount(cell, minlength=nc * SECTORS).reshape(nc, SECTORS)
    v = np.bincount(cell, weights=e, minlength=nc * SECTORS).reshape(nc, SECTORS) / np.maximum(n, 1)
    # a cell that the frame's edge cuts holds only a part of its directions: left out
    edges = np.exp(np.arange(nc + 1) * k * du) * r_moon
    has = n >= np.maximum(0.8 * np.pi * np.diff(edges ** 2) / SECTORS, 3)[:, None]
    both = has[1:] & has[:-1]
    d = np.sort(np.where(both, np.diff(v, axis=0), np.inf), axis=1)
    m = both.sum(axis=1)
    cut = (0.2 * m).astype(int)                                       # the middle 60 %: a prominence doesn't count
    c = np.concatenate([np.zeros((nc - 1, 1)), np.cumsum(np.where(np.isfinite(d), d, 0), axis=1)], axis=1)
    rows = np.arange(nc - 1)
    step = (c[rows, m - cut] - c[rows, cut]) / np.maximum(m - 2 * cut, 1)
    known = m >= 2
    if not known.any():
        return np.zeros(nb), np.zeros(nb)
    step = np.interp(rows, rows[known], step[known])
    at = (np.arange(nb) + 0.5) / k - 0.5                               # each fine bin's place among the wide ones
    fall = np.interp(at, np.arange(nc), np.concatenate([[0.0], np.cumsum(step)]))
    return fall, has.mean(axis=1)[np.arange(nb) // k]


def nrgf_profile(e: np.ndarray, sel: np.ndarray, r: np.ndarray, r_moon: float, center, du: float = 0.004):
    """Robust, smooth radial mean and spread of e (median and IQR per log-radius bin).

    Where the frame's edge cuts the circles round the Sun, the directions that are left change with distance,
    and their median with them: that drew a wide dark band parallel to the limb (#1624). From the last whole
    circle outward the mean is followed in steps instead (_fall_by_steps).
    """
    u = np.log(np.maximum(r, 1e-3) / r_moon)
    ys, xs = np.nonzero(sel)
    step = max(1, int(len(ys) // 3_000_000))
    ys, xs = ys[::step], xs[::step]
    ub = np.floor(u[ys, xs] / du).astype(np.int64)
    ev = e[ys, xs]
    nb = int(max(ub.max(), np.floor(u.max() / du)) + 2) if ub.size else 2
    ub = np.clip(ub, 0, nb - 1)
    order = np.lexsort((ev, ub))
    ub, ev = ub[order], ev[order]
    cnt = np.bincount(ub, minlength=nb)
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    have = cnt >= 20
    def q(f):
        idx = np.clip(start + np.floor(f * (cnt - 1)).astype(np.int64), 0, max(len(ev) - 1, 0))
        return np.where(have, ev[idx] if len(ev) else 0.0, 0.0)
    med = q(0.5)
    iqr = (q(0.75) - q(0.25)) / 1.349
    if have.any():
        ys, xs = np.nonzero(sel)                                      # every pixel: the cells are small
        th = np.arctan2(ys - float(center[1]), xs - float(center[0])) / (2 * np.pi) % 1.0
        fall, share = _fall_by_steps(e[ys, xs], np.clip(np.floor(u[ys, xs] / du).astype(np.int64), 0, nb - 1), th,
                                     r_moon, du, nb)
        whole = np.nonzero(have & (share >= WHOLE))[0]
        last = int(whole[-1]) if whole.size else int(np.argmax(np.where(have, share, -1)))
        near = have & (np.abs(np.arange(nb) - last) * du <= 0.02) & (np.arange(nb) <= last)
        out = np.arange(nb) > last
        med = np.where(out, fall + np.median((med - fall)[near]), med)
    u_bins = (np.arange(nb) + 0.5) * du
    # every distance counts the same: weighted by its pixels, a steep fall shifts toward the side with more of them
    # (and the fall's overall shape is taken off first: at the limb, where the data starts, it would shift too)
    trend = np.polyval(np.polyfit(u_bins[have], med[have], 3), u_bins) if have.sum() > 10 else np.zeros(nb)
    mean = trend + _smooth_profile(u_bins, med - trend, have.astype(np.float64), 0.006, 0.05, 0.3)
    spread = _smooth_profile(u_bins, iqr, np.where(have, cnt, 0).astype(np.float64), 0.01, 0.06, 0.3)
    spread = np.maximum(spread, 0.02)
    # between the bins' middles, not the nearest bin's value: the steps between bins drew rings next to the limb (#1192)
    at = lambda v: np.interp(u.ravel(), u_bins, v).reshape(u.shape).astype(np.float32)       # noqa: E731
    return at(mean), at(spread)


def _extend_into_disk(e: np.ndarray, w: np.ndarray, mean: np.ndarray, r: np.ndarray,
                      r_moon: float) -> tuple[np.ndarray, np.ndarray]:
    """Continue the corona's radial profile into the black disk, for the band-pass blurs only.

    Next to the disk, a blur that ignores the disk averages only the dimmer side of the steep
    radial falloff, so every band-pass came out positive there and drew a bright ring along the
    limb. Inside the disk, e is replaced by the profile extended straight in log radius from its
    slope just outside the limb, with full weight, so the blurs see the falloff continue. The disk
    is masked in the picture afterwards, so what is drawn there doesn't matter.
    """
    disk = r < r_moon
    e = np.where(disk, mean, e).astype(np.float32)          # mean is already continued into the disk
    w = np.where(disk, 1.0, w).astype(np.float32)
    return e, w


def _profile_into_disk(mean: np.ndarray, r: np.ndarray, r_moon: float) -> np.ndarray:
    """The radial profile inside the Moon's disk, continued straight in log radius from its slope just
    outside the limb (nrgf_profile has no data there and would hold it flat)."""
    u = np.log(np.maximum(r, 1e-3) / r_moon)
    inner = (r >= r_moon) & (r < 1.005 * r_moon)
    outer = (r >= 1.03 * r_moon) & (r < 1.035 * r_moon)
    if not inner.any() or not outer.any():
        return mean
    m0, m1 = float(np.median(mean[inner])), float(np.median(mean[outer]))
    u0, u1 = float(np.median(u[inner])), float(np.median(u[outer]))
    slope = (m1 - m0) / max(u1 - u0, 1e-6)
    return np.where(r < r_moon, m0 + slope * (u - u0), mean).astype(np.float32)


def natural_local_contrast(rad_wb: np.ndarray, valid: np.ndarray, center, r_moon: float, hs: dict,
                           qm: dict) -> np.ndarray | None:
    """A brightness gain that brings out the corona's structures (streamers, loops) a little, for the
    natural look; None when hdr.natural_local_contrast is 0.

    Works in log brightness, less the radial profile (so the steep fall with distance isn't taken
    for structure, and the limb gets no halo), smoothed like the enhanced look where it is noisy.
    The structure is what a Gaussian blur of hdr.natural_local_contrast_scale lunar radii takes
    away; the gain is exp(amount x structure), faded out with the quality map's alpha.
    """
    amount = float(hs.get("natural_local_contrast", 0.0))
    if amount <= 0:
        return None
    lum = np.maximum(im.luminance(rad_wb), 0)
    alpha = qm["alpha"]
    good = valid & (alpha > 0.7)
    floor = max(float(np.percentile(lum[good if good.any() else valid], 1)), 1e-9)
    e = np.log(lum + floor).astype(np.float32)
    r = radius_map(lum.shape, center)
    w = (valid & (r > r_moon)).astype(np.float32) * np.maximum(alpha, 0.05)
    mean, _ = nrgf_profile(e, good & (r > r_moon), r, r_moon, center)
    d = denoise_log(e - mean, w, qm["log_snr"], float(hs.get("enhanced_denoise", 0.0)))
    del mean
    sigma = max(2.0, float(hs.get("natural_local_contrast_scale", 0.15)) * r_moon)
    band = (d - nblur(d, w, sigma)) * np.clip(alpha, 0, 1)
    gain = np.exp(np.clip(amount * band, -1.0, 1.0)).astype(np.float32)
    gain[r <= r_moon] = 1.0
    return gain


def reject_dark_specks(rgb: np.ndarray, valid: np.ndarray, log_snr: np.ndarray, k: float = 3.0) -> np.ndarray:
    """Replace pixels far below their 5 x 5 neighbourhood (luminance more than k times the local noise
    under its median: small dark clusters of one to a few pixels) by the median, in every channel.
    The enhanced look's log scale and stretch turn them into black specks."""
    lum = im.luminance(rgb).astype(np.float32)
    med = cv2.medianBlur(lum, 5)
    dark = valid & (lum < med - k * np.maximum(med * 10.0 ** (-log_snr), 1e-12))
    if not dark.any():
        return rgb
    out = rgb.copy()
    for ch in range(rgb.shape[-1]):
        mc = cv2.medianBlur(np.ascontiguousarray(rgb[..., ch], dtype=np.float32), 5)
        out[..., ch] = np.where(dark, mc, rgb[..., ch])
    return out


LIMB_NOISE = 0.05             # noise over signal above which the corona next to the black disk is not drawn
LIMB_NOISE_TIMES = 3.0        # ... and this many times the noise a little further out
LIMB_REACH = 0.012            # how far past the disk's edge that is looked for, in lunar radii (at least 12 px)


def _limb_polar(center, r_moon: float, reach: int) -> tuple[np.ndarray, np.ndarray]:
    """Angles one pixel apart along the black disk's edge, and distances past it (px), for the limb fill."""
    n = max(360, int(round(2 * np.pi * r_moon)))
    return np.arange(n) * (2 * np.pi / n), np.arange(-2, 2 * reach + 1, dtype=np.float64)


def _limb_noise_depth(pol: np.ndarray, d: np.ndarray, reach: int, r_moon: float) -> np.ndarray:
    """For each angle of a corona sampled along the disk's edge (angle x distance x channel), the distance
    past the edge below which there is only noise; the first distance where there is none.

    The noise is the median distance of a pixel from its neighbours along the edge, in the noisiest channel,
    over 2 degrees; the signal is the brightness at reach to 1.6 reach. Where the noise is as high all the
    way out, it isn't the edge's, and nothing is done."""
    n = pol.shape[0]
    win = max(int(round(n / 180)), 41) | 1
    res = np.abs(pol - np.stack([ndimage.median_filter(pol[..., c], size=(9, 1), mode="wrap") for c in range(3)], -1))
    noise = 1.48 * ndimage.median_filter(res.max(axis=-1), size=(win, 1), mode="wrap")
    out = (d >= reach) & (d <= 1.6 * reach)
    signal = ndimage.median_filter(np.median(im.luminance(pol)[:, out], axis=1), size=win, mode="wrap")
    rel = noise / np.maximum(signal, 1e-12)[:, None]
    bad = rel > np.maximum(LIMB_NOISE, LIMB_NOISE_TIMES * np.median(rel[:, out], axis=1))[:, None]
    # no data at all is no better than noise
    bad |= ndimage.median_filter((im.luminance(pol) <= 0).astype(np.uint8), size=(9, 1), mode="wrap") > 0
    near = bad & (d < reach)
    last = np.where(near.any(axis=1), near.shape[1] - 1 - near[:, ::-1].argmax(axis=1), -1)
    depth = np.where(last >= 0, d[np.minimum(last + 2, len(d) - 1)], d[0])
    depth[signal <= 0] = d[0]
    half = max(int(round(n / 720)), 1)                       # half a degree: no gaps, no jagged edge
    depth = ndimage.maximum_filter1d(depth, 2 * half + 1, mode="wrap")
    return ndimage.gaussian_filter1d(depth, half, mode="wrap")


def fill_limb_noise(rgb: np.ndarray, center, r_moon: float) -> tuple[np.ndarray, dict | None]:
    """The corona with the noise next to the black disk replaced, for the looks (#958), and what was done:
    how much of the limb, how deep, and the pixels ("where").

    At right angles to the Moon's motion every run's Moon ends at nearly the same place. In the first few
    pixels past the disk only a few frames have data, and when those are the shortest exposures it is only
    noise, which the looks drew as coloured and black marks. There, each pixel takes the brightness and
    colour of the corona just outside at the same angle, continued inward with that corona's own slope."""
    reach = max(12, int(math.ceil(LIMB_REACH * r_moon)))
    th, d = _limb_polar(center, r_moon, reach)
    cx, cy = float(center[0]), float(center[1])
    mx = (cx + np.cos(th)[:, None] * (r_moon + d)[None, :]).astype(np.float32)
    my = (cy + np.sin(th)[:, None] * (r_moon + d)[None, :]).astype(np.float32)
    pol = cv2.remap(rgb.astype(np.float32), mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    depth = _limb_noise_depth(pol, d, reach, r_moon)
    todo = depth > 0
    if not todo.any():
        return rgb, None
    n, dd = len(th), d[None, :] - depth[:, None]             # distance past the clean corona's start
    band = ((dd >= 0) & (dd < 4)).astype(np.float32)[..., None]
    base = (pol * band).sum(axis=1) / band.sum(axis=1)
    base = np.stack([ndimage.gaussian_filter1d(ndimage.median_filter(base[:, c], size=5, mode="wrap"), 1.5, mode="wrap")
                     for c in range(3)], -1)
    # the slope of the brightness just outside, over a few degrees; never steeper than 2 % a pixel
    far = ((dd >= 8) & (dd < 12)).astype(np.float32)[..., None]
    out = (pol * far).sum(axis=1) / np.maximum(far.sum(axis=1), 1)
    slope = np.log(np.maximum(im.luminance(base), 1e-12) / np.maximum(im.luminance(out), 1e-12)) / 8.0
    slope = np.clip(ndimage.median_filter(slope, size=max(int(round(n / 90)), 5) | 1, mode="wrap"), 0.0, 0.02)
    fill = base[:, None, :] * np.exp(slope[:, None] * np.maximum(1.5 - dd, 0))[..., None]
    # back to pixels: only the ring next to the disk
    top = float(depth.max()) + 1
    y0, y1 = max(int(cy - r_moon - top) - 1, 0), min(int(cy + r_moon + top) + 2, rgb.shape[0])
    x0, x1 = max(int(cx - r_moon - top) - 1, 0), min(int(cx + r_moon + top) + 2, rgb.shape[1])
    yy, xx = np.mgrid[y0:y1, x0:x1]
    dist = np.hypot(xx - cx, yy - cy) - r_moon
    ys, xs = np.nonzero((dist > d[0]) & (dist < top))
    q = dist[ys, xs]
    a = (np.arctan2(yy[ys, xs] - cy, xx[ys, xs] - cx) % (2 * np.pi)) * n / (2 * np.pi)
    use = np.clip(np.interp(a, np.arange(n + 1), np.append(depth, depth[0])) - q + 0.5, 0, 1)
    use[np.interp(a, np.arange(n + 1), np.append(depth, depth[0])) <= 0] = 0
    keep = use > 0
    ys, xs, a, q, use = ys[keep], xs[keep], a[keep], q[keep], use[keep]
    at = np.vstack([(a % n), q - d[0]])
    res = rgb.copy()
    for c in range(3):
        v = ndimage.map_coordinates(fill[..., c], at, order=1, mode="grid-wrap")
        res[ys + y0, xs + x0, c] = (1 - use) * res[ys + y0, xs + x0, c] + use * v
    where = np.zeros(rgb.shape[:2], bool)
    where[ys + y0, xs + x0] = True
    return res, {"limb_deg": round(float(todo.mean()) * 360, 1), "depth_px": round(float(depth.max()), 1), "where": where}


def denoise_log(e: np.ndarray, w: np.ndarray, log_snr: np.ndarray, target: float,
                sigmas=(1.0, 2.0, 4.0, 8.0)) -> np.ndarray:
    """Smooth a log-brightness image only where its noise per pixel is above target.

    The noise of a pixel in log space is 1 / its signal-to-noise. A Gaussian blur of sigma s
    averages about 4 pi s^2 pixels, so it divides white noise by about 2 sqrt(pi) s. Each pixel
    takes the blur (interpolated between the sigmas given) that brings its noise to target, and no
    blur where it is already below. target <= 0 turns this off.
    """
    if target <= 0:
        return e
    need = (10.0 ** (-log_snr)) / target / (2.0 * math.sqrt(math.pi))     # the sigma that would be needed
    need = np.clip(need, 0.0, sigmas[-1]).astype(np.float32)
    if not (need > 0.25).any():
        return e
    out = e.astype(np.float32).copy()
    prev_s, prev = 0.0, e
    for s_ in sigmas:
        cur = nblur(e, w, s_)
        t = np.clip((need - prev_s) / (s_ - prev_s), 0.0, 1.0)
        sel = need > prev_s
        out = np.where(sel, (1 - t) * prev + t * cur, out)
        prev_s, prev = s_, cur
    return out.astype(np.float32)


def look_enhanced(rad_wb, valid, center, r_moon, hs, qm: dict | None = None,
                  ratio: np.ndarray | None = None) -> np.ndarray:
    lum = np.maximum(im.luminance(rad_wb), 0)
    if qm is None:
        qm = quality_map(lum, valid, r_moon, hs, center=center)
    alpha = qm["alpha"]
    good = valid & (alpha > 0.7)
    floor = max(float(np.percentile(lum[good if good.any() else valid], 1)), 1e-9)
    e = np.log(lum + floor).astype(np.float32)
    r = radius_map(lum.shape, center)
    use = valid & (r > 1.0 * r_moon)
    w = use.astype(np.float32) * np.maximum(alpha, 0.05)
    # NRGF divides by the spread at each distance, which in a smooth, faint stretch is mostly noise:
    # it would stretch the noise to the same contrast as structure. Smooth the log image where its
    # noise is above hs["enhanced_denoise"], just enough to bring it down there
    e = denoise_log(e, w, qm["log_snr"], float(hs.get("enhanced_denoise", 0.0)))
    # radial normalisation (NRGF): subtract the typical brightness and divide by
    # its spread at each distance, so faint outer streamers and bright inner
    # loops share one scale (robust, smooth profiles: see nrgf_profile)
    mean, spread = nrgf_profile(e, good & (r > 1.0 * r_moon), r, r_moon, center)
    mean = _profile_into_disk(mean, r, r_moon)
    nrgf = (e - mean) / spread
    e, w = _extend_into_disk(e, w, mean, r, r_moon)
    del mean, spread
    # adaptive multi-scale detail: local-contrast-normalised band-passes of a
    # lightly smoothed image; the contrast floor includes the local noise, so
    # noise is not stretched up to full contrast in faint areas
    es = nblur(e, w, 0.8)
    noise_e = (0.35 * 10.0 ** (-qm["log_snr"])).astype(np.float32)     # log-space noise after the 0.8 px blur
    detail = np.zeros_like(e)
    for sig in hs["enhanced_scales"]:
        bp = es - nblur(es, w, sig)
        loc = np.sqrt(nblur(bp * bp, w, 3 * sig)) + 2.0 * noise_e + 1e-3
        detail += bp / loc
    detail /= max(len(hs["enhanced_scales"]), 1)
    detail *= np.clip(alpha, 0, 1)
    k = hs["enhanced_strength"]
    y_nrgf = 1 / (1 + np.exp(-0.9 * np.clip(nrgf, -30, 30)))
    y_det = 0.5 + 0.12 * k * detail
    nat = look_natural(rad_wb, valid, hs, center, r_moon, qm, ratio).mean(axis=-1)
    y = 0.25 * nat + 0.45 * y_nrgf + 0.30 * y_det
    y = np.clip((y - 0.15) / 0.8, 0, 1)
    out = colorize(rad_wb, y, hs["enhanced_saturation"], ratio)
    out[~valid] = 0
    out *= alpha[..., None]
    return out


# --------------------------------------------------------------------------- Moon

def moon_black(img, center, r) -> np.ndarray:
    """The black disk of radius r: a number, or a map of radii per pixel (disk_radius). 1 px
    anti-aliased edge."""
    d = radius_map(img.shape[:2], center)
    a = np.clip(d - r + 0.5, 0, 1)
    return img * a[..., None]


def disk_radius(cov: np.ndarray, ratio: np.ndarray, center, r_moon: float, r_sun: float, mode: str,
                n_angles: int = 720, red_min: float = 1.25) -> np.ndarray:
    """The black disk's radius in each direction, as a full-size map, for hdr.moon_disk.

    "sun": down to where the stack's good data (cov) stops, going inward from the Moon's edge, but
    not below the solar limb; the contact frames reach under the Moon's edge only on some sides.
    "prominences": the same, but only in the directions of a prominence (red over luminance above
    red_min within 5 % of the lunar radius beyond the Moon's edge, grown by 2 degrees); elsewhere the
    Moon's radius. Across directions the radius is taken as the highest within 1 degree and smoothed
    over 1 degree, so the edge is smooth."""
    h, w = cov.shape
    cx, cy = float(center[0]), float(center[1])
    th = np.arange(n_angles) * (2 * np.pi / n_angles)
    radii = np.arange(int(np.floor(r_sun)) - 1, int(np.ceil(r_moon)) + 1, dtype=np.float32)
    map_x = (cx + np.cos(th)[:, None] * radii[None, :]).astype(np.float32)
    map_y = (cy + np.sin(th)[:, None] * radii[None, :]).astype(np.float32)
    pol = cv2.remap(cov.astype(np.uint8) * 255, map_x, map_y, cv2.INTER_NEAREST,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=0) >= 128
    # going inward from the Moon's edge: the data ends at the first radius it's missing
    rev = pol[:, ::-1]
    missing = ~rev
    first = np.where(missing.any(axis=1), missing.argmax(axis=1), rev.shape[1])
    inner = np.clip(radii[::-1][np.clip(first - 1, 0, rev.shape[1] - 1)], r_sun, r_moon).astype(np.float64)
    inner[first == 0] = r_moon
    if mode == "prominences":
        rr_p = r_moon * np.linspace(1.0, 1.05, 6, dtype=np.float32)
        px = (cx + np.cos(th)[:, None] * rr_p[None, :]).astype(np.float32)
        py = (cy + np.sin(th)[:, None] * rr_p[None, :]).astype(np.float32)
        pr = cv2.remap(np.ascontiguousarray(ratio[..., 0], dtype=np.float32), px, py, cv2.INTER_LINEAR)
        red = (pr > red_min).any(axis=1)
        red = ndimage.maximum_filter1d(red.astype(np.uint8), 2 * int(round(2.0 / 360 * n_angles)) + 1, mode="wrap") > 0
        inner = np.where(red, inner, r_moon)
    k = max(1, int(round(1.0 / 360 * n_angles)))
    inner = ndimage.maximum_filter1d(inner, 2 * k + 1, mode="wrap")
    inner = ndimage.gaussian_filter1d(inner, k, mode="wrap")
    yy, xx = np.mgrid[0:h, 0:w]
    ang = (np.arctan2(yy - cy, xx - cx) % (2 * np.pi)) * (n_angles / (2 * np.pi))
    i0 = np.floor(ang).astype(np.int64) % n_angles
    f = (ang - np.floor(ang)).astype(np.float32)
    e = inner.astype(np.float32)
    return (1 - f) * e[i0] + f * e[(i0 + 1) % n_angles]


def _stack_moon(args) -> dict:
    """Moon-aligned weighted sums of one chunk of frames, cropped around the Moon.

    Each frame is in radiance units (exposure and its run's measured exposure
    factor removed). Its weight tapers to zero as the raw level nears clipping,
    the same rule as the corona stacks; a hard saturation cut drew sharp arcs
    wherever the set of usable frames changed. With a reference image, each
    frame is first scaled to it (haze changes from frame to frame).
    """
    from .hdr import load_calibrated, _smoothstep
    items, cal_dir, full, half, taper, ref = args
    size = 2 * half
    lo, hi = taper
    num = np.zeros((size, size), np.float64)
    den = np.zeros((size, size), np.float64)
    scales = []
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    for it in items:
        img, (sat, outside), meta, lv = load_calibrated(it["path"], it["iso"], it["exp"], cal_dir,
                                                         split=True, level=True)
        rgb = im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"])
        lum = im.luminance(rgb) / it["t_eff"]
        h, w = lum.shape
        good = ~(im.mask_to_rgb_grid(sat, full) | im.mask_to_rgb_grid(outside, full))[:h, :w]
        lvg = im.level_to_rgb_grid(lv, full)[:h, :w]
        m = np.array([[1, 0, it["cx"] - half], [0, 1, it["cy"] - half]], np.float32)
        cl = cv2.warpAffine(lum.astype(np.float32), m, (size, size), flags=flags)
        cv = cv2.warpAffine(good.astype(np.float32), m, (size, size), flags=flags) > 0.999
        lw = cv2.warpAffine(lvg.astype(np.float32), m, (size, size), flags=flags,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=1)
        wt = _smoothstep((hi - lw) / max(hi - lo, 1e-6)) * cv
        sc = 1.0
        if ref is not None:
            sel = (wt > 0.5) & (ref > 0)
            if sel.sum() > 2000:
                sc = float(np.median(cl[sel] / ref[sel]))
                sc = sc if 0.3 < sc < 3 else 1.0
        scales.append(sc)
        num += wt * cl / sc
        den += wt
    return {"num": num, "den": den, "frames": len(items), "scales": scales}


def _earthshine_items(src: dict, run_meta: list) -> list[dict]:
    """The frames of the longest runs whose Moon was fitted, with the Moon's centre on the output
    and each run's corrected exposure."""
    s_, o_ = src["pt_out"]
    items = []
    for rm in run_meta:
        fac = src.get("factors", {}).get(rm["key"], 1.0)
        for row in src["runs"][rm["key"]]:
            mo = src["prepared"][Path(row["path"]).name]["moon"]
            if mo["ok"]:
                items.append({"path": row["path"], "iso": rm["iso"], "exp": rm["exp"], "t_eff": rm["t_eff"] * fac,
                              "cx": s_ * mo["cx"] + o_, "cy": s_ * mo["cy"] + o_})
    return items


def _scattered_light(img, usable, rho, th, xx, yy) -> np.ndarray:
    """Scattered coronal light inside the disk: a smooth radial profile (brighter toward the limb)
    times low-order angular harmonics (brighter toward the bright streamers), fitted by least
    squares on every third pixel. What remains once it is removed is the Earth-lit surface plus
    noise."""
    sel = usable & ((xx.astype(int) % 3) == 0) & ((yy.astype(int) % 3) == 0)
    cols = []
    for p_ in range(5):                                     # radial polynomial, degree 4
        cols.append(rho ** p_)
    for m_ in (1, 2, 3):                                     # angular harmonics x (1, rho, rho^2)
        for q_ in range(3):
            cols.append(np.cos(m_ * th) * rho ** (q_ + 1))
            cols.append(np.sin(m_ * th) * rho ** (q_ + 1))
    a = np.column_stack([c_[sel] for c_ in cols])
    coef, *_ = np.linalg.lstsq(a, img[sel], rcond=None)
    return sum(c_ * k_ for c_, k_ in zip(cols, coef, strict=True))


def earthshine_layer(src: dict, geo: dict, hs: dict, rep=None) -> dict | None:
    """Moon-aligned stack of the longest exposures; returns a 0..1 Moon image + quality."""
    run_meta = sorted(src["run_meta"], key=lambda r: r["t_eff"], reverse=True)[: hs["earthshine_runs"]]
    r = geo["r_moon"]
    half = int(math.ceil(r * 1.05))
    items = _earthshine_items(src, run_meta)
    if len(items) < 3:
        return None
    chunks = split_frames(items)                      # by how many frames, never by the workers: the same sums
    px = sensor_pixels([row for rows in src["runs"].values() for row in rows])
    workers = worker_count("earthshine", px, hs["workers"], len(chunks), rep)
    taper = tuple(hs["saturation_taper"])
    ref = None
    with worker_pool(max_workers=workers) as pool:
        for _pass in range(2):                       # 1: reference; 2: haze-normalised to it
            num, den = np.zeros((2 * half, 2 * half)), np.zeros((2 * half, 2 * half))
            scales = []

            def add(part, num=num, den=den, scales=scales):
                num += part["num"]
                den += part["den"]
                scales.extend(part["scales"])
            in_order(pool, _stack_moon, [(c, src["cal_dir"], src["full"], half, taper, ref) for c in chunks],
                     workers + 2, add)
            ref = np.where(den > 0, num / np.maximum(den, 1e-12), 0).astype(np.float32)
    img = ref
    yy, xx = np.indices(img.shape, dtype=np.float32)
    rr = np.hypot(xx - half, yy - half)
    have = den > 0.3                                  # at least ~a third of a frame's weight
    if (~have & (rr < r)).any():                      # fill holes (saturated in every frame) smoothly
        fill_ = nblur(img, have.astype(np.float32), r / 20)
        img = np.where(have, img, fill_).astype(np.float32)
    disk = rr < 0.97 * r
    # remove the scattered-light halo: a radial profile (it brightens toward
    # the limb) plus a tilted plane (the corona is brighter on one side);
    # surface detail on the scale of maria survives
    # scattered coronal light inside the disk: a smooth radial profile (brighter
    # toward the limb) times low-order angular harmonics (brighter toward the
    # bright streamers). Fitted by least squares and removed; what remains is
    # the Earth-lit surface plus noise.
    model = _scattered_light(img, disk & have, rr / r, np.arctan2(yy - half, xx - half), xx, yy)
    flat = img - model
    # how much surface detail survives: structure on maria scales versus noise
    big = ndimage.gaussian_filter(np.where(disk, flat, 0), r / 25) / np.maximum(
        ndimage.gaussian_filter(disk.astype(np.float32), r / 25), 1e-3)
    fine = flat - ndimage.gaussian_filter(flat, 2)
    noise_big = float(np.std(fine[disk])) / max(r / 25, 1.0)
    detail_snr = float(np.std(big[rr < 0.85 * r]) / max(noise_big, 1e-12))
    v = flat[disk]
    lo, hi = np.percentile(v, [1, 99.5])
    contrast = detail_snr
    lvl_lo, lvl_hi = hs["earthshine_levels"]
    y = lvl_lo + (lvl_hi - lvl_lo) * np.clip((flat - lo) / max(hi - lo, 1e-12), 0, 1)
    # statistics come from the inner 97% (the limb is contaminated by coronal
    # light); the outermost ring is filled from just inside so no dark rim shows
    fill = (rr < 1.01 * r) & ~disk
    if fill.any():
        idx = ndimage.distance_transform_edt(~disk, return_distances=False, return_indices=True)
        y[fill] = y[idx[0][fill], idx[1][fill]]
    y[rr >= 1.01 * r] = 0
    return {"img": y.astype(np.float32), "half": half, "frames": len(items), "snr": contrast,
            "coverage": float(have[disk].mean()) if disk.any() else 0.0,
            "frame_scales": [round(x, 4) for x in scales],
            "raw": img.astype(np.float32), "flattened": np.where(disk, flat, 0).astype(np.float32)}


def earthshine_visible(layer: dict, geo: dict, hs: dict, out: dict, rep) -> bool:
    """Whether the earthshine stack shows the Moon, so that the pictures with it are worth making (#959).

    The stack's own contrast can't say: reflections inside the optics and scattered light have plenty. The
    disc is compared with the Moon's map (moonmap); the result goes into `out` for the report."""
    from . import moonmap
    half, r = layer["half"], float(geo["r_moon"])
    a, b = int(round(half - r)), int(round(half + r))
    m = moonmap.match(layer["raw"][max(a, 0):b, max(a, 0):b], *(geo.get("libration") or (0.0, 0.0)))
    out["moon_match"] = m
    said = f"earthshine from {layer['frames']} frames, detail contrast/noise {layer['snr']:.1f}"
    if m["visible"]:
        rep.info(f"{said}; the Moon's surface matches its map (correlation {m['correlation']:.2f}, next best angle "
                 f"{m['next']:.2f})")
        return True
    why = (f"the Moon's surface doesn't show in them (correlation with its map {m['correlation']:.2f}, "
           f"{m['next']:.2f} at another angle): what is there is reflections in the optics, scattered light or noise")
    if not hs.get("earthshine_check", True):
        rep.warning(f"{said}, but {why}")
        return True
    rep.info(f"{said}, but {why}. The pictures with the earthshine Moon are left out; hdr.earthshine_check false "
             "makes them anyway. The stack itself is in earthshine_stack_float32.tif")
    return False


def moon_earthshine(img, center, r, layer) -> np.ndarray:
    out = moon_black(img, center, r)
    half = layer["half"]
    x0, y0 = int(round(center[0])) - half, int(round(center[1])) - half
    h, w = out.shape[:2]
    ys, xs = slice(max(0, y0), min(h, y0 + 2 * half)), slice(max(0, x0), min(w, x0 + 2 * half))
    sub = layer["img"][ys.start - y0: ys.stop - y0, xs.start - x0: xs.stop - x0]
    d = radius_map(out.shape[:2], center)[ys, xs]
    a = np.clip(r - d - 0.5, 0, 1)                       # inside the disk only
    out[ys, xs] = out[ys, xs] * (1 - a[..., None]) + (sub * a)[..., None]
    return out


# --------------------------------------------------------------------------- contacts

CONTACT_KNEE = 3.0            # the stretch's knee is at least this many times the noise of a pixel
CONTACT_SNR = (1.5, 5.0)      # signal-to-noise around a pixel between which its own detail and colour come in
CONTACT_BLUR = 3.0            # px: the blur of what lies under the noise; it divides the noise by about 11


def local_noise(lum: np.ndarray, block: int = 16) -> np.ndarray:
    """The noise of a pixel across a frame (it grows toward the corners, where the flat lifts it): the robust
    median of the pixel-scale residual in blocks, the median of 5 x 5 blocks (so a limb isn't taken for
    noise), interpolated."""
    h, w = lum.shape
    hb, wb = h // block, w // block
    d = np.abs(lum - cv2.GaussianBlur(lum, (0, 0), 1.0))[:hb * block, :wb * block]
    sig = np.median(d.reshape(hb, block, wb, block).transpose(0, 2, 1, 3).reshape(hb, wb, -1), axis=-1) / _hp_unit()
    sig = ndimage.median_filter(sig, size=5, mode="nearest").astype(np.float32)
    return cv2.resize(sig, (w, h), interpolation=cv2.INTER_LINEAR)


def contact_look(rgb: np.ndarray) -> np.ndarray:
    """One contact frame as a picture: arcsinh stretch, white-balanced linear RGB in.

    The stretch's knee is the brightness of the faint corona (the 70th percentile), but not over a tenth of the
    brightest, nor below
    CONTACT_KNEE times the noise of a pixel: in a very short exposure most of the frame has less light than
    noise, and a knee down there lifted the noise to the middle of the scale (#960). Where the light is
    under the noise it is drawn grey and smoothed; the limb, the beads, the prominences and the inner corona
    are far above it and stay as they are."""
    lum = im.luminance(rgb).astype(np.float32)
    noise = 0.0
    if min(lum.shape) >= 80:                                  # 5 blocks
        sig = local_noise(lum)
        noise = float(np.median(sig))
    if noise > 0:
        sig = np.maximum(sig, 0.5 * noise)
        lo, hi = CONTACT_SNR
        # around the pixel; and the pixel itself when it is far above the noise (a bead, a prominence)
        snr = np.maximum(cv2.GaussianBlur(lum, (0, 0), 8.0) / sig,
                         cv2.GaussianBlur(lum, (0, 0), 1.0) / sig - lo)
        own = _smooth01((snr - lo) / (hi - lo)).astype(np.float32)[..., None]
        faint = np.maximum(cv2.GaussianBlur(lum, (0, 0), CONTACT_BLUR), 0)[..., None]
        rgb = own * rgb + (1 - own) * faint
        del own, faint, snr, sig
    crop = np.maximum(rgb, 0)
    lc = im.luminance(crop)
    top = float(np.percentile(lc, 99.99))
    # the knee at most a tenth of the brightest: a blown-out ring that fills much of the picture is its 70th
    # percentile too, and the stretch then ended at ten times the ring's own brightness and drew it grey (#1070)
    l0 = max(min(float(np.percentile(lc, 70)), top / 10), CONTACT_KNEE * noise, 1e-9)
    lmax = max(top, 10 * l0)
    y = np.clip(np.arcsinh(lc / l0) / np.arcsinh(lmax / l0), 0, 1)
    return colorize(crop, y, 1.0)


def _contact_places(runs: dict, cal, r_out: float, full: bool, requested: int = 0, rep=None) -> dict:
    """The Moon's centre in each contact frame, by path, in output pixels: fitted in the frame, or where the glare
    of the diamond ring defeats that, taken from the frames next to it (contacts.py; #1069). r_out: its radius."""
    from .contacts import contact_moons, contact_pictures
    from .hdr import _f
    rows = sorted((r for rs in runs.values() for r in rs), key=lambda r: _f(r.get("t_rel_s"), 0.0))
    got = [(r, p) for r, p in zip(rows, contact_pictures(rows, cal, requested, rep), strict=True) if p is not None]
    k = 2 if full else 1                                       # output pixels in one of the half-size picture
    moons = contact_moons([p for _r, (p, _f_) in got], [_f(r.get("t_rel_s"), 0.0) for r, _p in got],
                          [r_out / k / f for _r, (_p, f) in got])
    return {r["path"]: ((m[0] + 0.5) * f * k - 0.5, (m[1] + 0.5) * f * k - 0.5)
            for (r, (_p, f)), m in zip(got, moons, strict=True) if m}


def _contact_tile(row: dict, src: dict, wb: np.ndarray, at, r: float) -> np.ndarray:
    """One contact frame as a picture, cut out round its Moon (at; None: round its brightest part, or the frame's
    middle when nothing in it is brighter than the rest)."""
    from .hdr import _f, load_calibrated
    img, (sat, _), meta = load_calibrated(row["path"], int(_f(row["iso"], 100)), _f(row["exposure_s"]),
                                          src["cal_dir"], split=True)
    rgb = (im.demosaic_bilinear(img, meta["cfa"]) if src["full"] else im.superpixel_rgb(img, meta["cfa"])) * wb
    satg = im.mask_to_rgb_grid(sat, src["full"])[:rgb.shape[0], :rgb.shape[1]]
    if satg.any():                                  # clipped highlights: white, not tinted
        rgb[satg] = float(rgb.max())                 # the brightest in the frame, so the stretch ends on them (#1070)
    if at is None:
        lum = im.luminance(rgb)
        bright = lum >= max(float(np.percentile(lum, 99.5)), 1e-12)
        y, x = np.nonzero(bright) if bright.any() else ([(lum.shape[0] - 1) / 2], [(lum.shape[1] - 1) / 2])
        at = float(np.mean(x)), float(np.mean(y))
    half = int(1.8 * r)
    x0, y0 = int(round(at[0])) - half, int(round(at[1])) - half
    ys = slice(max(0, y0), max(0, min(rgb.shape[0], y0 + 2 * half)))
    xs = slice(max(0, x0), max(0, min(rgb.shape[1], x0 + 2 * half)))
    look = contact_look(rgb[ys, xs])
    if look.shape[:2] == (2 * half, 2 * half):
        return look
    tile = np.zeros((2 * half, 2 * half, 3), look.dtype)        # the frame ends inside the tile: black beyond it
    tile[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0] = look
    return tile


def _tile_time(row: dict, clock) -> str:
    """The time written on a contact tile: the camera's, less what its clock was ahead of local time when that is
    known (clock, a timedelta; composite.contact_clock), so that it agrees with the composite and the videos."""
    ts = row.get("timestamp", "")
    try:
        return (dt.datetime.fromisoformat(ts) - (clock or dt.timedelta(0))).strftime("%H:%M:%S")
    except (TypeError, ValueError):
        return ts[11:19]


def render_contacts(src: dict, wb: np.ndarray, hs: dict, out_dir: Path, t_mid: float, rep) -> dict:
    """The contact pictures: each run's frames side by side, and its sharpest alone."""
    from .hdr import _f
    if not src["runs"]:
        return {}
    out_dir.mkdir(parents=True, exist_ok=True)
    r_out = src["r_guess"] * src["s_o"][0]                        # the Moon's radius, output pixels
    places = _contact_places(src["runs"], src["cal_dir"], r_out, src["full"], hs.get("workers", 0), rep)
    outs = {}
    for key, rows in src["runs"].items():
        t = _f(rows[len(rows) // 2].get("t_rel_s"), 0.0)
        label = ("C2" if t < t_mid else "C3") + f"_run{key}_{rows[0]['exposure_s']}s".replace("/", "-")
        tiles, best, best_sharp = [], None, -1.0
        for row in rows:
            tile = _contact_tile(row, src, wb, places.get(row["path"]), r_out)
            sharp = _f(row.get("sharpness"), 0.0)
            if sharp > best_sharp:
                best, best_sharp = tile, sharp
            th8 = (np.clip(cv2.resize(tile, (320, 320), interpolation=cv2.INTER_AREA), 0, 1) * 255).astype(np.uint8)
            cv2.putText(th8, _tile_time(row, src.get("clock")), (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            tiles.append(th8.astype(np.float32) / 255)
        files = []
        if hs["outputs"]["tiff16"]:
            files.append(write_tiff16(out_dir / f"{label}_best.tif", best))
        if hs["outputs"]["jpeg"]:
            files.append(write_jpeg(out_dir / f"{label}_best.jpg", best, hs["jpeg_quality"]))
        cols = min(5, len(tiles))
        strip = np.zeros((math.ceil(len(tiles) / cols) * 320, cols * 320, 3), np.float32)
        for i, tile in enumerate(tiles):
            strip[i // cols * 320:(i // cols + 1) * 320, i % cols * 320:(i % cols + 1) * 320] = tile
        files.append(write_jpeg(out_dir / f"{label}_sequence.jpg", strip, hs["jpeg_quality"]))
        outs[label] = files
        rep.info(f"contact images: {label} ({len(rows)} frames)")
    return outs


# --------------------------------------------------------------------------- all

def _earthshine_outputs(earthshine_src: dict, geo: dict, hs: dict, out: Path, rep, outputs: dict):
    """The earthshine layer, its stacks written and listed in `outputs`; None when too few frames
    carry it, or the Moon's surface doesn't show in it (earthshine_visible)."""
    layer = earthshine_layer(earthshine_src, geo, hs, rep)
    if layer is None:
        rep.warning("earthshine: not enough Moon-fitted long exposures; skipped")
        return None
    outputs["earthshine"] = {"frames": layer["frames"], "contrast_to_noise": layer["snr"],
                             "disk_coverage": layer["coverage"],
                             "stack": write_float(_layout.beside(out, "earthshine_stack_float32.tif", True),
                                                  np.repeat(layer["raw"][..., None], 3, -1)),
                             "flattened": write_float(_layout.beside(out, "earthshine_flattened_float32.tif", True),
                                                      np.repeat(layer["flattened"][..., None], 3, -1))}
    return layer if earthshine_visible(layer, geo, hs, outputs["earthshine"], rep) else None


def _write_looks(looks: dict, hs: dict, layer, moon_c, disk_r: float, r: float, ys, xs, out: Path) -> list:
    """Each look with each Moon (black, or earthshine when there is a layer; black too when there is none
    and no other was asked), cropped and written as 16-bit TIFF and JPEG as asked. Returns the files."""
    files = []
    modes = hs["moon"] if layer is not None or "black" in hs["moon"] else [*hs["moon"], "black"]
    for look, img in looks.items():
        for mode in modes:
            if mode == "earthshine" and layer is None:
                continue
            res = moon_black(img, moon_c, disk_r) if mode == "black" else moon_earthshine(img, moon_c, r, layer)
            base = _layout.beside(out, f"corona_{look}_{'black-moon' if mode == 'black' else 'earthshine'}.tif", True)
            res = res[ys, xs]
            if hs["outputs"]["tiff16"]:
                files.append(write_tiff16(base.with_suffix(".tif"), res))
            if hs["outputs"]["jpeg"]:
                files.append(write_jpeg(base.with_suffix(".jpg"), res, hs["jpeg_quality"]))
    return files


def _fill_limb(rad_wb, valid, qm: dict, moon_c, r: float, outputs: dict, rep):
    """The limb next to the black Moon where there is only noise or no data, drawn from the corona just outside
    (fill_limb_noise; noted in `outputs` and the log). Returns (picture, where it is drawn)."""
    rad_wb, filled = fill_limb_noise(rad_wb, moon_c, r)
    if filled:
        where = filled.pop("where")
        valid = valid | where                              # drawn even where there was no data at all
        qm["alpha"][where] = 1.0
        outputs["limb_fill"] = filled
        rep.info(f"next to the black Moon, {filled['limb_deg']:.0f} deg of the limb had only noise or no data, up to "
                 f"{filled['depth_px']:.0f} px deep: drawn from the corona just outside (the linear file is unchanged)")
    return rad_wb, valid


def _looks(rad_wb, valid, hs: dict, center, r: float, qm: dict, ratio, rep) -> dict:
    """The looks asked for (hdr.looks): natural, enhanced (the gentle one) and streamers."""
    looks = {}
    if "natural" in hs["looks"]:
        looks["natural"] = look_natural(rad_wb, valid, hs, center, r, qm, ratio,
                                        gain=natural_local_contrast(rad_wb, valid, center, r, hs, qm))
        rep.info("rendered natural look")
    if "enhanced" in hs["looks"]:
        looks["enhanced"] = look_enhanced(rad_wb, valid, center, r, hs, qm, ratio)
        rep.info("rendered gentle enhanced look")
    if "streamers" in hs["looks"]:
        from .streamers import look_streamers
        looks["streamers"] = look_streamers(rad_wb, valid, center, r, hs, qm, ratio)
        rep.info("rendered streamers look")
    return looks


def _middle(run_meta: list[dict]) -> float:
    """The time halfway through totality's exposure runs (s): contacts before it are second contact's."""
    ts = [r["t"] for r in run_meta]
    return 0.5 * (min(ts) + max(ts))


def _diamond(rad_wb, valid, qm, looks: dict, center, r: float, crop, norm: float, src: dict, wb, hs: dict,
             t_mid: float, out: Path, rep) -> dict:
    """The finished diamond-ring pictures (diamond.make). One that can't be made is left out: it must not cost
    the corona's own pictures."""
    from . import diamond
    try:
        return diamond.make(rad_wb, valid, qm, looks.get("natural"), center, r, crop, norm, src, wb, hs, t_mid, out, rep)
    except Exception as e:  # noqa: BLE001
        rep.warning(f"the diamond-ring picture was not made ({type(e).__name__}: {e})")
        return {}


def render_all(rad, valid, geo, hs, out: Path, rep, earthshine_src=None, contacts_src=None) -> dict:
    center, r = geo["sun_center"], geo["r_moon"]
    wb = white_balance(rad, valid, center, r)
    rad_wb = rad * wb
    rr = radius_map(valid.shape, center)
    ring = valid & (rr > 1.15 * r) & (rr < 1.5 * r)
    norm = float(np.median(im.luminance(rad_wb)[ring])) if ring.any() else 1.0
    rad_wb /= max(norm, 1e-12)
    outputs: dict = {"white_balance": wb.tolist()}
    qm = quality_map(im.luminance(rad_wb), valid, r, hs, center=center)
    faded = float(((qm["alpha"] < 0.5) & valid).mean() / max(valid.mean(), 1e-9))
    rep.info(f"faded out {faded * 100:.1f}% of the covered area where the signal is too noisy (edges)")
    ys, xs = crop_box(qm["alpha"] > 0.03) if hs["crop"] == "auto" else (slice(None), slice(None))
    outputs["crop"] = [ys.start or 0, ys.stop or valid.shape[0], xs.start or 0, xs.stop or valid.shape[1]]
    moon_c = geo["moon_mid"]

    if hs["outputs"]["float32"]:
        outputs["linear"] = write_float(_layout.beside(out, "corona_linear_float32.tif", True), rad_wb[ys, xs])
    # from here on for the looks only: the linear file keeps the noise next to the black disk, and dark specks
    rad_wb, valid = _fill_limb(rad_wb, valid, qm, moon_c, r, outputs, rep)
    ratio = chroma(rad_wb, valid, qm["log_snr"], qm["alpha"])
    rad_wb = reject_dark_specks(rad_wb, valid, qm["log_snr"])
    looks = _looks(rad_wb, valid, hs, center, r, qm, ratio, rep)
    if hs.get("diamond_ring") and contacts_src and contacts_src["runs"] and earthshine_src:
        outputs["diamond_ring"] = _diamond(rad_wb, valid, qm, looks, center, r, (ys, xs), norm, contacts_src, wb, hs,
                                           _middle(earthshine_src["run_meta"]), out, rep)
    disk_r = r
    mode_disk, r_sun = hs.get("moon_disk", "moon"), geo.get("r_sun")
    if mode_disk in ("sun", "prominences") and r_sun and r_sun < r:
        disk_r = disk_radius(valid & (qm["quality"] > 0.5), ratio, moon_c, r, r_sun, mode_disk)
    del rad_wb, ratio

    layer = None
    if "earthshine" in hs["moon"] and earthshine_src:
        layer = _earthshine_outputs(earthshine_src, geo, hs, out, rep, outputs)
    files = _write_looks(looks, hs, layer, moon_c, disk_r, r, ys, xs, out)
    outputs["images"] = files
    if hs["contacts"] and contacts_src:
        t_mid = _middle(earthshine_src["run_meta"]) if earthshine_src else 0.0
        outputs["contacts"] = render_contacts(contacts_src, wb, hs, _layout.beside(out, "contacts/_.jpg", True).parent, t_mid, rep)
    return outputs


# --------------------------------------------------------------------------- diagnosis

MATCH_BLUE, MATCH_MID, MATCH_RED = (0x2A, 0x78, 0xD6), (0xF0, 0xEF, 0xEC), (0xE3, 0x49, 0x48)
MATCH_NONE, MATCH_BG, MATCH_TEXT = (0x55, 0x55, 0x52), (0x1A, 0x1A, 0x19), (0xE8, 0xE7, 0xE2)
MATCH_LIMITS = (1, 2, 5, 10, 15, 20, 30, 50, 100)     # percent: the scales a picture can have


def matching_scale(gains: dict, cover: dict) -> int:
    """The smallest of MATCH_LIMITS (percent) that holds nearly all of every run's corrections."""
    top = 0.0
    for k, g in gains.items():
        v = g[cover[k]]
        if v.size:
            top = max(top, float(np.percentile(np.abs(np.expm1(v)), 99)) * 100)
    return next((x for x in MATCH_LIMITS if x >= top), MATCH_LIMITS[-1])


def matching_tile(g: np.ndarray, cover: np.ndarray, limit: float) -> np.ndarray:
    """One run's correction in color (RGB, uint8): blue where the run was made brighter, red where dimmer,
    near white where left alone, gray where it has no data."""
    t = np.clip(np.expm1(g.astype(np.float32)) * 100 / limit, -1, 1)[..., None]
    mid = np.array(MATCH_MID, np.float32)
    rgb = np.where(t >= 0, mid + t * (np.array(MATCH_BLUE, np.float32) - mid),
                   mid - t * (np.array(MATCH_RED, np.float32) - mid))
    return np.where(cover[..., None], rgb, np.array(MATCH_NONE, np.float32)).round().astype(np.uint8)


def matching_picture(run_meta: list, gains: dict, counts: dict, path: Path, quality: int = 92) -> str | None:
    """details/hdr/brightness_matching.jpg: the smooth brightness correction each run got in the merge
    (hdr.gain_fields), a tile per run, all on one scale (#893). Haze shows as a gradient across a tile,
    or as a band around the Moon when thin cloud spreads the limb's light; a band along the frame's edge has
    another cause. None without corrections."""
    from PIL import Image, ImageDraw, ImageFont
    runs = [r for r in run_meta if r["key"] in gains]
    if not runs:
        return None
    cover = {r["key"]: counts[r["key"]] > 0.5 * max(float(counts[r["key"]].max()), 1e-9) for r in runs}
    limit = matching_scale({r["key"]: gains[r["key"]] for r in runs}, cover)

    def font(size):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:                                # Pillow older than 10.1
            return ImageFont.load_default()
    h, w = gains[runs[0]["key"]].shape
    z = 480.0 / w                                        # tiles 480 px wide
    tw, th = 480, round(h * z)
    cols = min(4, len(runs))
    rows = -(-len(runs) // cols)
    gap, head, top, foot = 16, 48, 64, 84
    img = Image.new("RGB", (gap + cols * (tw + gap), top + rows * (th + head + gap) + foot), MATCH_BG)
    dr = ImageDraw.Draw(img)
    dr.text((gap, 18), "Brightness correction of each exposure run in the HDR merge", font=font(24), fill=MATCH_TEXT)
    for i, r in enumerate(runs):
        k = r["key"]
        x, y = gap + (i % cols) * (tw + gap), top + (i // cols) * (th + head + gap)
        t = r["exp"]
        exp = f"{t:g} s" if t >= 0.3 else f"1/{1 / t:.0f} s"
        v = np.expm1(gains[k][cover[k]]) * 100
        span = f"{np.percentile(v, 5):+.1f} to {np.percentile(v, 95):+.1f} %" if v.size else "no data"
        dr.text((x, y + 2), f"run {k}, {exp}, ISO {r['iso']}", font=font(18), fill=MATCH_TEXT)
        dr.text((x, y + 24), span, font=font(16), fill=MATCH_TEXT)
        tile = Image.fromarray(matching_tile(gains[k], cover[k], limit))
        img.paste(tile.resize((tw, th), Image.Resampling.BILINEAR), (x, y + head))
    y = img.height - foot + 6
    bw = min(480, img.width - 2 * gap)
    bar = np.log1p(np.linspace(-limit, limit, bw) / 100 * 0.9999)[None].repeat(18, 0)
    img.paste(Image.fromarray(matching_tile(bar, np.ones(bar.shape, bool), limit)), (gap, y))
    for f, text, anchor in ((0, f"-{limit} %, made dimmer", "la"), (0.5, "0", "ma"), (1, f"+{limit} %, made brighter", "ra")):
        dr.text((gap + f * bw, y + 24), text, font=font(16), fill=MATCH_TEXT, anchor=anchor)
    if img.width > bw + 380:
        dr.rectangle((gap + bw + 40, y, gap + bw + 58, y + 18), fill=MATCH_NONE)
        dr.text((gap + bw + 68, y), "no data: Moon, saturated or outside the frame", font=font(16), fill=MATCH_TEXT)
    return write_jpeg(path, np.asarray(img, np.float32) / 255, quality)

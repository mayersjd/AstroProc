"""The streamers look (#1104): a corona picture that brings out detail only where it stands above the noise.

The enhanced look raises every size of detail by the same recipe. Where the photographs recorded nothing at a size, what
it raises is noise. Here:

  1. the logarithm of the corona, less its fall with distance, is split into bands of detail by size;
  2. the noise in each band is worked out from the picture itself. A lens and the air leave no detail a pixel or two wide, so
     what the finest band holds is noise. Noise falls with the size of detail in a known way, which gives the other
     bands'; near the Moon an allowance is added for the small brightness mismatches between exposures (MISMATCH);
  3. each band keeps the part of its variance that is above the noise, place by place (a Wiener filter);
  4. what is left is brought to nearly the same contrast at every distance, so streamers show far out too. The faintest are
     raised less (FALL), and the strongest detail levels off instead of being cut (LIMIT), so nothing turns into black gouges.
"""
from __future__ import annotations

import functools
import math

import cv2
import numpy as np
from scipy import ndimage

from . import imaging as im
from . import render as rd

FINEST = 1.2            # px: the blur of the finest band's lower end
STEP = 1.8              # from one band's blur to the next
COARSEST = 0.065        # the widest blur, over the Moon's radius
NOISE_MARGIN = 5.0      # the expected noise variance is counted this many times over (#1192; the check brackets it)
MISMATCH = 0.018        # brightness mismatch between exposures 1.2 Moon radii out, for detail as large as the Moon's radius ...
MISMATCH_FALL = 0.2     # ... it falls by a factor of e over this many Moon radii, and grows with the size of the detail
GATE = 6.0              # how far round a place its share above the noise is measured, over the band's blur (#1625)
CONTRAST = 0.045        # the contrast each band is brought to next to the Moon, on the picture's 0..1 scale
FALL = 0.2              # further out it falls with the corona's own contrast, to this power (0: the same at every distance)
PLACE = 0.3             # how much a place's own contrast counts beside the one usual at its distance
MAX_GAIN = 38.0         # the most that a band's contrast is raised (a logarithm's unit -> the picture's scale)
LIMIT = 0.15            # detail levels off toward this much, on the picture's scale
SPREAD_FLOOR = 0.01     # a corona that differs by less than this at a distance is smooth: its differences aren't stretched
ARC_DEG = 12.0          # the optics' arcs are averaged over about this many degrees round the middle of the frame
EDGE = 0.35             # Moon radii: detail fades in over this distance from where the data ends


def band_blurs(r_moon: float) -> list[float]:
    """The blurs (px) that bound the bands, finest first; at least three bands on a small Moon."""
    top = max(COARSEST * r_moon, FINEST * STEP ** 3)
    n = max(3, int(round(math.log(top / FINEST) / math.log(STEP))))
    return [FINEST * STEP ** k for k in range(n + 1)]


def _blur(a: np.ndarray, s: float) -> np.ndarray:
    """A Gaussian blur of s px; a wide one on a reduced picture, where it gives the same and costs far less."""
    f = 1 if s < 6 else 4 if s < 20 else 8
    if f == 1 or min(a.shape[:2]) < 16 * f:
        return cv2.GaussianBlur(a, (0, 0), s)
    h, w = a.shape[:2]
    small = cv2.resize(a, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), s / f), (w, h), interpolation=cv2.INTER_LINEAR)


@functools.lru_cache(maxsize=8)
def noise_ladder(blurs: tuple[float, ...], full: bool) -> tuple[float, ...]:
    """The variance that pixel noise has in each band, over its variance in the finest one, measured on drawn noise
    taken through the same steps as a photograph: the colour mosaic filled in (full) and a shift by a fraction of a
    pixel, averaged over several frames."""
    rng, size = np.random.default_rng(1), 1024
    acc = np.zeros((size, size), np.float32)
    for _ in range(6):
        raw = rng.normal(0, 1, (size, size)).astype(np.float32)
        lum = im.luminance(im.demosaic_bilinear(raw, [[0, 1], [3, 2]])) if full else raw
        dx, dy = rng.uniform(-0.5, 0.5, 2)
        acc += cv2.warpAffine(lum, np.float32([[1, 0, dx], [0, 1, dy]]), (size, size), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REFLECT)
    var, prev = [], _blur(acc, blurs[0])
    for s in blurs[1:]:
        nxt = _blur(acc, s)
        var.append(float((prev - nxt)[64:-64, 64:-64].var()))
        prev = nxt
    return tuple(v / var[0] for v in var)


def _local_variance(b: np.ndarray, w: np.ndarray, block: int = 32) -> np.ndarray:
    """The variance of a band round each pixel, from the median of its squares in blocks and then of 5 x 5 blocks: a
    prominence or the limb doesn't raise it."""
    h, wd = b.shape[0] // block * block, b.shape[1] // block * block
    if h < 3 * block or wd < 3 * block:
        return np.full(b.shape, float(np.median(b[w > 0.5] ** 2) / 0.455) if (w > 0.5).any() else 0.0, np.float32)
    cut = lambda a: a[:h, :wd].reshape(h // block, block, wd // block, block).transpose(0, 2, 1, 3).reshape(  # noqa: E731
        h // block, wd // block, -1)
    v = np.ma.median(np.ma.masked_array(cut(b * b), cut(w) < 0.5), axis=-1)
    got = ~np.ma.getmaskarray(v)
    v = np.where(got, v.filled(0), 0).astype(np.float32) / 0.455
    if not got.any():
        return np.zeros(b.shape, np.float32)
    i = ndimage.distance_transform_edt(~got, return_distances=False, return_indices=True)       # blocks with no data: the nearest
    v = ndimage.median_filter(v[tuple(i)], size=5, mode="nearest")
    return cv2.resize(cv2.GaussianBlur(v, (0, 0), 1.0), (b.shape[1], b.shape[0]), interpolation=cv2.INTER_LINEAR)


def _by_distance(v: np.ndarray, sel: np.ndarray, u: np.ndarray) -> np.ndarray:
    """The mean of v at each distance u (Moon radii past the limb), smoothed, laid back on the picture."""
    k = np.clip((u / 0.05).astype(np.int32), 0, 80)
    n = np.bincount(k[sel], minlength=81)
    p = np.bincount(k[sel], v[sel], minlength=81) / np.maximum(n, 1)
    if (n > 0).any():
        p = np.interp(np.arange(81), np.nonzero(n)[0], p[n > 0])
    p = ndimage.gaussian_filter1d(p, 1.5, mode="nearest")
    return np.interp(u.ravel() / 0.05 - 0.5, np.arange(81), p).reshape(u.shape).astype(np.float32)


def optics_arcs(f: np.ndarray, w: np.ndarray, r: np.ndarray, r_moon: float) -> np.ndarray:
    """What the optics leave in the flattened log corona: arcs round the middle of the camera's frame, where the
    flat field fits the lens's darkening imperfectly. They keep their brightness along the arc, over tens of degrees,
    and change across it. The corona's streamers run outward from the Sun, across the arcs, and average out along them.
    Returned to be taken out, from 1.2 Moon radii past the Sun's middle on, in full from 1.6: closer in, the corona's
    own loops can lie along an arc."""
    h, wd = f.shape
    k = max(1, int(round(min(h, wd) / 900)))                       # the arcs are many pixels wide
    small = lambda a: cv2.resize(a.astype(np.float32), (wd // k, h // k), interpolation=cv2.INTER_AREA)  # noqa: E731
    g, q = small(f * w), small(w)
    c = ((wd / k - 1) / 2, (h / k - 1) / 2)
    n_r, n_a = int(math.hypot(*c)) + 1, 720
    flags = cv2.INTER_LINEAR | cv2.WARP_POLAR_LINEAR | cv2.WARP_FILL_OUTLIERS      # (left unset otherwise)
    pg, pq = (cv2.warpPolar(a, (n_r, n_a), c, n_r, flags) for a in (g, q))
    pad = 90
    turn = lambda a, sx, sy: cv2.GaussianBlur(np.concatenate([a[-pad:], a, a[:pad]]), (0, 0), sigmaX=sx, sigmaY=sy)[pad:-pad]  # noqa: E731
    wide = 0.12 * r_moon / k

    def along(deg):
        """The brightness averaged over about deg degrees along the arcs, less its slow change across them."""
        v = turn(pg, 0.8, deg * n_a / 360) / np.maximum(turn(pq, 0.8, deg * n_a / 360), 1e-3)
        return v - turn(v * pq, wide, 0.5) / np.maximum(turn(pq, wide, 0.5), 1e-3)
    whole, here = along(ARC_DEG), along(ARC_DEG / 4)
    # no more than the arc has here: where one ends, its long average would draw it on
    arcs = np.where(whole * here > 0, np.sign(whole) * np.minimum(np.abs(whole), np.abs(here)), 0)
    arcs = np.where(turn(pq, wide, ARC_DEG * n_a / 360) > 0.2, arcs, 0).astype(np.float32)
    back = cv2.warpPolar(arcs, (g.shape[1], g.shape[0]), c, n_r, flags | cv2.WARP_INVERSE_MAP)
    back = cv2.resize(back, (wd, h), interpolation=cv2.INTER_LINEAR)
    return back * rd._smooth01((r / r_moon - 1.2) / 0.4).astype(np.float32)


def detail(e: np.ndarray, w: np.ndarray, good: np.ndarray, r: np.ndarray, r_moon: float, full: bool
           ) -> tuple[np.ndarray, np.ndarray]:
    """(the detail with its contrast evened out, on the picture's 0..1 scale; the flattened log corona without its
    noise). e: the log corona less its fall with distance; w: how far each pixel counts; good: where the corona is
    well recorded."""
    blurs = band_blurs(r_moon)
    ladder = noise_ladder(tuple(blurs), full)
    u = np.maximum(r / r_moon - 1, 0).astype(np.float32)
    near = np.minimum(np.exp(-(u - 0.2) / MISMATCH_FALL), 3.0)
    smooth = lambda s: _blur(e * w, s) / np.maximum(_blur(w, s), 1e-4)       # noqa: E731
    prev, base_noise = smooth(blurs[0]), None
    out, clean = np.zeros_like(e), np.zeros_like(e)
    sel = good & (u > 0.01)
    ring = good & (u > 0.05) & (u < 0.15)                                    # the contrast next to the Moon: what FALL starts from
    for s, k in zip(blurs[1:], ladder, strict=True):
        nxt = smooth(s)
        b, prev = prev - nxt, nxt
        if base_noise is None:
            base_noise = _local_variance(b, w * good)
        noise = NOISE_MARGIN * k * base_noise + (MISMATCH * near * s / r_moon) ** 2
        # over several streamers: a smaller stretch lets the filter open and close in patches
        var = _blur(b * b * w, GATE * s) / np.maximum(_blur(w, GATE * s), 1e-4)
        real = np.maximum(var - noise, 0)
        b *= real / np.maximum(var, 1e-12)
        clean += b
        # evened out by distance, so that a streamer keeps its shape; partly by place, so a prominence doesn't burn out
        amp = np.maximum(np.sqrt(_by_distance(real, sel, u) + PLACE * real), 1e-6)
        inner = float(np.sqrt((1 + PLACE) * real[ring].mean())) if ring.any() else 0.0
        fall = np.minimum(amp / inner, 1.0) ** FALL if inner > 1e-6 else 1.0
        out += b * np.minimum(CONTRAST * fall / amp, MAX_GAIN)
    return LIMIT * np.tanh(out / LIMIT), clean + prev


def look_streamers(rad_wb, valid, center, r_moon, hs, qm: dict | None = None, ratio: np.ndarray | None = None) -> np.ndarray:
    """The streamers look (RGB 0..1); the arguments are look_enhanced's."""
    lum = np.maximum(im.luminance(rad_wb), 0)
    if qm is None:
        qm = rd.quality_map(lum, valid, r_moon, hs, center=center)
    alpha = qm["alpha"]
    good = valid & (alpha > 0.7)
    floor = max(float(np.percentile(lum[good if good.any() else valid], 1)), 1e-9)
    e = np.log(lum + floor).astype(np.float32)
    r = rd.radius_map(lum.shape, center).astype(np.float32)
    w = (valid & (r > r_moon)).astype(np.float32) * np.maximum(alpha, 0.05).astype(np.float32)
    mean, spread = rd.nrgf_profile(e, good & (r > r_moon), r, r_moon, center)
    mean = rd._profile_into_disk(mean, r, r_moon)
    e, w = rd._extend_into_disk(e, w, mean, r, r_moon)
    # (beyond the data the fall with distance is only carried on; nothing real is so far from it)
    e = np.clip(np.nan_to_num(e - mean), -2.0, 2.0)
    e -= optics_arcs(e, w.astype(np.float32), r, r_moon)
    det, clean = detail(e, w.astype(np.float32), good, r, r_moon, hs.get("resolution", "full") == "full")
    # detail fades in from where the data ends: a run that ends there leaves a faint edge
    ends = cv2.distanceTransform((good | (r < 1.1 * r_moon)).astype(np.uint8), cv2.DIST_L2, 5)
    det *= rd._smooth01(ends / (EDGE * r_moon)).astype(np.float32)
    broad = 1 / (1 + np.exp(-0.9 * np.clip(clean / np.hypot(spread, SPREAD_FLOOR), -30, 30)))
    nat = cv2.GaussianBlur(rd.look_natural(rad_wb, valid, hs, center, r_moon, qm, ratio).mean(axis=-1), (0, 0), FINEST)
    strength = float(hs.get("streamers_strength", 1.0))
    y = 0.25 * nat + 0.45 * broad + 0.15 + strength * det * np.clip(alpha, 0, 1)
    out = rd.colorize(rad_wb, np.clip((y - 0.15) / 0.8, 0, 1), hs["enhanced_saturation"], ratio)
    out[~valid] = 0
    return out * alpha[..., None]

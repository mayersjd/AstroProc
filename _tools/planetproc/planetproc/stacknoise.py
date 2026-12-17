"""A noise image for a stack that comes without one (an AutoStakkert or RegiStax stack, a single picture).

planetproc's own stacks come with the difference of two half-stacks (noise_linear.tif), which is what
the finish measures the noise from: how much each spatial frequency may be sharpened before it turns
grainy. A finished stack from another program has no such image, and the stack's own finest frequencies
are a poor stand-in: the alignment's interpolation has already smoothed the noise there, so the finish
sees far less noise than there is and sharpens grain (#312).

The sky around the planet holds the same noise, smoothed the same way, and no planet. So:

- **Its spectrum** (the power per ring of spatial frequency, on the sky less its own smooth background)
  gives the noise's texture, and the sky's channels give how much the colours' noise moves together
  (debayering shares it between neighbouring colours).
- **Its level** on the disc: a brighter disc has more photon noise. The finest differences (a
  Laplacian) on the disc against the same on the sky, by their median absolute deviation (robust to the
  disc's detail), give the ratio of the variances; between the sky's level and the disc's, the variance
  is taken as growing in line with the brightness (photon noise).

White noise is then shaped by that spectrum, correlated across channels as on the sky, and scaled to
that level pixel by pixel. It is one possible noise of the stack, not its actual noise, so it is only
used to measure (never saved as the stack's noise image), and it is made the same way each time (a
fixed seed), so a picture is finished the same way twice.

On simulated captures stacked by planetproc, the noise spectrum on the disc from this image is within
a factor of about 1.1 to 1.2 (median over the rings) of the half-stacks' difference, against 1.5 to 5
for the stack's own floor; the finished pictures come out 2 to 8 times closer to those finished with
the half-stacks' difference (tests/test_stacknoise.py).

None when there is too little sky (a crop tight around the planet): the finish then falls back to the
stack's own floor as before.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore.lucky.imgutil import disc_mask, to_lum
from astrocore.lucky.sharpen import _F_CENTERS, _ring_power

MIN_SKY_PX = 1500          # fewer sky pixels than this: no estimate
BORDER_PX = 4              # the stack's edge is left out (alignment can leave a seam there)
BG_SIGMA = 12.0            # the sky's smooth background: a blur of the sky alone (planet left out)
DISC_MARGIN = 0.15         # the planet is grown by this share of its diameter (plus 6 px) before the sky
MAX_RATIO = 400.0          # the disc's noise variance at most this many times the sky's
SEED = 312


def _mad(x) -> float:
    return float(np.median(np.abs(x - np.median(x))))


def _regions(lum):
    """(planet mask, sky mask, inner disc mask, diameter in px) of a stack's luminance."""
    m = disc_mask(lum, rel=0.12, dilate=0).astype(np.uint8)
    d = 2.0 * float(np.sqrt(m.sum() / np.pi))
    grow = int(round(DISC_MARGIN * d)) + 6
    planet = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1,) * 2))
    sky = planet == 0
    b = BORDER_PX
    sky[:b] = False
    sky[-b:] = False
    sky[:, :b] = False
    sky[:, -b:] = False
    # padding left by the alignment (a constant border) is no sky
    sd = cv2.blur(lum * lum, (5, 5)) - cv2.blur(lum, (5, 5)) ** 2
    sky &= sd > 1e-12
    e = max(3, int(round(0.08 * d)))
    inner = cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1,) * 2)) > 0
    return m > 0, sky, inner, d


def _sky_noise(chans, sky):
    """Each channel's sky less its smooth background (a blur of the sky alone)."""
    skf = sky.astype(np.float32)
    den = np.maximum(cv2.GaussianBlur(skf, (0, 0), BG_SIGMA), 1e-6)
    return np.stack([chans[..., c] - cv2.GaussianBlur(chans[..., c] * skf, (0, 0), BG_SIGMA) / den
                     for c in range(chans.shape[2])], -1)


def _shaped(shape_power, cov, hw, seed):
    """White noise with the sky's spectrum, each channel of unit variance, correlated as `cov` says."""
    h, w = hw
    nc = cov.shape[0]
    rng = np.random.default_rng(seed)
    f = np.hypot(np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :])
    amp = np.sqrt(np.maximum(np.interp(f, _F_CENTERS, shape_power), 0))
    white = rng.standard_normal((h, w, nc))
    out = np.stack([np.real(np.fft.ifft2(np.fft.fft2(white[..., c]) * amp)) for c in range(nc)], -1)
    out /= np.maximum(out.reshape(-1, nc).std(0), 1e-12)
    sd = np.sqrt(np.maximum(np.diag(cov), 1e-30))
    corr = cov / np.outer(sd, sd)
    return out @ np.linalg.cholesky(corr + 1e-9 * np.eye(nc)).T


def _variance(chans, sky, inner, var_sky):
    """The noise variance at each pixel: the sky's, growing with the brightness up to the disc's."""
    h, w, nc = chans.shape
    if inner.sum() < 200:
        return np.broadcast_to(var_sky, (h, w, nc)), None
    lap_k = np.array([[0, -1, 0], [-1, 4, -1], [0, -1, 0]], np.float32) / 4
    out = np.empty((h, w, nc), np.float64)
    ratios = []
    for c in range(nc):
        ch = chans[..., c].astype(np.float32)
        lap = cv2.filter2D(ch, -1, lap_k)
        r = float(np.clip((_mad(lap[inner]) / max(_mad(lap[sky]), 1e-12)) ** 2, 1.0, MAX_RATIO))
        lo, hi = float(np.median(ch[sky])), float(np.median(ch[inner]))
        t = np.clip((ch - lo) / max(hi - lo, 1e-6), 0, None)
        out[..., c] = var_sky[c] * (1.0 + (r - 1.0) * cv2.GaussianBlur(t, (0, 0), 2.0))
        ratios.append(round(r, 2))
    return out, ratios


def estimate(img, seed: int = SEED):
    """(noise image in the stack's units and shape, or None; what was measured) for a stack without
    a noise image."""
    img = np.asarray(img, np.float32)
    chans = img[..., None] if img.ndim == 2 else img
    lum = to_lum(img)
    _, sky, inner, d = _regions(lum)
    n_sky = int(sky.sum())
    if n_sky < MIN_SKY_PX or d < 8:
        return None, {"from": "stack", "reason": f"too little sky around the planet ({n_sky} px)"}
    hp = _sky_noise(chans, sky)
    win = cv2.GaussianBlur(sky.astype(np.float32), (0, 0), 2.0) * sky
    sl = to_lum(hp) if chans.shape[2] == 3 else hp[..., 0]
    shape_power = _ring_power(sl, win) / max(float((win ** 2).sum()), 1.0)
    v = hp[sky].astype(np.float64)
    cov = np.atleast_2d(np.cov(v.T))
    var_sky = np.diag(cov)
    if not np.all(np.isfinite(cov)) or var_sky.min() <= 0:
        return None, {"from": "stack", "reason": "the sky around the planet holds no noise to measure"}
    var, ratios = _variance(chans, sky, inner, var_sky)
    noise = (_shaped(shape_power, cov, lum.shape, seed) * np.sqrt(var)).astype(np.float32)
    info = {"from": "sky", "sky_px": n_sky, "sky_noise": [round(float(x), 6) for x in np.sqrt(var_sky)],
            "disc_to_sky_variance": ratios}
    return (noise[..., 0] if img.ndim == 2 else noise), info

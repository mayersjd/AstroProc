"""Sharpening a stack by its measured blur.

The blur is measured across the target's limb (estimate_psf_sigma: the 10-90 % width of the mean edge
profile, as a Gaussian sigma), or, in a close-up without one, from how fast its detail fades towards the fine
scales (blur_from_detail). The filter multiplies every spatial frequency f (cycles/px) by

    T(f) = (1 + w(f) * s * (2 pi sigma f)^2) * exp(-(f * sigma / c)^2)

(sharpen_transfer, applied with radial_filter): the first factor undoes the blur, the second removes
what is finer than the blur let through. w(f) = SNR / (SNR + k) per ring of the spectrum on the disc
(signal_weight), so a noisy stack is sharpened less. Outside the limb the result is held within the
values the stack has nearby (hold_limb: no bright rim, no dark moat).
"""
from __future__ import annotations

import cv2
import numpy as np

from .imgutil import robust_bg_noise


def estimate_psf_sigma(lum, mask, where=None):
    """Gaussian PSF sigma from the mean edge profile across the planet's limb (10-90% width).
    `where`: only the edge inside this region is measured (the Moon's lit limb,
    not the edge of its dark side)."""
    m = (mask > 0).astype(np.uint8)
    if m.sum() < 50:
        return None
    din = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    dout = cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)
    sd = din - dout  # signed distance, + inside
    sel = np.abs(sd) < 12
    if where is not None:
        sel &= np.asarray(where, bool)
        if sel.sum() < 50:
            return None
    d = sd[sel]
    v = lum[sel]
    bins = np.arange(-12, 12.25, 0.5)
    idx = np.digitize(d, bins)
    prof = np.array([np.median(v[idx == k]) if np.any(idx == k) else np.nan for k in range(1, len(bins))])
    centers = 0.5 * (bins[:-1] + bins[1:])
    good = ~np.isnan(prof)
    if good.sum() < 10:
        return None
    prof, centers = prof[good], centers[good]
    lo = float(np.median(prof[centers < -6])) if np.any(centers < -6) else float(prof.min())
    hi = float(prof[centers > 0].max()) if np.any(centers > 0) else float(prof.max())
    if hi <= lo:
        return None
    p = (prof - lo) / (hi - lo)
    # first crossings scanning outward->inward
    try:
        x10 = float(np.interp(0.1, p[: np.argmax(p) + 1], centers[: np.argmax(p) + 1]))
        x90 = float(np.interp(0.9, p[: np.argmax(p) + 1], centers[: np.argmax(p) + 1]))
    except ValueError:
        return None
    w = x90 - x10
    if not np.isfinite(w) or w <= 0:
        return None
    return w / 2.563


ASSUMED_SIGMA_PX = 1.5          # a close-up's blur when it can't be measured
DETAIL_SIGMA_PX = (1.0, 4.0)    # the blur measured from the detail is held in this range
DETAIL_MIN_F = 0.03             # blur_from_detail: coarser scales (cycles/px) are left out: shading and slow gradients
DETAIL_MIN_SNR = 3.0            # ... and so are finer ones from where the signal's power falls below this many times the noise's
DETAIL_MIN_RINGS = 5            # ... and it takes at least this many rings of the spectrum
DETAIL_SLOPE = (3.0, 0.2)       # ... how the sharp scene's power falls with frequency (f^-3), and how hard the fit is held to it


def blur_from_detail(lum, noise, inner) -> float | None:
    """The blur (Gaussian sigma, px) from the picture's own detail, for a close-up with no limb; None when too little
    of it stands above the noise.

    A scene's power falls smoothly with spatial frequency, about as a power law, f^-b. A blur multiplies it by
    exp(-(2 pi sigma f)^2), which falls faster and faster. So ln(power) = a - b ln f - (2 pi sigma f)^2, fitted by least
    squares to the rings of the spectrum where the signal stands clear of the noise; b is held near DETAIL_SLOPE, since
    with few rings a steep scene and a blurred one look alike. noise: the half-stack difference, as in signal_weight;
    inner: the region that counts (a mask)."""
    m = np.asarray(inner) > 0
    if int(m.sum()) < 1000:
        return None
    lum = np.asarray(lum, np.float32)
    # the region's edge eased out over a third of its depth's border, so that its outline adds no detail of its own
    depth = cv2.distanceTransform(cv2.copyMakeBorder(m.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2,
                                  5)[1:-1, 1:-1]
    ease = max(4.0, 0.12 * float(depth.max()))
    win = np.sin(0.5 * np.pi * np.clip(depth / ease, 0, 1)) ** 2
    p = _ring_power(np.where(m, lum - float(np.median(lum[m])), 0), win)
    n = _ring_power(np.where(m, noise, 0), win) if noise is not None else \
        np.full(len(_F_CENTERS), float(np.median(p[_F_CENTERS > 0.33])))
    clear = (p - n > DETAIL_MIN_SNR * n) & (_F_CENTERS > DETAIL_MIN_F)
    lost = np.nonzero(~clear & (_F_CENTERS > DETAIL_MIN_F))[0]
    if len(lost):
        clear &= _F_CENTERS < _F_CENTERS[lost[0]]
    if int(clear.sum()) < DETAIL_MIN_RINGS:
        return None
    f, y = _F_CENTERS[clear], np.log((p - n)[clear])
    w = np.sqrt(f / f.sum())                                       # a ring has as many samples as its radius is long
    slope, hold = DETAIL_SLOPE
    A = np.vstack([np.c_[np.ones_like(f), -np.log(f), -(2 * np.pi * f) ** 2] * w[:, None], [0, hold, 0]])
    (_a, _b, s2), *_ = np.linalg.lstsq(A, np.r_[y * w, hold * slope], rcond=None)
    return float(np.sqrt(max(s2, 0.0)))


def _limb_blur(lum, fit: dict, edge_lum, exclude, where):
    """The blur measured across the disc's limb (sigma, px; None when its profile can't be measured),
    the distance from the limb (inside positive) and the disc's inside, away from the limb."""
    from ..disks import circle_mask
    m = circle_mask(lum.shape, fit["cx"], fit["cy"], fit["r"])
    if exclude is not None:
        m &= ~exclude
    mask = m.astype(np.uint8)
    edge = edge_lum if edge_lum is not None else lum
    sig = estimate_psf_sigma(edge, mask) if where is None else estimate_psf_sigma(edge, mask, where)
    sd = signed_distance(mask)
    return sig, sd, (sd > max(6.0, 0.03 * fit["r"])).astype(np.uint8)


def _frame_inner(shape) -> np.ndarray:
    """The frame less a border of 6 % of its shorter side (at least 8 px), when there is no limb."""
    h, w = shape
    b = max(8, int(0.06 * min(h, w)))
    inner = np.zeros((h, w), np.uint8)
    inner[b:-b, b:-b] = 1
    return inner


def sharpen_disc(img, noise, fit, strength=1.0, cut=0.5, noise_k=2.0, *, edge_lum=None, exclude=None, where=None,
                 scale=1.0, assumed_px=ASSUMED_SIGMA_PX):
    """A Sun or Moon stack sharpened by its measured blur. fit: disks.fit_limb's (with 60 deg or more
    of the limb the blur is measured across it, else from the picture's detail, held within DETAIL_SIGMA_PX, and
    when that can't be measured it is `assumed_px`; both times `scale`); edge_lum:
    the luminance to measure the edge on (the Sun's with its limb darkening divided out); exclude: a
    mask left out of the disc (the Moon over the Sun); where: only the edge inside this region is
    measured (the Moon's lit limb). Returns (sharpened float32, {"psf_sigma_px", "blur", "weights"}),
    or the stack unchanged and {} when strength is 0."""
    import math
    from .imgutil import to_lum
    rep: dict = {}
    if float(strength) <= 0:
        return img, rep
    img = np.asarray(img, np.float32)
    lum = to_lum(img)
    limb = bool(fit.get("ok") and fit.get("span_deg", 0) >= 60)
    if limb:
        sig, sd, inner = _limb_blur(lum, fit, edge_lum, exclude, where)
        how = "measured at the limb"
    else:
        sig, how, sd = None, "", None
        inner = _frame_inner(lum.shape)
    nl = None if noise is None else to_lum(np.asarray(noise, np.float32))
    if sig is None or not math.isfinite(sig) or sig <= 0.3:
        sig = blur_from_detail(lum, nl, inner)
        why = ("the limb's profile could not be measured" if limb else "no limb in the frame" if not fit.get("ok")
               else f"only {fit.get('span_deg', 0):.0f} degrees of the limb are in the frame, too little to measure it there")
        if sig is not None:
            sig, how = float(np.clip(sig, *(s * scale for s in DETAIL_SIGMA_PX))), f"measured from the detail ({why})"
        else:
            sig, how = assumed_px * scale, f"assumed ({why})"
    sig = float(min(sig, 6.0 * scale))
    weights = signal_weight(lum, nl, inner > 0, k=float(noise_k))
    T = sharpen_transfer(sig, float(strength), float(cut), weights)
    if img.ndim == 3:
        out = np.dstack([radial_filter(img[..., c], T) for c in range(img.shape[2])])
    else:
        out = radial_filter(img, T)
    if sd is not None:
        out = hold_limb(out, img, sd, sig)
    rep.update(psf_sigma_px=round(sig, 3), blur=how, weights=[round(float(x), 3) for x in weights[::3]])
    return out.astype(np.float32), rep


def target_region(lum, rel=0.5):
    """Mask of the target (planet, Sun, Moon) at `rel` of its brightness (the limb is where the light has fallen to half),
    *without* filling holes: the sky between Saturn's rings and globe stays outside. Keeps every part
    at least 5 % the size of the largest (rings that a shadow cuts off)."""
    bg, noise = robust_bg_noise(lum)
    sm = cv2.GaussianBlur(lum, (0, 0), 1.0)
    peak = float(np.percentile(sm, 99.9))
    m = (sm > bg + max(rel * (peak - bg), 4 * noise)).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n > 2:
        areas = stats[1:, cv2.CC_STAT_AREA]
        keep = 1 + np.nonzero(areas >= 0.05 * areas.max())[0]
        m = np.isin(lab, keep).astype(np.uint8)
    return m


def signed_distance(mask):
    m = (mask > 0).astype(np.uint8)
    return (cv2.distanceTransform(m, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)).astype(np.float32)


# ---------------------------------------------------------------------------------------- sharpening
def radial_filter(x, transfer):
    """x with every spatial frequency multiplied by transfer(f), f in cycles/px (reflect-padded FFT)."""
    h, w = x.shape
    pad = int(min(64, max(8, min(h, w) // 4)))
    xp = cv2.copyMakeBorder(x.astype(np.float32), pad, pad, pad, pad, cv2.BORDER_REFLECT)
    hh, ww = xp.shape
    f = np.hypot(np.fft.fftfreq(hh)[:, None], np.fft.rfftfreq(ww)[None, :])
    out = np.fft.irfft2(np.fft.rfft2(xp) * transfer(f), s=(hh, ww))
    return out[pad:pad + h, pad:pad + w].astype(np.float32)


_F_EDGES = np.linspace(0.0, 0.5, 26)
_F_CENTERS = 0.5 * (_F_EDGES[:-1] + _F_EDGES[1:])


def _ring_power(z, win):
    f = np.hypot(np.fft.fftfreq(z.shape[0])[:, None], np.fft.fftfreq(z.shape[1])[None, :])
    ring = np.clip(np.digitize(f, _F_EDGES) - 1, 0, len(_F_CENTERS) - 1).ravel()
    p = np.abs(np.fft.fft2(z * win)) ** 2
    return np.bincount(ring, p.ravel(), minlength=len(_F_CENTERS)) / np.maximum(np.bincount(ring), 1)


def signal_weight(x, noise, inner, k=2.0):
    """How much of the boost each frequency gets: w(f) = SNR / (SNR + k) of x on the disc, per ring of
    the spectrum, never rising again once the signal has sunk into the noise. The noise spectrum comes
    from `noise` (the half-stack difference); without it, from the level x's own spectrum settles at
    beyond a third of the sampling frequency (which misses noise that stacking has already smoothed).
    Returns the weights at _F_CENTERS."""
    win = cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 2.0)
    if win.sum() < 30 or k <= 0:
        return np.ones(len(_F_CENTERS))
    ps = _ring_power(x - float(np.median(x[inner])), win)
    pn = _ring_power(noise, win) if noise is not None else np.full(len(_F_CENTERS),
                                                                   float(np.median(ps[_F_CENTERS > 0.33])))
    snr = np.maximum(ps - pn, 0) / np.maximum(pn, 1e-30)
    return np.minimum.accumulate(snr / (snr + k))


def sharpen_transfer(sigma, strength, cut, weights=None):
    """T(f) of the module text; `weights` (at _F_CENTERS) scale the boost per frequency."""
    def transfer(f):
        w = np.interp(f, _F_CENTERS, weights) if weights is not None else 1.0
        return (1.0 + w * strength * (2.0 * np.pi * sigma * f) ** 2) * np.exp(-(f * sigma / cut) ** 2)
    return transfer


def hold_limb(new, old, sd, sig):
    """Outside the limb the sharpened image is held within the range the stack has within 1.5 sigma:
    the limb's step cannot overshoot into a bright rim or a dark moat. The disc itself is untouched."""
    r = max(1, int(round(1.5 * sig)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    band = np.clip(1.0 - (sd + 0.5 * sig) / sig, 0, 1)        # 1 outside the limb, 0 from half a sigma inside
    if new.ndim == 3:
        band = band[..., None]
        lo = np.dstack([cv2.erode(old[..., c], ker) for c in range(old.shape[2])])
        hi = np.dstack([cv2.dilate(old[..., c], ker) for c in range(old.shape[2])])
    else:
        lo, hi = cv2.erode(old, ker), cv2.dilate(old, ker)
    return band * np.clip(new, lo, hi) + (1 - band) * new


planet_region = target_region       # planetproc's name

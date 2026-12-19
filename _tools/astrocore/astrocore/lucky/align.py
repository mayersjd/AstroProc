"""Sub-pixel registration.

OpenCV's phaseCorrelate is unreliable on a bright disc on black (it locks onto the limb/DC term),
so this uses a mean-removed, partially-whitened cross-correlation with Guizar-Sicairos
upsampled-DFT peak refinement (~0.03 px on synthetic planet discs).

On a close-up of the Sun's or Moon's surface (no limb) the large scales are brightness fixed to the
sensor or the disc (vignetting, limb darkening, an uneven solar filter) more than detail that moves
with the seeing: Registrar(highpass=sigma) correlates the images with the scales above sigma removed,
so the frames lock onto the texture (granulation, sunspots, craters).
"""
from __future__ import annotations

import cv2
import numpy as np

_WIN_CACHE = {}


def _window(h, w):
    k = (h, w)
    if k not in _WIN_CACHE:
        _WIN_CACHE[k] = cv2.createHanningWindow((w, h), cv2.CV_32F)
    return _WIN_CACHE[k]


def _dft_ups(data, ups, n_out, off_r, off_c):
    nr, nc = data.shape
    kc = np.exp((-2j * np.pi / (nc * ups)) *
                (np.fft.ifftshift(np.arange(nc))[:, None] - np.floor(nc / 2)) *
                (np.arange(n_out) - off_c)[None, :])
    kr = np.exp((-2j * np.pi / (nr * ups)) *
                (np.arange(n_out)[:, None] - off_r) *
                (np.fft.ifftshift(np.arange(nr))[None, :] - np.floor(nr / 2)))
    return kr @ data @ kc


def highpass(img, sigma):
    """The image with its scales above sigma (px) removed: minus its Gaussian blur."""
    img = np.asarray(img, np.float32)
    return img - cv2.GaussianBlur(img, (0, 0), float(sigma), borderType=cv2.BORDER_REFLECT)


_highpass = highpass       # (Registrar's argument of the same name hides it)


class Registrar:
    """Registers images against a fixed reference (FFT of the reference is cached). highpass: a
    sigma (px) both are high-passed with first (surface detail; None: the images as they are)."""

    def __init__(self, ref, whiten=0.6, ups=20, highpass=None):
        self.shape = ref.shape
        self.win = _window(*ref.shape)
        self.hp = highpass
        if highpass:
            ref = _highpass(ref, highpass)
        a = (ref - ref.mean()) * self.win
        self.F = np.fft.fft2(a)
        self.p = whiten
        self.ups = ups

    def shift(self, img):
        """(dx, dy, quality) such that img(x) ~= ref(x - d)."""
        if self.hp:
            img = _highpass(img, self.hp)
        b = (img - img.mean()) * self.win
        X = self.F * np.conj(np.fft.fft2(b))
        X /= (np.abs(X) ** self.p + 1e-12)
        cc = np.abs(np.fft.ifft2(X))
        r0, c0 = np.unravel_index(int(np.argmax(cc)), cc.shape)
        nr, nc = cc.shape
        sr = r0 - nr if r0 > nr // 2 else r0
        sc = c0 - nc if c0 > nc // 2 else c0
        ups = self.ups
        n_out = int(np.ceil(ups * 1.5))
        mid = np.trunc(n_out / 2)
        sr0, sc0 = np.round(sr * ups) / ups, np.round(sc * ups) / ups
        cc2 = np.abs(_dft_ups(np.conj(X), ups, n_out, mid - sr0 * ups, mid - sc0 * ups))
        rr, cc_ = np.unravel_index(int(np.argmax(cc2)), cc2.shape)
        sr = sr0 + (rr - mid) / ups
        sc = sc0 + (cc_ - mid) / ups
        peak = cc.max()
        quality = float(peak / (np.median(cc) + 1e-12))
        return -float(sc), -float(sr), quality


def translate(img, dx, dy, interp=cv2.INTER_LINEAR, border=cv2.BORDER_REPLICATE):
    """Move img by (-dx, -dy) so it registers onto the reference used to measure (dx, dy)."""
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    return cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=interp, borderMode=border)


def register(ref, img, refine=1, highpass=None):
    """Shift of img relative to ref with optional iterative refinement."""
    reg = Registrar(ref, highpass=highpass)
    dx, dy, q = reg.shift(img)
    for _ in range(refine):
        ddx, ddy, q = reg.shift(translate(img, dx, dy))
        dx += ddx
        dy += ddy
    return dx, dy, q


def _centroid(ch, box):
    y0, y1, x0, x1 = box
    a = ch[y0:y1, x0:x1]
    pk = float(np.percentile(a, 99.9))
    if pk <= 0:
        return None
    w = np.clip(a / pk - 0.5, 0, None)          # the disc above half its own brightness
    if w.sum() <= 0:
        return None
    ys, xs = np.mgrid[y0:y1, x0:x1]
    return float((xs * w).sum() / w.sum()), float((ys * w).sum() / w.sum())


def _circle(P):
    """Centre (x, y) and radius of the circle through points P (n x 2), by least squares (Kasa)."""
    A = np.c_[2 * P[:, 0], 2 * P[:, 1], np.ones(len(P))]
    sol = np.linalg.lstsq(A, (P ** 2).sum(axis=1), rcond=None)[0]
    return sol[0], sol[1], float(np.sqrt(max(sol[2] + sol[0] ** 2 + sol[1] ** 2, 0.0)))


OUTLINE_RAYS = 180


def outline_centre(ch, box):
    """The disc's centre from its outline: on each ray from the disc's middle, the point where the
    edge falls most steeply, and a circle fitted to those points (outliers, such as a terminator's or
    a ring's, left out). Unlike a centroid it doesn't follow the brightness inside the disc, so a
    colour that changes across the disc (a phase, limb darkening that differs by colour, an uneven
    flat) doesn't move it. None when the disc has too little edge."""
    y0, y1, x0, x1 = box
    a = cv2.GaussianBlur(np.asarray(ch[y0:y1, x0:x1], np.float32), (0, 0), 1.0)
    pk = float(np.percentile(a, 99.9))
    m = a > 0.5 * pk
    if pk <= 0 or m.sum() < 20:
        return None
    ys, xs = np.nonzero(m)
    cx, cy, r0 = float(xs.mean()), float(ys.mean()), float(np.sqrt(m.sum() / np.pi))
    t = r0 * np.linspace(0.7, 1.3, 121)
    th = np.linspace(0.0, 2 * np.pi, OUTLINE_RAYS, endpoint=False)
    mx = (cx + np.cos(th)[:, None] * t[None, :]).astype(np.float32)
    my = (cy + np.sin(th)[:, None] * t[None, :]).astype(np.float32)
    prof = cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    g = -np.gradient(prof, axis=1)
    j = np.argmax(g[:, 2:-2], axis=1) + 2
    k = np.arange(OUTLINE_RAYS)
    gm, g0, g1 = g[k, j - 1], g[k, j], g[k, j + 1]
    ok = g0 > 0.25 * float(np.median(g0))          # a ray that crosses a real edge
    den = gm - 2 * g0 + g1
    f = np.where(den < 0, 0.5 * (gm - g1) / np.where(den < 0, den, -1.0), 0.0)
    r = t[j] + np.clip(f, -0.5, 0.5) * (t[1] - t[0])
    P = np.c_[cx + np.cos(th) * r, cy + np.sin(th) * r][ok]
    if len(P) < OUTLINE_RAYS // 3:
        return None
    keep = np.ones(len(P), bool)
    for _ in range(3):
        ccx, ccy, rr = _circle(P[keep])
        res = np.hypot(P[:, 0] - ccx, P[:, 1] - ccy) - rr
        mid = np.median(res[keep])
        mad = np.median(np.abs(res[keep] - mid)) + 1e-6
        keep = np.abs(res - mid) < 4 * 1.4826 * mad
        if keep.sum() < OUTLINE_RAYS // 4:
            return None
    ccx, ccy, _ = _circle(P[keep])
    return float(ccx + x0), float(ccy + y0)


def _disc_box(xs, ys, ext: int, shape) -> tuple[int, int, int, int]:
    """(y0, y1, x0, x1): the disc's pixels with a margin of about a third of its size, inside the frame."""
    pad = int(0.35 * ext) + 8
    h, w = shape
    return max(0, ys.min() - pad), min(h, ys.max() + pad + 1), max(0, xs.min() - pad), min(w, xs.max() + pad + 1)


def _disc_centres(ref, ch, box) -> tuple:
    """(the reference's centre, the channel's, "outline"), from their disc outlines; their centroids
    ("centroid") when an outline can't be found."""
    cr, cc = outline_centre(ref, box), outline_centre(ch, box)
    if cr is None or cc is None:
        return _centroid(ref, box), _centroid(ch, box), "centroid"
    return cr, cc, "outline"


def rgb_shift(ref, ch, mask):
    """Shift of one colour channel against the reference (green): phase correlation on the planet's
    own box, checked against the channels' disc outlines (outline_centre; their centroids when an
    outline can't be found). A small disc in a large, smooth frame (an AutoStakkert stack, a drizzled
    Mars, a phone's smooth disc) can fool the correlation by several pixels, in the same direction for
    red and blue, which is not dispersion; then the outlines are used. Returns
    (dx, dy, "registered" | "outline" | "centroid") or (None, None, reason)."""
    ys, xs = np.nonzero(mask)
    if len(xs) < 20:
        return None, None, "no disc"
    ext = max(np.ptp(xs), np.ptp(ys)) + 1
    box = _disc_box(xs, ys, ext, ref.shape)
    y0, y1, x0, x1 = box
    dx, dy, q = Registrar(ref[y0:y1, x0:x1]).shift(ch[y0:y1, x0:x1])
    cr, cc, how = _disc_centres(ref, ch, box)
    return _checked_shift(dx, dy, q, cr, cc, how, ext)


def _checked_shift(dx: float, dy: float, q: float, cr, cc, how: str, ext: int) -> tuple:
    """The correlation's shift (dx, dy; quality q) checked against the discs' centres (cr, cc, found by
    `how`): the centres' shift when the correlation is weak or disagrees with them; None, None and why
    when the shift is too large or unreliable."""
    limit = max(8.0, 0.08 * ext)
    if cr is not None and cc is not None:
        cdx, cdy = cc[0] - cr[0], cc[1] - cr[1]
        if q <= 3 or np.hypot(dx - cdx, dy - cdy) > (max(0.25, 0.003 * ext) if how == "outline" else max(1.0, 0.015 * ext)):
            if abs(cdx) < limit and abs(cdy) < limit:
                return cdx, cdy, how
            return None, None, "too large"
    if abs(dx) < limit and abs(dy) < limit and q > 3:
        return dx, dy, "registered"
    return None, None, "unreliable"

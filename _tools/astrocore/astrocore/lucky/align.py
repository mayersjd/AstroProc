"""Sub-pixel registration.

OpenCV's phaseCorrelate is unreliable on a bright disc on black (it locks onto the limb/DC term),
so this uses a mean-removed, partially-whitened cross-correlation with Guizar-Sicairos
upsampled-DFT peak refinement (~0.03 px on synthetic planet discs).

On a close-up of the Sun's or Moon's surface (no limb) the large scales are brightness fixed to the
sensor or the disc (vignetting, limb darkening, an uneven solar filter) more than detail that moves
with the seeing: Registrar(highpass=sigma) correlates the images with the scales above sigma removed,
so the frames lock onto the texture (granulation, sunspots, craters).

A frame's finest scales are mostly noise. Matched to a reference that is noisy too, they pull each frame
to where its noise looks like the reference's, the same way in every frame: that part of the noise doesn't
average out. Registrar(weight=signal_weight(frames)) counts each scale by how far the signal stands above
one frame's noise there, so scales that hold only noise have no say in the shift.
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


RING = 0.02                # cycles/px: the width of signal_weight's rings of spatial frequency
RINGS = 36                 # ...from 0 to past the corner of the spectrum (0.71)


def _ring_mean(power):
    """The mean of a power spectrum (numpy's FFT order) in each ring of spatial frequency."""
    h, w = power.shape
    f = np.hypot(np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :])
    ring = np.minimum((f / RING).astype(int), RINGS - 1).ravel()
    return np.bincount(ring, power.ravel(), RINGS) / np.maximum(np.bincount(ring, minlength=RINGS), 1)


def signal_weight(frames, where=None) -> np.ndarray | None:
    """How much each ring of spatial frequency (RING cycles/px wide) of one frame is signal: S / (S + N),
    from 1 to 0, for Registrar(weight=). `frames`: a few luminance frames already registered on each other;
    N is the power of their differences from their mean (noise, and the seeing's own changes), S what is
    left of their power. `where`: a mask of the target. None with fewer than 3 frames, or no signal."""
    a = np.asarray(frames, np.float32)
    n = len(a)
    if n < 3:
        return None
    win = np.ones(a.shape[1:], np.float32) if where is None else (np.asarray(where) > 0).astype(np.float32)
    win = cv2.GaussianBlur(win, (0, 0), 3.0) * _window(*a.shape[1:])
    total = max(float(win.sum()), 1e-12)

    def power(x):
        return _ring_mean(np.abs(np.fft.fft2((x - float((x * win).sum()) / total) * win)) ** 2)
    mean = a.mean(axis=0)
    noise = np.mean([power(x - mean) for x in a], axis=0) * n / (n - 1)
    both = np.mean([power(x) for x in a], axis=0)
    w = np.clip(1.0 - noise / np.maximum(both, 1e-30), 0.0, 1.0)
    w = np.convolve(np.pad(w, 1, mode="edge"), (0.25, 0.5, 0.25), "valid")
    top = int(np.argmax(w))                # signal falls towards the finest scales: a later rise is chance
    w[top:] = np.minimum.accumulate(w[top:])
    return w if w.max() > 0.1 else None


class Registrar:
    """Registers images against a fixed reference (FFT of the reference is cached). highpass: a
    sigma (px) both are high-passed with first (surface detail; None: the images as they are). weight:
    signal_weight's, for noisy frames; both images are filtered by it (None: every scale counts)."""

    def __init__(self, ref, whiten=0.6, ups=20, highpass=None, weight=None):
        self.shape = ref.shape
        self.win = _window(*ref.shape)
        self.hp = highpass
        if highpass:
            ref = _highpass(ref, highpass)
        a = (ref - ref.mean()) * self.win
        self.F = np.fft.fft2(a)
        self.p = whiten
        self.ups = ups
        self.w = None
        if weight is not None:
            f = np.hypot(np.fft.fftfreq(ref.shape[0])[:, None], np.fft.fftfreq(ref.shape[1])[None, :])
            self.w = np.interp(f, (np.arange(RINGS) + 0.5) * RING, np.asarray(weight)) ** 2

    def shift(self, img):
        """(dx, dy, quality) such that img(x) ~= ref(x - d)."""
        if self.hp:
            img = _highpass(img, self.hp)
        b = (img - img.mean()) * self.win
        X = self.F * np.conj(np.fft.fft2(b))
        X /= (np.abs(X) ** self.p + 1e-12)
        if self.w is not None:
            X *= self.w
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


OUTLINE_RAYS = 180


def _ray_edges(img, cx, cy, rays, t, near=None, width=None):
    """The edge on each ray from (cx, cy): the middle of the brightness's steepest fall (the centroid of the
    fall above half its steepest), and how steep it is. `near`: where to look on each ray (px from the
    centre), within `width`; without it, the steepest fall anywhere on the ray's samples `t`."""
    mx = (cx + rays[0][:, None] * t[None, :]).astype(np.float32)
    my = (cy + rays[1][:, None] * t[None, :]).astype(np.float32)
    g = -np.gradient(cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), axis=1)
    g[:, [0, 1, -2, -1]] = 0.0
    if near is not None:
        g = np.where(np.abs(t[None, :] - near[:, None]) <= width, g, 0.0)
    j = np.argmax(g, axis=1)
    top = g[np.arange(len(g)), j]
    w = np.clip(g - 0.5 * top[:, None], 0.0, None)
    if near is None:
        w *= np.abs(t[None, :] - t[j][:, None]) <= width
    return (w * t).sum(axis=1) / np.maximum(w.sum(axis=1), 1e-20), top


def _robust_fit(A, d, ok):
    """d = A x by least squares with outliers weighted down (Huber) and far ones left out."""
    w = ok.astype(np.float64)
    x = np.zeros(A.shape[1])
    for _ in range(12):
        x = np.linalg.lstsq(A * w[:, None], d * w, rcond=None)[0]
        r = np.abs(d - A @ x)
        s = 1.4826 * float(np.median(r[ok])) + 0.02
        w = ok * np.sqrt(np.minimum(1.0, 1.5 * s / np.maximum(r, 1e-9))) * (r < 5 * s)
    return x


def outline_shift(ref, ch, box):
    """How far the disc's outline in `ch` lies from the one in `ref`: (dx, dy), or None when the disc has
    too little edge. On each ray from the disc's middle the two edges are compared at the same place, so
    what they share (a flattened disc, rings, a belt that reaches the limb) cancels, and what is the same
    all round (limb darkening or a blur that differs by colour) is fitted apart from the shift. Unlike
    their centroids it doesn't follow the brightness inside the disc (a phase, a colour that changes across
    it). A circle fitted to each outline can be pixels off on a flattened planet: which points it leaves out
    differs from colour to colour."""
    y0, y1, x0, x1 = box
    a = np.asarray(ref[y0:y1, x0:x1], np.float32)
    m = cv2.GaussianBlur(a, (0, 0), 1.0)
    pk = float(np.percentile(m, 99.9))
    ys, xs = np.nonzero(m > 0.5 * pk)
    if pk <= 0 or len(xs) < 20:
        return None
    cx, cy, r0 = float(xs.mean()), float(ys.mean()), float(np.sqrt(len(xs) / np.pi))
    blur = float(np.clip(0.05 * r0, 1.0, 2.0))
    a, b = (cv2.GaussianBlur(np.asarray(c[y0:y1, x0:x1], np.float32), (0, 0), blur) for c in (ref, ch))
    th = np.linspace(0.0, 2 * np.pi, OUTLINE_RAYS, endpoint=False)
    rays = np.cos(th), np.sin(th)
    t = np.arange(0.5 * r0, 1.6 * r0, min(0.25, r0 / 100.0))
    width = float(np.clip(0.2 * r0, 3.0, 20.0))
    edge, _ = _ray_edges(a, cx, cy, rays, t, width=width)
    # a ray whose steepest fall is a belt's or a spot's edge stands out from its neighbours
    around = np.median(np.stack([np.roll(edge, k) for k in range(-7, 8)]), axis=0)
    edge = np.where(np.abs(edge - around) > 0.5 * width, around, edge)
    e_ref, s_ref = _ray_edges(a, cx, cy, rays, t, edge, width)
    A = np.stack([rays[0], rays[1], np.ones_like(th)], axis=1)
    x = np.zeros(3)
    for _ in range(4):                      # the window follows the channel's edge, so it cuts both alike
        e_ch, s_ch = _ray_edges(b, cx, cy, rays, t, edge + A @ x, width)
        ok = (s_ref > 0.25 * np.median(s_ref)) & (s_ch > 0.25 * np.median(s_ch))
        if ok.sum() < OUTLINE_RAYS // 3:
            return None
        x = _robust_fit(A, e_ch - e_ref, ok)
    return float(x[0]), float(x[1])


def _disc_box(xs, ys, ext: int, shape) -> tuple[int, int, int, int]:
    """(y0, y1, x0, x1): the disc's pixels with a margin of about a third of its size, inside the frame."""
    pad = int(0.35 * ext) + 8
    h, w = shape
    return max(0, ys.min() - pad), min(h, ys.max() + pad + 1), max(0, xs.min() - pad), min(w, xs.max() + pad + 1)


def _disc_shift(ref, ch, box) -> tuple:
    """((dx, dy) or None, how): the channel's shift by the discs' outlines ("outline"); by their centroids
    ("centroid") when an outline can't be found."""
    d = outline_shift(ref, ch, box)
    if d is not None:
        return d, "outline"
    a, b = _centroid(ref, box), _centroid(ch, box)
    return (None if a is None or b is None else (b[0] - a[0], b[1] - a[1])), "centroid"


def rgb_shift(ref, ch, mask):
    """Shift of one colour channel against the reference (green): phase correlation on the planet's
    own box, checked against the channels' disc outlines (outline_shift; their centroids when an
    outline can't be found). A small disc in a large, smooth frame (an AutoStakkert stack, a drizzled
    Mars, a phone's smooth disc) can fool the correlation by several pixels, in the same direction for
    red and blue, which is not dispersion; then the outlines are used. The detail inside the disc alone is
    no better check: a planet's belts differ from colour to colour, which moves the best match.
    Returns (dx, dy, "registered" | "outline" | "centroid") or (None, None, reason)."""
    ys, xs = np.nonzero(mask)
    if len(xs) < 20:
        return None, None, "no disc"
    ext = max(np.ptp(xs), np.ptp(ys)) + 1
    box = _disc_box(xs, ys, ext, ref.shape)
    y0, y1, x0, x1 = box
    dx, dy, q = Registrar(ref[y0:y1, x0:x1]).shift(ch[y0:y1, x0:x1])
    disc, how = _disc_shift(ref, ch, box)
    return _checked_shift(dx, dy, q, disc, how, ext)


def _checked_shift(dx: float, dy: float, q: float, disc, how: str, ext: int) -> tuple:
    """The correlation's shift (dx, dy; quality q) checked against the discs' (`disc`, found by `how`):
    the discs' when the correlation is weak or disagrees with it; None, None and why when the shift is too
    large or unreliable."""
    limit = max(8.0, 0.08 * ext)
    if disc is not None:
        near = max(0.25, 0.003 * ext) if how == "outline" else max(1.0, 0.015 * ext)
        if q <= 3 or np.hypot(dx - disc[0], dy - disc[1]) > near:
            if abs(disc[0]) < limit and abs(disc[1]) < limit:
                return float(disc[0]), float(disc[1]), how
            return None, None, "too large"
    if abs(dx) < limit and abs(dy) < limit and q > 3:
        return dx, dy, "registered"
    return None, None, "unreliable"

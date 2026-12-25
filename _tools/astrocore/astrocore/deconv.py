"""Deconvolution of a deep-sky stack with the PSF of its own stars (#201).

The stack's star image (its point spread function, PSF) is measured from its own unsaturated, round
stars: each is cut out, centred to a fraction of a pixel, scaled to the same total and the cut-outs
are combined by their median. Richardson-Lucy then undoes that blur on the brightness, on the linear
picture after the background is removed and before noise reduction.

A lens makes stars of a different size in each colour, so in the picture itself the middle of a star
has the colour of the sharpest one and its rim that of the others. Sharpening would bring that out.
So the sharpened brightness takes its colour from a copy whose colours are brought to one star size,
the largest (colour_sizes, _even_colours): there a star has one colour from middle to rim (#1199).

Three guards keep it honest:
  * only where there is signal: the sharpened brightness fades back to the original below ~3 to 10
    times the sky's noise, so the sky's noise isn't sharpened into grain;
  * no dark rings: nothing goes darker than the darkest original pixel nearby (less a little
    noise), which is where Richardson-Lucy rings around bright stars;
  * a protected star mask: saturated stars and their glow keep their original brightness, since a
    clipped star has no true shape to recover.

When star sizes differ across the field (the measured FWHM in the corners against the middle, more
than FIELD_VARIES apart), the field is split into 3 x 3 parts, each with its own PSF, and the
results are blended smoothly from the middle of one part to the next.
"""
from __future__ import annotations

import math

import numpy as np

from . import stars as _stars

STRENGTHS = {"off": 0, "light": 6, "normal": 12, "strong": 25}   # Richardson-Lucy iterations
FIELD_VARIES = 1.2          # star FWHM in the sharpest part against the softest: above this, a PSF per part
SAME_SIZE = 1.02            # star FWHM in the softest colour against another: up to this, it isn't matched
MIN_STARS = 8               # stars needed for a PSF (overall, and in each part of the field)


def iterations(fs: dict) -> int:
    """Richardson-Lucy iterations from finish.deconvolution (and finish.deconvolution_iterations)."""
    n = fs.get("deconvolution_iterations")
    if n is not None:
        try:
            return max(0, int(n))
        except (TypeError, ValueError):
            pass
    return STRENGTHS.get(str(fs.get("deconvolution", "off")).lower(), 0)


def _good(st: dict) -> np.ndarray:
    """The stars a PSF can be made from: unsaturated, bright, round and of the usual size."""
    if st["count"] == 0:
        return np.zeros(0, bool)
    ok = ~st["sat"] & (st["peak"] >= 25) & (st["elong"] < 1.5) & (st["fwhm"] > 0.8)
    if ok.sum() >= MIN_STARS:
        med = float(np.median(st["fwhm"][ok]))
        ok &= (st["fwhm"] > 0.6 * med) & (st["fwhm"] < 1.6 * med)
    return ok


def _cut_psf(lum: np.ndarray, xs, ys, half: int) -> np.ndarray | None:
    """The median of the stars' cut-outs, each centred to a fraction of a pixel and summing to 1."""
    from scipy import ndimage as ndi
    h, w = lum.shape
    m = half + 2
    cuts = []
    for x, y in zip(xs, ys, strict=True):
        ix, iy = int(round(x)), int(round(y))
        if ix - m < 0 or iy - m < 0 or ix + m >= w or iy + m >= h:
            continue
        c = lum[iy - m:iy + m + 1, ix - m:ix + m + 1].astype(np.float64)
        edge = np.concatenate([c[0], c[-1], c[:, 0], c[:, -1]])
        c = c - np.median(edge)
        c = ndi.shift(c, (iy - y, ix - x), order=3, mode="nearest")[2:-2, 2:-2]
        s = c.sum()
        if s <= 0 or not np.isfinite(s):
            continue
        cuts.append(c / s)
    if len(cuts) < MIN_STARS:
        return None
    psf = np.median(np.array(cuts), axis=0)
    yy, xx = np.mgrid[-half:half + 1, -half:half + 1]
    r = np.hypot(xx, yy)
    psf = np.clip(psf, 0, None) * np.clip((half + 0.5 - r) / 1.5, 0, 1)   # nothing past the cut-out's circle
    s = psf.sum()
    return (psf / s).astype(np.float32) if s > 0 else None


def psf_fwhm(psf: np.ndarray) -> float:
    """The PSF's FWHM in pixels, from its second moments (a Gaussian's)."""
    yy, xx = np.mgrid[:psf.shape[0], :psf.shape[1]].astype(np.float64)
    s = psf.sum()
    cx, cy = (psf * xx).sum() / s, (psf * yy).sum() / s
    var = ((psf * ((xx - cx) ** 2 + (yy - cy) ** 2)).sum() / s) / 2
    return float(_stars.FWHM_PER_SIGMA * math.sqrt(max(var, 1e-9)))


def measure(lum: np.ndarray, valid: np.ndarray, clipped: np.ndarray | None = None, max_stars: int = 400) -> dict:
    """The stack's PSF: {"ok", "psf", "fwhm", "stars", "half", "grid": {(i, j): psf} or None, "cell_fwhm",
    "x", "y": the stars used}.
    clipped: where the picture clipped (a star there is left out). "ok" False (with "why") when there
    aren't enough good stars."""
    st = _stars.detect(lum, sigma=8.0, max_stars=max_stars, valid=valid, noise_in_valid=True)
    if clipped is not None and clipped.any() and st["count"]:
        import cv2
        near = cv2.dilate(clipped.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        iy = np.clip(np.round(st["y"]).astype(int), 0, lum.shape[0] - 1)
        ix = np.clip(np.round(st["x"]).astype(int), 0, lum.shape[1] - 1)
        st["sat"] = st["sat"] | near[iy, ix]
    good = _good(st)
    if good.sum() < MIN_STARS:
        return {"ok": False, "why": f"only {int(good.sum())} unsaturated round stars (needs {MIN_STARS})",
                "stars": int(good.sum())}
    med = float(np.median(st["fwhm"][good]))
    half = int(np.clip(math.ceil(3.0 * med), 4, 20))
    xs, ys = st["x"][good], st["y"][good]
    psf = _cut_psf(lum, xs, ys, half)
    if psf is None:
        return {"ok": False, "why": "the stars are too near the edge to measure", "stars": int(good.sum())}
    out = {"ok": True, "psf": psf, "fwhm": psf_fwhm(psf), "stars": int(good.sum()), "half": half,
           "grid": None, "cell_fwhm": None, "noise": float(st["noise"]), "x": xs, "y": ys}
    # star size across the field: a PSF per part when it varies
    cells = _field_cells(xs, ys, lum.shape)
    if cells is None:
        return out                             # too few stars somewhere to tell: one PSF for all
    fw = st["fwhm"][good]
    cell_fwhm = {k: float(np.median(fw[s])) for k, s in cells.items()}
    out["cell_fwhm"] = [[round(cell_fwhm[(i, j)], 2) for j in range(3)] for i in range(3)]
    if max(cell_fwhm.values()) / max(min(cell_fwhm.values()), 1e-6) <= FIELD_VARIES:
        return out
    out["grid"] = _psf_grid(lum, xs, ys, cells, half)
    return out


def colour_sizes(rgb: np.ndarray, m: dict) -> list[float] | None:
    """The stars' FWHM in each colour, from the stars that measure() used; None when it can't be told."""
    psfs = [_cut_psf(rgb[..., k], m["x"], m["y"], m["half"]) for k in range(3)]
    return None if any(p is None for p in psfs) else [psf_fwhm(p) for p in psfs]


def _even_colours(rgb: np.ndarray, sizes: list[float] | None) -> np.ndarray:
    """The picture with every colour's stars as large as the largest colour's: the sharper colours
    softened by the Gaussian that makes up the difference."""
    import cv2
    if sizes is None or max(sizes) <= SAME_SIZE * min(sizes):
        return rgb
    out = rgb.copy()
    for k, size in enumerate(sizes):
        if max(sizes) > SAME_SIZE * size:
            sigma = math.sqrt(max(sizes) ** 2 - size ** 2) / _stars.FWHM_PER_SIGMA
            out[..., k] = cv2.GaussianBlur(rgb[..., k], (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
    return out


def _field_cells(xs: np.ndarray, ys: np.ndarray, shape) -> dict | None:
    """The stars in each ninth of the field (3 x 3), or None when a ninth has fewer than MIN_STARS."""
    h, w = shape
    gi = np.clip((ys * 3 / h).astype(int), 0, 2)
    gj = np.clip((xs * 3 / w).astype(int), 0, 2)
    cells = {}
    for i in range(3):
        for j in range(3):
            sel = (gi == i) & (gj == j)
            if sel.sum() < MIN_STARS:
                return None
            cells[(i, j)] = sel
    return cells


def _psf_grid(lum: np.ndarray, xs: np.ndarray, ys: np.ndarray, cells: dict, half: int) -> dict | None:
    """A PSF from each ninth's stars, or None when one can't be cut out."""
    grid = {}
    for k, s in cells.items():
        p = _cut_psf(lum, xs[s], ys[s], half)
        if p is None:
            return None
        grid[k] = p
    return grid


def richardson_lucy(img: np.ndarray, psf: np.ndarray, n: int) -> np.ndarray:
    """n Richardson-Lucy iterations on a positive image (mirrored at its edges)."""
    import cv2
    obs = np.ascontiguousarray(img, np.float32)
    x = obs.copy()
    k = np.ascontiguousarray(psf, np.float32)
    kf = np.ascontiguousarray(k[::-1, ::-1])
    tiny = np.float32(1e-12)
    for _ in range(n):
        conv = cv2.filter2D(x, -1, kf, borderType=cv2.BORDER_REFLECT)        # x convolved with the PSF
        ratio = obs / np.maximum(conv, tiny)
        x *= cv2.filter2D(ratio, -1, k, borderType=cv2.BORDER_REFLECT)       # ... and back (correlation)
    return x


def _hats(n: int, size: int) -> list[np.ndarray]:
    """Weights along one axis for 3 parts: 1 at a part's middle, falling to 0 at the next part's middle
    (they add up to 1 everywhere)."""
    centres = [(k + 0.5) * size / n for k in range(n)]
    pos = np.arange(size, dtype=np.float32)
    out = []
    for k, c in enumerate(centres):
        wgt = np.ones(size, np.float32)
        if k > 0:
            wgt = np.where(pos < c, np.clip((pos - centres[k - 1]) / (c - centres[k - 1]), 0, 1), wgt)
        if k < n - 1:
            wgt = np.where(pos > c, np.clip((centres[k + 1] - pos) / (centres[k + 1] - c), 0, 1), wgt)
        out.append(wgt)
    return out


def _deconvolve_field(lum: np.ndarray, m: dict, n: int) -> np.ndarray:
    """Richardson-Lucy with one PSF, or with each part's PSF blended across the field."""
    if not m.get("grid"):
        return richardson_lucy(lum, m["psf"], n)
    h, w = lum.shape
    hy, hx = _hats(3, h), _hats(3, w)
    pad = 4 * m["half"]
    out = np.zeros_like(lum, dtype=np.float32)
    for (i, j), psf in m["grid"].items():
        ys = np.nonzero(hy[i])[0]
        xs = np.nonzero(hx[j])[0]
        y0, y1 = max(0, ys[0] - pad), min(h, ys[-1] + 1 + pad)
        x0, x1 = max(0, xs[0] - pad), min(w, xs[-1] + 1 + pad)
        part = richardson_lucy(lum[y0:y1, x0:x1], psf, n)
        wgt = hy[i][y0:y1, None] * hx[j][None, x0:x1]
        out[y0:y1, x0:x1] += part * wgt
    return out


def deconvolve(rgb: np.ndarray, valid: np.ndarray, noise: float, n: int, clipped: np.ndarray | None = None,
               measured: dict | None = None) -> tuple[np.ndarray, dict]:
    """Sharpen a linear, background-subtracted colour picture with the PSF of its own stars.

    noise: the sky's noise in the brightness (0: measured). clipped: where the picture clipped (the
    protected star mask). Returns (picture, info for the report)."""
    import cv2
    info: dict = {"applied": False, "iterations": n}
    if n <= 0:
        return rgb, info
    lum = np.ascontiguousarray(np.where(valid, rgb.mean(axis=2), 0), np.float32)
    m = measured or measure(lum, valid, clipped)
    if not m.get("ok"):
        info["why"] = m.get("why", "no PSF")
        return rgb, info
    noise = float(noise) if noise and noise > 0 else float(m.get("noise") or 0) or 1e-6
    floor = float(max(0.0, -np.percentile(lum[valid], 0.1))) + 3.0 * noise
    pos = np.maximum(lum + floor, np.float32(noise * 0.1))
    dec = _deconvolve_field(pos, m, n) - floor
    # no dark rings: never below the darkest original pixel nearby, less a little noise
    r = 2 * m["half"] + 1
    low = cv2.erode(lum, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r, r))) - noise
    dec = np.maximum(dec, low)
    # only where there is signal: the sky's noise stays as it was
    snr = cv2.GaussianBlur(lum, (0, 0), 1.5) / noise
    k = np.clip((snr - 3.0) / 7.0, 0, 1)
    k = (k * k * (3 - 2 * k)).astype(np.float32)
    # the protected star mask: clipped stars and their glow
    protected = 0.0
    if clipped is not None and clipped.any():
        grow = cv2.dilate(clipped.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        soft = cv2.GaussianBlur(grow.astype(np.float32), (0, 0), max(1.0, m["half"] / 2))
        k = k * (1 - np.clip(soft * 1.5, 0, 1))
        protected = float(grow[valid].mean())
    seen = lum > noise
    dec = np.where(seen, np.clip(dec, 0.2 * lum, 5.0 * lum), dec)
    new = lum + k * (dec - lum)
    # the sharpened part in the colour of the picture with one star size in every colour
    sizes = colour_sizes(rgb, m)
    even = _even_colours(rgb, sizes)
    el = even.mean(axis=2)
    seen &= el > noise
    share = dec / np.where(seen, el, 1.0)
    out = np.empty_like(rgb, dtype=np.float32)
    for c in range(3):
        sharp = np.where(seen, even[..., c] * share, rgb[..., c] + dec - lum)
        out[..., c] = rgb[..., c] + k * (sharp - rgb[..., c])
    out[~valid] = 0
    after = measure(np.ascontiguousarray(np.where(valid, new, 0), np.float32), valid, clipped)
    info.update({"applied": True, "psf_fwhm_px": round(m["fwhm"], 2), "stars": m["stars"],
                 "psf_size_px": 2 * m["half"] + 1, "field_varying": bool(m.get("grid")),
                 "fwhm_by_part": m.get("cell_fwhm"),
                 "fwhm_by_colour": [round(v, 2) for v in sizes] if sizes else None,
                 "fwhm_after_px": round(after["fwhm"], 2) if after.get("ok") else None,
                 "protected_fraction": round(protected, 4)})
    return out, info

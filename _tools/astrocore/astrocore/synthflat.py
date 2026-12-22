"""A synthetic flat for a light group with no flats: the vignetting fitted to the lights' own sky.

Approximate by nature (as Astro Pixel Processor's artificial flats or StarTools' Wipe): it corrects
the lens's or telescope's broad fall-off toward the corners, not dust shadows or anything else a
real flat records. It is built only when `calibrate.synthetic_flat` is on and a group has no flat.

How:

1. Up to SAMPLE lights, spread over the night, are calibrated (bias or dark, bad pixels) without a
   flat. Each Bayer colour is cut into blocks of BLOCK x BLOCK of its own pixels and each block's
   median kept, which ignores the stars; each frame is divided by its own median, and the frames'
   per-block median taken, which ignores what moved between them (satellites, dithered noise).
2. Each colour's sky is fitted, in logarithms, by a plane plus a bowl around a centre near the
   middle of the frame:

       log sky = c0 + gx u + gy v + a1 r^2 + a2 r^4 + a3 r^6,     r^2 = (u - cx)^2 + (v - cy)^2

   with u and v in units of half the frame's width (so a circle stays a circle), the centre searched
   in steps of 0.025 within CENTRE_SEARCH of the middle, twice (the second fit without the blocks the
   first missed by 3 MADs: a nebula or galaxy). The plane is the sky's gradient (light pollution, the
   Moon), which the finish removes; only the bowl is vignetting, and only the bowl becomes the flat.
3. The flat is exp(a1 r^2 + a2 r^4 + a3 r^6) per colour, divided by its brightest value. It is not
   used when the corners fall off by less than MIN_FALL (nothing to correct), by more than MAX_FALL,
   or when the fit misses the sky by more than MAX_MISS (the sky is too uneven to tell vignetting
   from what is in the field): the group then goes on with no flat, as before, and says why.
"""
from __future__ import annotations

import itertools
import warnings
from pathlib import Path

import numpy as np

SAMPLE = 15            # lights used
BLOCK = 16             # block size, in one colour's pixels
CENTRE_SEARCH = 0.15   # how far the vignetting's centre may be from the middle (half-widths)
MIN_FALL = 0.02        # corners less than 2 % darker: no flat
MAX_FALL = 0.7         # corners more than 70 % darker: not trusted
MAX_MISS = 0.03        # the fit's typical miss on the sky (in log, ~3 %) above which it isn't trusted
NOTE = "synthetic flat (approximate)"


def _evenly(paths: list[str], k: int) -> list[str]:
    if len(paths) <= k:
        return list(paths)
    return [paths[round(i * (len(paths) - 1) / (k - 1))] for i in range(k)]


def colours(cfa) -> dict[int, list[tuple[slice, slice]]]:
    """The Bayer sites of each colour (0 red, 1 green, 2 blue; the second green counted as green)."""
    out: dict[int, list] = {}
    for dy, dx in itertools.product((0, 1), (0, 1)):
        c = int(cfa[dy][dx])
        out.setdefault(1 if c == 3 else c, []).append((slice(dy, None, 2), slice(dx, None, 2)))
    return out


def frame_sky(mosaic: np.ndarray, cfa) -> dict[int, np.ndarray]:
    """One calibrated frame's sky per colour: block medians of its sites (the greens averaged), divided by
    the frame's median for that colour. Pixels at 0 or below (outside a mask) count as missing."""
    out = {}
    for c, sl in colours(cfa).items():
        planes = []
        for s in sl:
            p = mosaic[s].astype(np.float32)
            planes.append(np.where(p > 0, p, np.nan))
        n = min(p.shape[0] for p in planes), min(p.shape[1] for p in planes)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            plane = np.nanmean(np.stack([p[:n[0], :n[1]] for p in planes]), axis=0)
        sky = _nan_block_median(plane)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(sky)
        out[c] = sky / med if np.isfinite(med) and med > 0 else sky * np.nan
    return out


def _nan_block_median(plane: np.ndarray, block: int = BLOCK) -> np.ndarray:
    """The median of each block x block block, missing pixels left out (a partial block at the edge is dropped)."""
    h, w = (plane.shape[0] // block) * block, (plane.shape[1] // block) * block
    b = plane[:h, :w].reshape(h // block, block, w // block, block).transpose(0, 2, 1, 3)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)                  # an all-missing block
        return np.nanmedian(b.reshape(h // block, w // block, -1), axis=2)


def combine(skies: list[dict[int, np.ndarray]]) -> dict[int, np.ndarray]:
    """The frames' per-block median for each colour."""
    out = {}
    for c in skies[0]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out[c] = np.nanmedian(np.stack([s[c] for s in skies]), axis=0)
    return out


def _grid(shape: tuple[int, int], full: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """u, v of each block's middle (half-widths of the full frame, from its middle). A block covers
    2 x BLOCK of the frame's pixels each way (BLOCK of one colour's sites)."""
    bh, bw = shape
    fh, fw = full
    step = 2 * BLOCK
    ys = (np.arange(bh) + 0.5) * step
    xs = (np.arange(bw) + 0.5) * step
    v, u = np.meshgrid((ys - fh / 2) / (fw / 2), (xs - fw / 2) / (fw / 2), indexing="ij")
    return u, v


def _terms(u, v, cx, cy):
    r2 = (u - cx) ** 2 + (v - cy) ** 2
    return np.stack([np.ones_like(u), u, v, r2, r2 ** 2, r2 ** 3], -1)


def _fit_at(z, u, v, cx, cy):
    """The fit with the centre at (cx, cy): coefficients, the typical miss (MAD), and the blocks kept."""
    a = _terms(u, v, cx, cy)
    keep = np.ones(len(z), bool)
    c, miss = None, np.inf
    for _ in range(2):
        if keep.sum() < 12:
            return None, np.inf, keep
        c, *_ = np.linalg.lstsq(a[keep], z[keep], rcond=None)
        r = z - a @ c
        miss = 1.4826 * float(np.median(np.abs(r[keep]))) or 1e-6
        keep = np.abs(r) < 3 * miss
    return c, miss, keep


def fit(sky: np.ndarray, full: tuple[int, int]) -> dict | None:
    """The plane-plus-bowl fit of one colour's sky (block medians, 1 = the frame's median) over a frame of
    shape `full`: {"centre": (cx, cy), "bowl": (a1, a2, a3), "gradient": (gx, gy), "miss"}; None with too
    little sky."""
    u, v = _grid(sky.shape, full)
    ok = np.isfinite(sky) & (sky > 0)
    if ok.sum() < 24:
        return None
    z, uu, vv = np.log(sky[ok]), u[ok], v[ok]
    best = None
    steps = np.linspace(-CENTRE_SEARCH, CENTRE_SEARCH, 13)
    for cx, cy in itertools.product(steps, steps):
        c, miss, _ = _fit_at(z, uu, vv, cx, cy)
        if c is not None and (best is None or miss < best[1]):
            best = (c, miss, cx, cy)
    if best is None:
        return None
    c, miss, cx, cy = best
    return {"centre": (float(cx), float(cy)), "bowl": tuple(float(t) for t in c[3:]),
            "gradient": tuple(float(t) for t in c[1:3]), "miss": float(miss)}


def bowl(model: dict, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The vignetting, exp(a1 r^2 + a2 r^4 + a3 r^6), at u, v (not yet normalised)."""
    cx, cy = model["centre"]
    a1, a2, a3 = model["bowl"]
    r2 = (u - cx) ** 2 + (v - cy) ** 2
    return np.exp(a1 * r2 + a2 * r2 ** 2 + a3 * r2 ** 3)


def corner_fall(model: dict, full: tuple[int, int]) -> float:
    """How much darker the corners are than the brightest point, on average (0.2 = 20 % darker)."""
    fh, fw = full
    u = np.array([-1.0, 1.0, -1.0, 1.0])
    v = np.array([-1.0, -1.0, 1.0, 1.0]) * fh / fw
    gu, gv = np.meshgrid(np.linspace(-1, 1, 41), np.linspace(-fh / fw, fh / fw, 41))
    peak = float(bowl(model, gu, gv).max())
    return float(1 - bowl(model, u, v).mean() / peak)


def mosaic(models: dict[int, dict], cfa, full: tuple[int, int]) -> np.ndarray:
    """The flat as a Bayer mosaic of shape `full`: each colour's bowl at its own sites, 1.0 at its brightest."""
    fh, fw = full
    flat = np.ones(full, np.float32)
    for c, sl in colours(cfa).items():
        m = models.get(c) or models.get(1)
        for s in sl:
            ys = np.arange(fh)[s[0]]
            xs = np.arange(fw)[s[1]]
            v, u = np.meshgrid((ys + 0.5 - fh / 2) / (fw / 2), (xs + 0.5 - fw / 2) / (fw / 2), indexing="ij")
            flat[s] = bowl(m, u, v).astype(np.float32)
        top = max(float(flat[s].max()) for s in sl)
        for s in sl:
            flat[s] /= top
    return flat


def verdict(models: dict[int, dict], full: tuple[int, int]) -> tuple[bool, float, str]:
    """(use it, the corners' fall-off, why not) from the fits."""
    if not models:
        return False, 0.0, "too little sky in the lights to fit"
    fall = float(np.mean([corner_fall(m, full) for m in models.values()]))
    miss = max(m["miss"] for m in models.values())
    if miss > MAX_MISS:
        return False, fall, f"the sky is too uneven to tell vignetting from the field (misses {miss:.1%})"
    if fall < MIN_FALL:
        return False, fall, f"the lights show almost no vignetting (corners {fall:.0%} darker)"
    if fall > MAX_FALL:
        return False, fall, f"the fitted vignetting is too strong to trust (corners {fall:.0%} darker)"
    return True, fall, ""


def build(lights: list[str], calibrate, read, full: tuple[int, int] | None = None) -> tuple[np.ndarray | None, dict]:
    """The synthetic flat for these lights, or None, with what was found. calibrate(mosaic, meta) gives a
    calibrated mosaic without a flat; read(path) gives (mosaic, meta)."""
    skies, cfa = [], None
    for p in _evenly(lights, SAMPLE):
        try:
            m, meta = read(Path(p))
        except Exception:  # noqa: BLE001 - an unreadable light is left out
            continue
        cfa = meta["cfa"]
        full = full or m.shape
        if m.shape != full:
            continue
        skies.append(frame_sky(calibrate(m, meta), cfa))
    info = {"frames": len(skies)}
    if len(skies) < 3:
        return None, {**info, "used": False, "why": f"only {len(skies)} lights could be read"}
    sky = combine(skies)
    models = {c: f for c, s in sky.items() if (f := fit(s, full)) is not None}
    use, fall, why = verdict(models, full)
    info.update(used=use, corner_fall=round(fall, 3),
                fits={str(c): {**m, "centre": [round(t, 3) for t in m["centre"]]} for c, m in models.items()})
    if not use:
        return None, {**info, "why": why}
    return mosaic(models, cfa, full), info

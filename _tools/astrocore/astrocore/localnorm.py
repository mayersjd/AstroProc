"""Local normalization: each frame's sky matched to the reference frame's, place by place, before stacking.

A frame's brightness is matched to the reference by a factor k from the stars (stack.normalise) and,
without this, one offset per colour: the frame's median sky moved to the reference's. A gradient that
changes during the night (the Moon rising, twilight, a light dome as the target sinks) then stays
in each frame differently, and the stack keeps a trace of every version of it. With
`stack.local_normalization` the offset becomes a smooth surface per colour (as PixInsight's
LocalNormalization and Astro Pixel Processor's local normalization correction do), so every frame
carries the reference's sky and the changes average out instead of leaving a trace.

How:

1. While each frame is measured, `sky_map` keeps its sky per colour as the median of each cell of
   CELL x CELL half-resolution pixels (2 x CELL full-resolution pixels), which leaves out the stars.
2. After registration, `correction` samples the reference's map where each of the frame's cells
   lands (the frame's transform) and takes the difference, reference minus k x frame. A nebula or
   galaxy is in both and cancels; what is left is how the sky differs. A surface is fitted through
   it ("plane", "quadratic", or "smooth": a plane plus what is left smoothed over about a twelfth of the
   frame), the cells far off the first fit left out of the second.
3. While stacking, `apply` brings the surface up to full resolution and adds it to the frame scaled
   by k, in place of the single offset.

Only the sky's level and gradient change; star brightness is still matched by k.
"""
from __future__ import annotations

import warnings

import numpy as np

CELL = 32                  # cell size in half-resolution pixels (64 full-resolution pixels)
MODES = ("off", "plane", "quadratic", "smooth")


def sky_map(rgb: np.ndarray, valid: np.ndarray | None = None, cell: int = CELL) -> np.ndarray:
    """The median of each colour in cells of cell x cell pixels of a half-resolution RGB frame (partial cells
    at the edges included), NaN where less than half a cell is valid. Shape (ceil(h/cell), ceil(w/cell), 3)."""
    h, w = rgb.shape[:2]
    gh, gw = -(-h // cell), -(-w // cell)
    pad = np.full((gh * cell, gw * cell, 3), np.nan, np.float32)
    pad[:h, :w] = rgb
    if valid is not None:
        pad[:h, :w][~valid] = np.nan
    blocks = pad.reshape(gh, cell, gw, cell, 3).transpose(0, 2, 4, 1, 3).reshape(gh, gw, 3, -1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)                 # an all-missing cell
        med = np.nanmedian(blocks, axis=3)
        have = np.isfinite(blocks[:, :, 0]).mean(axis=2)
    med[have < 0.5] = np.nan
    return med.astype(np.float32)


def centres(shape_cells: tuple[int, int], cell: int = CELL) -> tuple[np.ndarray, np.ndarray]:
    """Full-resolution x, y of each cell's middle."""
    gh, gw = shape_cells
    step = 2 * cell
    y, x = np.meshgrid((np.arange(gh) + 0.5) * step - 0.5, (np.arange(gw) + 0.5) * step - 0.5, indexing="ij")
    return x, y


def sample(grid: np.ndarray, x: np.ndarray, y: np.ndarray, cell: int = CELL) -> np.ndarray:
    """A cell map (gh, gw, 3) read bilinearly at full-resolution x, y; NaN outside it or next to a missing cell."""
    gh, gw = grid.shape[:2]
    step = 2 * cell
    gx = (x + 0.5) / step - 0.5
    gy = (y + 0.5) / step - 0.5
    x0, y0 = np.floor(gx).astype(int), np.floor(gy).astype(int)
    fx, fy = (gx - x0)[..., None], (gy - y0)[..., None]
    inside = (x0 >= 0) & (y0 >= 0) & (x0 + 1 < gw) & (y0 + 1 < gh)
    x0c, y0c = np.clip(x0, 0, gw - 2), np.clip(y0, 0, gh - 2)
    v = (grid[y0c, x0c] * (1 - fx) * (1 - fy) + grid[y0c, x0c + 1] * fx * (1 - fy)
         + grid[y0c + 1, x0c] * (1 - fx) * fy + grid[y0c + 1, x0c + 1] * fx * fy)
    v[~inside] = np.nan
    return v


def _poly(diff: np.ndarray, ok: np.ndarray, degree: int) -> np.ndarray:
    """A polynomial surface of `degree` through the cells, refitted without cells 2.5 MADs off."""
    gh, gw = diff.shape
    yy, xx = np.mgrid[0:gh, 0:gw]
    u, v = xx / max(gw - 1, 1) * 2 - 1, yy / max(gh - 1, 1) * 2 - 1
    terms = np.stack([u ** i * v ** j for i in range(degree + 1) for j in range(degree + 1 - i)], -1)
    a, z = terms[ok], diff[ok]
    keep = np.ones(len(z), bool)
    coef = np.zeros(a.shape[1])
    for _ in range(4):
        coef, *_ = np.linalg.lstsq(a[keep], z[keep], rcond=None)
        r = z - a @ coef
        s = 1.4826 * float(np.median(np.abs(r[keep] - np.median(r[keep])))) or 1e-9
        new = np.abs(r) < 2.5 * s
        if new.sum() < 3 * a.shape[1] or (new == keep).all():
            break
        keep = new
    return (terms @ coef).astype(np.float32)


def _smooth(diff: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """A plane through the cells plus what is left smoothed over about a twelfth of the frame (normalised
    convolution, which on its own would flatten a slope at the edges), cells 4 MADs off their neighbours
    left out, gaps filled from around them."""
    from scipy import ndimage
    base = _poly(diff, ok, 1)
    diff = diff - base
    grid = np.where(ok, diff, 0.0)
    have = ok.astype(np.float64)
    med = ndimage.median_filter(np.where(ok, diff, np.nan), size=3, mode="nearest")
    dev = np.abs(diff - np.nan_to_num(med))
    s = 1.4826 * float(np.median(dev[ok])) or 1e-9
    have[ok & (dev > 4 * s)] = 0
    sigma = max(1.0, max(diff.shape) / 12)
    num = ndimage.gaussian_filter(grid * have, sigma, mode="nearest")
    den = ndimage.gaussian_filter(have, sigma, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        return (base + np.where(den > 1e-6, num / np.maximum(den, 1e-9), 0.0)).astype(np.float32)


def correction(frame_map: np.ndarray, ref_map: np.ndarray, m, k: float, mode: str, cell: int = CELL
               ) -> np.ndarray | None:
    """The surface to add to the frame (scaled by k) so its sky becomes the reference's: (gh, gw, 3) on the
    frame's cells, in the frame's own coordinates. m: the frame-to-reference transform (2 x 3, full
    resolution). None when too few cells overlap (the caller keeps the single offset)."""
    if mode not in MODES[1:]:
        return None
    m = np.asarray(m, np.float64)
    x, y = centres(frame_map.shape[:2], cell)
    rx = m[0, 0] * x + m[0, 1] * y + m[0, 2]
    ry = m[1, 0] * x + m[1, 1] * y + m[1, 2]
    diff = sample(ref_map, rx, ry, cell) - np.float32(k) * frame_map
    out = np.zeros(frame_map.shape, np.float32)
    for c in range(3):
        ok = np.isfinite(diff[..., c])
        if ok.sum() < 12:
            return None
        if mode == "smooth":
            out[..., c] = _smooth(np.nan_to_num(diff[..., c]), ok)
        else:
            out[..., c] = _poly(np.where(ok, diff[..., c], 0.0), ok, 1 if mode == "plane" else 2)
    return out


def upsample(surface: np.ndarray, shape: tuple[int, int], channel: int, cell: int = CELL) -> np.ndarray:
    """One colour of a cell surface at full resolution, shape (h, w)."""
    import cv2
    gh, gw = surface.shape[:2]
    step = 2 * cell
    big = cv2.resize(np.ascontiguousarray(surface[..., channel], np.float32), (gw * step, gh * step),
                     interpolation=cv2.INTER_LINEAR)
    return big[:shape[0], :shape[1]]


def apply(rgb: np.ndarray, surface: np.ndarray, k: float) -> np.ndarray:
    """rgb x k plus the surface, in place, one colour at a time (one colour's full-resolution surface held)."""
    for c in range(3):
        ch = rgb[..., c]
        ch *= np.float32(k)
        ch += upsample(surface, rgb.shape[:2], c)
    return rgb


def spread(surface: np.ndarray, sky: float) -> float:
    """How much the surface varies across the frame (its 2nd to 98th percentile, mean over the colours), as a
    share of the sky's level: how much the frame's gradient differed from the reference's."""
    if not sky or not np.isfinite(sky) or sky <= 0:
        return float("nan")
    lo, hi = np.percentile(surface.reshape(-1, 3), [2, 98], axis=0)
    return float(np.mean(hi - lo) / sky)

"""Amp glow kept apart when a dark is scaled (#1312).

The electronics beside some sensors shine or warm it, which shows in a dark as a smooth glow in a corner or along an
edge. It needn't grow with the exposure as the dark current does, or follow the sensor's temperature as that does. So a
dark that is scaled to another exposure, or fitted to a warmer light, can leave glow in the picture or cut a hole there.

find() tells the glow in a master from the dark current: the glow is smooth and in one part of the frame, where the
dark current is everywhere. growth() takes how strong it is at each exposure from darks of two or more exposures, by
their share of the same glow, and reads the light's exposure off between them. No law is assumed: straight lines
join the exposures measured, with none at no exposure. One dark alone doesn't show how the glow grows, so then the dark is scaled whole as before,
and the log says so.
"""
from __future__ import annotations

import math

import numpy as np

BLOCK = 32                  # the glow is looked for in blocks of this many pixels, by their medians
SIGMA = 6.0                 # a block glows when it stands this many times the blocks' own scatter above the rest,
LEAST = 2.0                 # and by at least this much (raw units)
MOST_OF_FRAME = 0.4         # light over more of the frame than this is the dark current's own unevenness
FEWEST = 6                  # blocks that touch, at least
APART = 1.5                 # another dark's exposure must differ by this factor to say anything


def _blocks(thermal: np.ndarray) -> np.ndarray:
    """Each block's median: neither its hot pixels nor its noise count."""
    h, w = (n // BLOCK * BLOCK for n in thermal.shape)
    b = thermal[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK)
    return np.median(b.transpose(0, 2, 1, 3).reshape(h // BLOCK, w // BLOCK, -1), axis=2).astype(np.float64)


def _scatter(b: np.ndarray) -> float:
    """The blocks' own scatter: from neighbours' differences, which a smooth glow hardly changes."""
    d = np.concatenate([np.diff(b, axis=0).ravel(), np.diff(b, axis=1).ravel()])
    return 1.4826 * float(np.median(np.abs(d - np.median(d)))) / math.sqrt(2)


def find(thermal: np.ndarray) -> dict | None:
    """The glow in a dark master with its bias taken off: {"blocks": its strength per block, "peak": the strongest,
    "share": of the frame it covers, "scatter"}, or None when there is none."""
    from scipy import ndimage
    if min(thermal.shape) < 8 * BLOCK:
        return None
    b = _blocks(thermal)
    s = _scatter(b)
    smooth = ndimage.gaussian_filter(b, 1.0, mode="nearest")
    over = smooth - np.median(smooth)
    glow = over > max(SIGMA * s, LEAST)
    label, n = ndimage.label(glow)
    if n:
        size = ndimage.sum_labels(glow, label, np.arange(1, n + 1))
        glow = np.isin(label, np.flatnonzero(size >= FEWEST) + 1)
    if not glow.any() or glow.mean() > MOST_OF_FRAME:
        return None
    # out to where it fades into the rest
    reach = ndimage.binary_dilation(glow, iterations=3) & (over > 0)
    out = np.where(reach, np.clip(b - np.median(smooth), 0, None), 0.0)
    return {"blocks": out, "peak": float(out.max()), "share": float(glow.mean()), "scatter": s}


def picture(glow: dict, shape) -> np.ndarray:
    """The glow at every pixel (float32)."""
    import cv2
    b = np.pad(glow["blocks"], ((0, 1), (0, 1)), mode="edge").astype(np.float32)
    h, w = shape
    ys, xs = (np.arange(h) - (BLOCK - 1) / 2) / BLOCK, (np.arange(w) - (BLOCK - 1) / 2) / BLOCK
    return cv2.remap(b, np.tile(xs.astype(np.float32), (h, 1)), np.tile(ys.astype(np.float32)[:, None], (1, w)),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def strength(glow: dict, thermal: np.ndarray) -> float:
    """How strong the same glow is in another dark (its bias taken off), as a share of what it is in the first."""
    b = _blocks(thermal)
    g = glow["blocks"]
    if b.shape != g.shape:
        return float("nan")
    # against the dark current round it, by least squares over the whole frame: a level and a share of the glow
    use = np.ones(b.shape, bool)
    share = 0.0
    for _ in range(4):
        level, share = np.linalg.lstsq(np.column_stack([np.ones(use.sum()), g[use]]), b[use], rcond=None)[0]
        off = b - level - share * g
        s = 1.4826 * float(np.median(np.abs(off[use]))) or 1e-9
        use = np.abs(off) < 4 * s + 0.05 * abs(share) * g
    return float(share)


def growth(known: dict[float, float], exposure_s: float) -> float:
    """The glow's strength at an exposure, from its strength at others ({seconds: strength}): straight lines from none
    at no exposure through the ones measured, and the last line carried on beyond the longest."""
    t = [0.0, *sorted(known)]
    v = [0.0, *(known[x] for x in sorted(known))]
    if exposure_s <= t[-1]:
        return max(0.0, float(np.interp(exposure_s, t, v)))
    slope = (v[-1] - v[-2]) / (t[-1] - t[-2])
    return max(0.0, v[-1] + slope * (exposure_s - t[-1]))


def other_darks(sets: dict[str, dict], sid: str) -> list[str]:
    """The dark sets that can say how set `sid`'s glow grows: the same camera, ISO and size, and another exposure. The
    one with the most frames for each exposure, two at most: the nearest shorter and longer ones."""
    me = sets[sid]
    t0 = _exposure(me)
    found: dict[float, str] = {}
    for k, s in sets.items():
        if k == sid or not _alike(s, me):
            continue
        t = _exposure(s)
        if t not in found or _frames_in(s) > _frames_in(sets[found[t]]):
            found[t] = k
    shorter, longer = [t for t in found if t < t0], [t for t in found if t > t0]
    return [found[t] for t in ([max(shorter)] if shorter else []) + ([min(longer)] if longer else [])]


def _exposure(s: dict) -> float:
    return float(s.get("exposure_s") or "nan")


def _alike(s: dict, me: dict) -> bool:
    """Whether set s is darks of the same camera, ISO and size as me, of an exposure clearly apart from its."""
    t, t0 = _exposure(s), _exposure(me)
    if s.get("kind") != "dark" or not (math.isfinite(t) and math.isfinite(t0) and t >= 1.0) or max(t, t0) / min(t, t0) < APART:
        return False

    def size(x):
        return (x.get("master") or {}).get("size") or 0
    return (s.get("camera"), s.get("iso"), size(s)) == (me.get("camera"), me.get("iso"), size(me))


def _frames_in(s: dict) -> int:
    return int((s.get("master") or {}).get("combined") or 0) or len(s.get("files") or [])

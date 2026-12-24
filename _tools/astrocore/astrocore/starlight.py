"""The light of the stars that clearly stand out, as smooth round profiles (#1061).

Noise reduction works better on a picture without its bright stars: in wavelets they leave rings, which keep noise
(#1033). The light to take away, and to put back afterwards, must not hold noise of its own, or that
stays round each star as a ragged edge. So each star is described by its profile: the median brightness of the thin rings
round its middle. A ring holds dozens of pixels, so little of the noise is left in its median, and a neighbour
that covers less than half of the ring hardly changes it."""
from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

LEAST = 12.0                 # a star clearly stands out from this many times the noise at its own size
LARGEST = 40.0               # a larger patch (its radius in px) isn't one star
_ELLIPSE = 0.88              # the share of its own best ellipse that a single star fills, at least


class Star(NamedTuple):
    """A star's place and shape: an ellipse, so that a trailed star is one too."""
    peak: float              # in units of the noise at a star's own size
    y: float
    x: float
    yy: float                # its rings: yy dy^2 + 2 yx dy dx + xx dx^2 = r^2, as large as a circle of radius r
    yx: float
    xx: float
    radius: float            # where it falls to LEAST, about


def find(s: np.ndarray) -> list[Star]:
    """The stars in s (the brightness above its surroundings, in units of the noise at a star's own size) that
    clearly stand out, the brightest first."""
    out = []
    _find(s, 0, 0, LEAST, None, out)
    return sorted(out, reverse=True)


def _find(s: np.ndarray, y0: int, x0: int, least: float, radius: float | None, out: list[Star]) -> None:
    """The patches of s over `least`. One that isn't an ellipse is several stars that touch, or a nebula: it is taken
    apart at a higher level, as often as it takes."""
    import cv2
    n, labels, stats, _ = cv2.connectedComponentsWithStats((s > least).astype(np.uint8), connectivity=8)
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        box = np.s_[y:y + h, x:x + w]
        inside = labels[box] == i
        star, single = _ellipse(s[box], inside, y0 + y, x0 + x, area, radius)
        before = len(out)
        if not single and area >= 8 and least < 4000:
            _find(np.where(inside, s[box], 0), y0 + y, x0 + x, 1.5 * least, min(star.radius, 30.0), out)
        if len(out) == before and star.radius <= LARGEST:
            out.append(star)


def _ellipse(s: np.ndarray, inside: np.ndarray, y0: int, x0: int, area: int, radius: float | None) -> tuple[Star, bool]:
    """The patch as one star, and whether it looks like one. radius: of the patch it was taken out of, if any."""
    ys, xs = np.nonzero(inside)
    cy, cx = float(ys.mean()), float(xs.mean())
    r = math.sqrt(area / math.pi)
    r = r if radius is None else max(r, 0.7 * radius)
    peak = float(s[inside].max())
    if area < 12:                                             # too small to have a shape
        return Star(peak, y0 + cy, x0 + cx, 1.0, 0.0, 1.0, r), True
    vyy, vxx = float(ys.var()) + 1 / 12, float(xs.var()) + 1 / 12
    vyx = float(((ys - cy) * (xs - cx)).mean())
    k = math.sqrt(vyy * vxx - vyx * vyx)                      # (an ellipse's area is 4 pi k)
    single = area > _ELLIPSE * 4 * math.pi * k and r <= LARGEST and max(vyy, vxx) < 5 * k
    return Star(peak, y0 + cy, x0 + cx, vxx / k, -vyx / k, vyy / k, r), single


def _ring_edges(radius: float, reach: float) -> np.ndarray:
    """Rings half a pixel wide within the star, and wider and wider outside it, out to `reach`."""
    e = [0.0]
    while e[-1] < reach:
        e.append(e[-1] + max(0.5, 0.25 * (e[-1] - radius)))
    e[-1] = reach
    return np.array(e)


def _profile(r: np.ndarray, v: np.ndarray, edges: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per ring: its mean radius, the median of the values v in it, and what that median can be off by chance."""
    n = len(edges) - 1
    ring = np.clip(np.searchsorted(edges, r, "right") - 1, 0, n - 1)
    v = v[np.lexsort((v, ring))]
    count = np.bincount(ring, minlength=n)
    first = np.cumsum(count) - count
    some = count > 0
    at = np.bincount(ring, r, minlength=n)[some] / count[some]
    count, first = count[some], first[some]
    middle = 0.5 * (v[first + (count - 1) // 2] + v[first + count // 2])
    spread = 0.5 * (v[first[-1] + count[-1] * 84 // 100] - v[first[-1] + count[-1] * 16 // 100])     # (of the outermost)
    # 1.25 for a median, and twice that, because a stack's pixels share their noise with their neighbours
    return at, middle, 2.5 * spread / np.sqrt(count)


def round_light(plane: np.ndarray, valid: np.ndarray, stars: list[Star],
                ends: list[float] | None = None) -> tuple[np.ndarray, list[float]]:
    """The stars' light in plane (without the large-scale light), and where each star ends (px from its middle): the
    sum of their profiles, measured one after the other, each without the stars before it. A profile ends where it
    sinks into the noise, and fades out toward there, so it has no rim.

    ends: from the brightness, for a plane of the stars' colour, which can be below zero and needn't fall outwards."""
    h, w = plane.shape
    left = np.array(plane, np.float32)
    light = np.zeros_like(left)
    found = []
    for i, s in enumerate(stars):
        reach = 1.6 * s.radius + 18
        size = int(reach * math.sqrt(max(s.yy, s.xx))) + 2
        y0, y1, x0, x1 = max(0, int(s.y) - size), min(h, int(s.y) + size + 1), max(0, int(s.x) - size), min(w, int(s.x) + size + 1)
        dy = (np.arange(y0, y1) - s.y).astype(np.float32)[:, None]
        dx = (np.arange(x0, x1) - s.x).astype(np.float32)[None, :]
        r = np.sqrt(np.maximum(s.yy * dy * dy + 2 * s.yx * dy * dx + s.xx * dx * dx, 0))
        use = (r < reach) & valid[y0:y1, x0:x1]
        if use.sum() < 9:
            found.append(0.0)
            continue
        box = left[y0:y1, x0:x1]
        at, p, chance = _profile(r[use], box[use], _ring_edges(s.radius, reach))
        p = p - p[-1]
        if ends is None:
            low = np.flatnonzero((p < chance) & (at > 0.8 * s.radius))
            end = float(at[low[0]]) if len(low) else reach
            top = int(np.argmax(p))                           # from its brightest ring on, a star only gets fainter
            p[top:] = np.minimum.accumulate(p[top:])
            p = np.maximum(p, 0)
        else:
            end = ends[i]
        found.append(end)
        fade = np.clip((end - at) / (0.5 * max(end - 0.8 * s.radius, 3.0)), 0, 1)
        p = p * fade * fade * (3 - 2 * fade)
        star = np.interp(r, at, p, right=0).astype(np.float32)
        star[~use] = 0
        light[y0:y1, x0:x1] += star
        box -= star
    return light, found

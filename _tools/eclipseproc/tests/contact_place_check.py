"""Contact frames whose glare or noise hides the Moon take their place from the frames next to them (#1012).

A made-up second contact, a frame every 1.5 s: the last of the Sun shrinks from a diamond whose glare drowns
most of the limb to nothing, then two very short, noisy exposures of the inner corona. The Moon
drifts slowly through the frame, so every frame's true place is known.

Checks:
  * without help from the others, the brightest frames and a noisy one can't be placed (the fault's own test);
  * every frame is placed, within 2 px of the truth (the Moon's radius is 170 px);
  * through a short lens (the Moon's radius 15 px) every frame is placed too, within 1 px, most by their own
    fits (#1026);
  * a Moon that stands still isn't made to drift by the fits' noise;
  * a frame with no other near it in time, and no Moon of its own, is left out.

Run from the eclipseproc folder:  python tests/contact_place_check.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import timelapse as tl  # noqa: E402

H, W, R = 577, 867, 170.0
YY, XX = np.indices((H, W), np.float32)


def picture(x: float, y: float, sun: float, exp: float, seed: int) -> np.ndarray:
    """Corona, the Moon, and a bead of brightness `sun` on its upper left limb with its scattered light."""
    d = np.hypot(XX - x, YY - y)
    a = math.radians(215)
    bead = np.hypot(XX - x - R * math.cos(a), YY - y - R * math.sin(a))
    side = 1 + 0.9 * np.cos(np.arctan2(YY - y, XX - x) - a)              # brighter near the contact, as the chromosphere is
    lum = np.where(d > R, 900.0 * side * (np.maximum(d, R) / R) ** -5, 0.0)
    lum = cv2.GaussianBlur(lum.astype(np.float32), (0, 0), 1.0)
    lum += sun * (1 + (bead / 6) ** 2) ** -1.1
    lum = lum * exp + np.random.default_rng(seed).normal(0, 7.0 / 3, lum.shape) + 4.0
    return np.minimum(lum, 13000.0).astype(np.float32)


SMALL_R, TIMES = 15.0, 12


def short_lens(x: float, y: float, sun: float, seed: int) -> np.ndarray:
    """The same scene through a short lens: drawn TIMES larger, then averaged down to a Moon of radius SMALL_R px."""
    h, w, r = 100, 150, SMALL_R * TIMES
    yy, xx = np.indices((h * TIMES, w * TIMES), np.float32)
    cx, cy = (x + 0.5) * TIMES - 0.5, (y + 0.5) * TIMES - 0.5
    a = math.radians(215)
    d = np.hypot(xx - cx, yy - cy)
    bead = np.hypot(xx - cx - r * math.cos(a), yy - cy - r * math.sin(a))
    side = 1 + 0.9 * np.cos(np.arctan2(yy - cy, xx - cx) - a)
    lum = np.where(d > r, 900.0 * side * (np.maximum(d, r) / r) ** -5, 0.0) + sun * (1 + (bead / 6) ** 2) ** -1.1
    lum = cv2.GaussianBlur(cv2.resize(lum.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA), (0, 0), 0.5)
    lum = lum + np.random.default_rng(seed).normal(0, 7.0 / 3, lum.shape) + 4.0
    return np.minimum(lum, 13000.0).astype(np.float32)


def scene(drift: tuple[float, float]):
    t = [1.5 * k for k in range(13)]
    sun = [6e7, 3.5e7, 2e7, 9e6, 3e6, 4e5, 4e4, 0, 0, 0, 0, 0, 0]
    exp = [1.0] * 10 + [0.012] * 3
    true = [(485.0 + drift[0] * s, 320.0 + drift[1] * s) for s in t]
    return t, true, [picture(*c, b, e, k) for k, (c, b, e) in enumerate(zip(true, sun, exp, strict=True))]


def main() -> int:
    bad = 0

    def check(ok, what):
        nonlocal bad
        bad += not ok
        print(("ok   " if ok else "FAIL ") + what)

    for drift in ((0.0, 0.0), (0.5, -0.3)):
        t, true, pics = scene(drift)
        alone = [tl._contact_moons([p], [s], [R])[0] for p, s in zip(pics, t, strict=True)]
        missing = [k for k, m in enumerate(alone) if m is None]
        check(len(missing) >= 3, f"drift {drift}: on their own, frames {missing} have no Moon")
        got = tl._contact_moons(pics, t, [R] * len(t))
        err = [math.hypot(m[0] - c[0], m[1] - c[1]) if m else math.inf for m, c in zip(got, true, strict=True)]
        check(max(err) < 2.0, f"drift {drift}: every frame placed within 2 px (worst {max(err):.2f})")
    true = [(70.0 + 0.02 * k, 52.0 - 0.01 * k) for k in range(8)]
    t = [1.5 * k for k in range(8)]
    pics_s = [short_lens(*c, b, 40 + k) for k, (c, b) in enumerate(zip(true, (3e6, 3e5, 3e4, 0, 0, 0, 0, 0), strict=True))]
    alone = [tl._contact_moons([p], [s], [SMALL_R])[0] for p, s in zip(pics_s, t, strict=True)]
    check(alone[:2] == [None, None] and all(alone[2:]), "a short lens: on their own, only the two frames in glare have no Moon")
    got = tl._contact_moons(pics_s, t, [SMALL_R] * 8)
    err = [math.hypot(m[0] - c[0], m[1] - c[1]) if m else math.inf for m, c in zip(got, true, strict=True)]
    check(max(err) < 1.0, f"a short lens: every frame placed within 1 px (worst {max(err):.2f})")
    line = tl._moon_line([(k * 1.5, 100 + e, 50 - e) for k, e in enumerate((0.3, -0.4, 0.2, -0.1, 0.35))], -9.0)
    check(line is not None and math.hypot(line[0] - 100, line[1] - 50) < 0.6, f"a still Moon stays still 9 s before the first fit ({line})")
    lone = tl._contact_moons([pics[0], pics[8]], [0.0, 300.0], [R, R])
    check(lone[0] is None and lone[1] is not None, "a drowned frame 5 min from any other is left out")
    print("contact places: " + ("FAILED" if bad else "all passed"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

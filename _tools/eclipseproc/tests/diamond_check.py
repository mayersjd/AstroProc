"""The finished diamond-ring pictures (#1103): diamond.choose, _photo_on_grid and draw, on a drawn second contact.

A corona with streamers, and a photograph of a bead on the Moon's upper left limb with its glare, taken with the
camera turned 1.5 degrees and shifted, its Moon 9 px from where the HDR's stood.

  * the photograph whose ring has the best size is chosen, for each contact, and none when there is no ring;
  * laid on the picture's grid, the bead is at its true angle within 0.3 degrees and 1 px of the Moon's edge;
  * away from the bead the corona is the finished natural look's;
  * the Moon is black there, with no second edge, and the glare falls off with no visible step and no even disc.

Run from the eclipseproc folder:  python tests/diamond_check.py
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
from eclipseproc import diamond, hdr  # noqa: E402
from eclipseproc import render as rd  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

H, W, R = 700, 1000, 180.0
yy, xx = np.indices((H, W), np.float32)
CENTRE = (W / 2, H / 2)
ANGLE = math.radians(222)
BAD = 0


def check(ok, what):
    global BAD
    BAD += not ok
    print(("ok   " if ok else "FAIL ") + what)


def corona(x, y):
    rr, a = np.hypot(x, y), np.arctan2(y, x)
    return 3.0 * np.maximum(rr / R, 0.7) ** -5 * (1 + 0.25 * np.sin(5 * a) + 0.08 * np.sin(23 * a))


def main() -> int:
    row = lambda name, t, sat: {"path": name, "t_rel_s": str(t), "sat_frac": str(sat), "width": "2000", "height": "1400",  # noqa: E731
                                "iso": "100", "exposure_s": "0.01"}
    area = math.pi * (2 * R) ** 2 / (2000 * 1400)                    # the Moon's share of the raw frame
    rows = [row("big.CR2", 0, 0.5 * area), row("good.CR2", 3, 0.012 * area), row("tiny.CR2", 5, 0.002 * area),
            row("none.CR2", 8, 0.0), row("c3.CR2", 200, 0.004 * area), row("c3none.CR2", 199, 0.0)]
    got = {k: v["path"] for k, v in diamond.choose(rows, 100.0, 2 * R).items()}
    check(got == {"C2": "good.CR2", "C3": "c3.CR2"}, f"the best ring for each contact: {got}")
    check(diamond.choose([rows[3], rows[0]], 100.0, 2 * R) == {}, "no picture without a ring, or with one that hides the Moon")

    # the HDR, its Moon at the centre; the photograph's Moon stands 9 px up and to the left on the same grid
    moon = (CENTRE[0] + 9 * math.cos(ANGLE), CENTRE[1] + 9 * math.sin(ANGLE), R)
    sky = corona(xx - CENTRE[0], yy - CENTRE[1])
    rr = np.hypot(xx - CENTRE[0], yy - CENTRE[1])
    hv = (rr > R + 2) & (rr < 2.6 * R)
    pic = np.where(hv, sky, 0)[..., None].repeat(3, -1).astype(np.float32)
    hs = load_config()["hdr"]
    alpha = np.clip((2.5 * R - rr) / (0.5 * R), 0, 1).astype(np.float32)
    params = rd.natural_params(pic, hv, hs, CENTRE, R, {"alpha": alpha})
    natural = rd.apply_natural(pic, params, np.maximum(rr, R + 1)) * alpha[..., None]
    natural = np.clip(natural * (1 + 0.1 * np.sin(9 * np.arctan2(yy - CENTRE[1], xx - CENTRE[0])))[..., None], 0, 1)

    # the photograph: the same scene seen by a camera turned by `turn`, its Moon at `at`
    turn, at = 1.5, (470.0, 380.0)
    a = math.radians(-turn)
    gx, gy = xx - at[0], yy - at[1]                                 # back to the picture's directions from the Moon
    px, py = math.cos(a) * gx - math.sin(a) * gy, math.sin(a) * gx + math.cos(a) * gy
    bead = np.hypot(px - R * math.cos(ANGLE), py - R * math.sin(ANGLE))
    light = corona(px + moon[0] - CENTRE[0], py + moon[1] - CENTRE[1]) * np.clip(np.hypot(px, py) - R + 0.5, 0, 1)
    light = light + 900.0 * (1 + (bead / 5) ** 2) ** -1.2
    raw = np.minimum(light, 60.0) + np.random.default_rng(3).normal(0, 0.02, light.shape)

    def load(_path, _iso, _exp, _cal, split=False, level=False):
        m = np.repeat(np.repeat(raw, 2, 0), 2, 1).astype(np.float32) * 0.01        # counts in the 0.01 s exposure
        return m, (m >= 0.6, np.zeros(m.shape, bool)), {"cfa": [[0, 1], [3, 2]]}, np.minimum(m / 0.6, 1)
    keep, hdr.load_calibrated = hdr.load_calibrated, load
    photo, level, cov = diamond._photo_on_grid(rows[1], None, np.ones(3), at, moon[:2], turn, (H, W))
    hdr.load_calibrated = keep
    y, x = (float(c.mean()) for c in np.nonzero((level > 0.95) & cov))
    ang, dist = math.degrees(math.atan2(y - moon[1], x - moon[0])) % 360, math.hypot(x - moon[0], y - moon[1])
    check(abs(ang - math.degrees(ANGLE)) < 0.3 and abs(dist - R) < 1, f"the bead at {ang:.2f} deg (true {math.degrees(ANGLE):.0f}), {dist - R:+.2f} px from the Moon's edge")
    size = 0.1
    out = diamond.draw(photo, level, cov, pic, hv, alpha, natural, params, CENTRE, R, moon, size)
    lum, want = out.mean(-1), natural.mean(-1)
    bx, by = moon[0] + R * math.cos(ANGLE), moon[1] + R * math.sin(ANGLE)
    d = np.hypot(xx - bx, yy - by)
    dm = np.hypot(xx - moon[0], yy - moon[1]) - R
    far = (d > 1.45 * R) & (dm > 4) & (rr > 1.06 * R) & (rr < 2.4 * R)
    off = np.abs(lum - want)[far]
    check(np.percentile(off, 99) < 0.02, f"away from the bead, the finished corona (99 % within {np.percentile(off, 99):.3f})")
    check(lum[(dm < -2) & (d > 1.0 * R)].max() < 0.02, f"the Moon is black away from the bead ({lum[(dm < -2) & (d > R)].max():.3f})")
    rim = (np.abs(rr - R) < 2.5) & (dm > 4) & (d > 0.3 * R)
    beside = (rr > 1.03 * R) & (rr < 1.06 * R) & (dm > 4) & (d > 0.3 * R)
    check(rim.sum() > 100 and np.percentile(lum[rim], 5) > 0.75 * np.median(lum[beside]), "no dark edge where the HDR's Moon ended")
    check(lum[d < 3].min() > 0.98, f"the bead is white ({lum[d < 3].min():.3f})")
    # along the line outward from the bead: brightness only falls, without a step
    s = np.arange(6, int(1.5 * R))
    p = (bx + s * math.cos(ANGLE), by + s * math.sin(ANGLE))
    v = cv2.remap(cv2.GaussianBlur(lum.astype(np.float32), (0, 0), 1.5), np.float32(p[0])[None], np.float32(p[1])[None], cv2.INTER_LINEAR)[0]
    check(np.abs(np.diff(v)).max() < 0.03, f"the glare falls off smoothly (largest step {np.abs(np.diff(v)).max():.3f} a pixel)")
    fall = [float(np.interp(q * R, s, v)) for q in (0.3, 0.45, 0.6)]
    check(all(a > b + 0.03 for a, b in zip(fall, fall[1:], strict=False)) and fall[0] < 0.9,
          "the glare weakens all the way from the bead, no even disc (" + ", ".join(f"{q:.2f}" for q in fall) + ")")
    print("diamond ring: " + (f"{BAD} FAILED" if BAD else "all passed"))
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())

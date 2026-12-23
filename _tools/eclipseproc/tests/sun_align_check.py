"""The partial phases are stacked on the Sun, not on the moving Moon (#1078): composite._stack_phase.

Drawn frames: the Sun wanders over the sensor and carries a pattern of small dark spots; the Moon moves 14 px
against it over 12 frames, at several phases, clean and with noise a fifth of the Sun's brightness. Told where
the Moon was in each frame, the stack is lined up on the Sun: every frame within 0.35 px of its true place, and
the spots nearly as deep as in one frame. Told nothing (the first pass), it follows the Moon, so the check can
tell the two apart.

The Moon's motion is taken out of its edge too (#1067): on the lit side, 1.5 to 7 px outside the stack's Moon, the
Sun is as bright as in one frame, where the plain average is up to half as bright.

Run from the repository root:  python tests/sun_align_check.py
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import composite as C  # noqa: E402
from eclipseproc import hdr  # noqa: E402

CFA = [[0, 1], [3, 2]]
H, W, LEVEL, SPEED = 700, 1000, 7000.0, 14.0
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
FRAMES: dict = {}


def crescent(sun, moon, r, spots=True):
    ds = np.hypot(xx - sun[0], yy - sun[1])
    d = np.where(ds < r, 1 - 0.6 * (1 - np.sqrt(np.clip(1 - (ds / r) ** 2, 0, 1))), 0).astype(np.float32)
    if spots:
        for k in range(40):
            a, q = 2.399963 * k, 0.85 * r * math.sqrt((k + 0.5) / 40)
            d *= 1 - 0.8 * np.exp(-((xx - sun[0] - q * math.cos(a)) ** 2 + (yy - sun[1] - q * math.sin(a)) ** 2) / 4.5)
    d[np.hypot(xx - sun[0] - moon[0], yy - sun[1] - moon[1]) < moon[2]] = 0
    return cv2.GaussianBlur(d, (0, 0), 0.8)


def load(path, _iso, _exp, _cal):
    """load_calibrated: the half-size picture spread over a mosaic with every colour alike."""
    lum = FRAMES[Path(path).name]
    return np.repeat(np.repeat(lum, 2, 0), 2, 1), np.zeros((2 * H, 2 * W), bool), {"cfa": CFA}


def build(sep, r, noise, n=12):
    """A phase's frames: rows, the Moon in each, the Sun's true place in each."""
    rng, rows, moons, suns = np.random.default_rng(int(100 * sep)), [], [], []
    t0 = dt.datetime(2024, 4, 8, 13, 0)
    for i in range(n):
        sun = (W / 2 + 40 * math.sin(i), H / 2 + 25 * math.cos(1.7 * i))
        u = SPEED * (i / (n - 1) - 0.5)
        moon = (sep * r + 0.8 * u, 0.2 * r + 0.6 * u, 1.04 * r)
        img = crescent(sun, moon, r) * LEVEL + 20
        name = f"f{sep}_{r}_{noise}_{i}.CR2"
        FRAMES[name] = (img + rng.normal(0, noise * LEVEL * math.sqrt(3) / 2, img.shape)).astype(np.float32)
        rows.append({"path": name, "iso": "100", "exposure_s": "1", "_cam": t0 + dt.timedelta(seconds=2 * i)})
        moons.append(moon)
        suns.append(sun)
    return rows, moons, suns


def spot_depth(stack, r, moon):
    """How deep the spots are: the disc's fine detail, away from the limb and every place the Moon was."""
    lum = stack.sum(-1)
    hh = lum.shape[0] / 2
    y, x = np.indices(lum.shape, dtype=np.float32)
    ds = np.hypot(x - hh, y - hh)
    sel = (ds < 0.8 * r) & (np.hypot(x - hh - moon[0], y - hh - moon[1]) > moon[2] + SPEED)
    fine = cv2.GaussianBlur(lum, (0, 0), 1.0) - cv2.GaussianBlur(lum, (0, 0), 6.0)
    return -float(np.percentile(fine[sel], 0.5)) / float(np.median(lum[sel]))


def edge_light(stack, r, moon, truth):
    """The Sun's brightness 1.5 to 7 px outside the Moon at the stack's middle, over what it should be there."""
    hh = stack.shape[0] / 2
    y, x = np.indices(stack.shape[:2], dtype=np.float32)
    dm = np.hypot(x - hh - moon[0], y - hh - moon[1]) - moon[2]
    ang = np.arctan2(y - hh - moon[1], x - hh - moon[0])
    lead = np.cos(ang - math.atan2(0.6, 0.8))                      # in line with the Moon's motion
    sel = (dm > 1.5) & (dm < 7) & (np.hypot(x - hh, y - hh) < 0.9 * r) & (np.abs(lead) > 0.7)
    got, want = stack.sum(-1)[sel] / 3 - 20, truth[sel]
    return float(got.sum() / want.sum()), float((got / want).min())


def main() -> int:
    hdr.load_calibrated = load
    r = 200.0
    half = int(math.ceil(1.12 * r))
    for sep in (0.3, 0.8, 1.3):
        for noise in (0.0, 0.2):
            rows, moons, suns = build(sep, r, noise)
            worst = 0.0
            for row, moon, sun in zip(rows, moons, suns, strict=True):
                # a Moon known only to a constant 2 % of the Sun's radius moves every frame alike
                got = C._sun_in_frame(FRAMES[row["path"]], r, moon)
                assert got is not None, (sep, noise, row["path"])
                worst = max(worst, math.hypot(got[0] - sun[0], got[1] - sun[1]))
            assert worst < 0.35, f"separation {sep}, noise {noise}: a frame {worst:.2f} px off the Sun"
            args = (0, rows, None, r, 1.04, half)
            old, new = C._stack_phase(args), C._stack_phase((*args, moons))
            one = C._stack_phase((0, rows[:1], None, r, 1.04, half))
            assert new["ok"] and len(new["frames"]) == len(rows), new.get("notes")
            mid = moons[len(moons) // 2]
            line = f"separation {sep}, noise {noise}: frames within {worst:.2f} px"
            if noise == 0:
                a, b, c = (spot_depth(x["stack"], r, mid) for x in (one, old, new))
                print(f"{line}; spots {b / a:.2f} of one frame's depth lined up on each other, {c / a:.2f} on the Sun")
                assert c / a > 0.9 and b / a < 0.67, (a, b, c)
                flat = crescent((half, half), (9e3, 9e3, 1.0), r, spots=False)[:2 * half, :2 * half] * LEVEL
                m, s = new["fit"]["moon"], new["fit"]["sun"]
                near = (m["cx"] - s["cx"], m["cy"] - s["cy"], m["r"])
                keep, C._uncover = C._uncover, lambda stack, *_a: stack
                plain = C._stack_phase((*args, moons))
                C._uncover = keep
                (mean0, low0), (mean, low) = (edge_light(x["stack"], r, near, flat) for x in (plain, new))
                print(f"  the Sun beside the Moon: {mean0:.2f} of its brightness averaged, {mean:.2f} corrected")
                assert abs(mean - 1) < 0.06 and mean0 < 0.9, (mean0, low0, mean, low)
            else:
                print(line)
            m, s = new["fit"]["moon"], new["fit"]["sun"]
            mean = np.mean([q[:2] for q in moons], axis=0)
            print(f"  the Moon {math.hypot(m['cx'] - s['cx'] - mean[0], m['cy'] - s['cy'] - mean[1]):.2f} px off")
            assert m and math.hypot(m["cx"] - s["cx"] - mean[0], m["cy"] - s["cy"] - mean[1]) < 0.5, (m, s, mean)
    print("Sun alignment check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

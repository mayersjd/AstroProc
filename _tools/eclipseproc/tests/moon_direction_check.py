"""The Moon's direction over the Sun from the detail next to the limb (#914). The Moon's speed is known from the
ephemeris; its direction, fitted from a few aligned frames, can be tens of degrees off, and the runs placed by
the Moon then drift off the Sun. Fast (about 30 seconds).

Synthetic frames in memory: a corona with fine structure and prominences fixed on the Sun, a Moon crossing it at
a known speed and direction, a field that turns slowly, a mount that drifts, and noise.

Run from the tool's folder:  python tests/moon_direction_check.py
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
from eclipseproc import align, hdr  # noqa: E402

N, R = 760, 240.0                   # the frame and the Moon's radius (px)
SPEED, ANGLE, TURN = 0.11, -146.0, 0.0015        # px/s, degrees (x right, y down), degrees/s
TIMES = np.array([0, 15, 30, 45, 60, 100, 120, 178, 188.0])
C = (N - 1) / 2


def sun(detail: bool) -> np.ndarray:
    """The corona and prominences on the Sun's own grid."""
    rng = np.random.default_rng(914)
    yy, xx = np.mgrid[0:N, 0:N] - C
    r = np.hypot(xx, yy)
    img = 1000.0 * (np.maximum(r, 0.9 * R) / R) ** -6
    if detail:
        rough = cv2.GaussianBlur(rng.normal(0, 1, (N, N)), (0, 0), 3)
        img *= 1 + 0.05 * rough / rough.std()
        for a, h, w in ((10, 14, 7), (75, 18, 9), (165, 8, 12), (250, 7, 6), (320, 9, 5)):
            x, y = (R + 4) * math.cos(math.radians(a)), (R + 4) * math.sin(math.radians(a))
            img += 4000.0 * np.exp(-0.5 * (((xx - x) / w) ** 2 + ((yy - y) / h) ** 2))
    return img


def frames(detail: bool) -> list:
    base = sun(detail)
    rng = np.random.default_rng(1)
    out = []
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float64)
    for i, t in enumerate(TIMES):
        dt = t - TIMES.mean()
        th = math.radians(TURN * dt)
        drift = np.array([5.0 * math.sin(t / 40), 0.03 * dt])                # the mount
        c, s = math.cos(th), math.sin(th)
        m = np.array([[c, -s, C - c * C + s * C + drift[0]], [s, c, C - s * C - c * C + drift[1]]])     # Sun grid -> frame
        v = SPEED * dt * np.array([math.cos(math.radians(ANGLE)), math.sin(math.radians(ANGLE))])
        img = cv2.warpAffine(base, m, (N, N), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        mx, my = m @ np.array([C + v[0], C + v[1], 1.0])
        img[np.hypot(xx - mx, yy - my) < R] = 5.0
        img = cv2.GaussianBlur(img, (0, 0), 1.2) + rng.normal(0, 25.0, img.shape)
        out.append({"lum": img, "moon": (mx, my, R), "t": float(t), "true": m, "run": f"{i + 1:02d}"})
    return out


def direction(fs: list, speed: float = SPEED) -> dict | None:
    return align.limb_direction([align.limb_view(f["lum"], np.zeros((N, N), bool), f["moon"], f["t"]) for f in fs], speed)


def gap(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def check_direction_found() -> None:
    got = direction(frames(True))
    print(f"direction {got['angle_deg']:.1f} deg (true {ANGLE}), field rotation {got['rot_deg_s'] * 1000:.2f} mdeg/s (true "
          f"{TURN * 1000:.2f}); agreement {got['score']:.2f}, best rival {got['rival']:.2f}")
    assert got["clear"] and gap(got["angle_deg"], ANGLE) < 4.0, got
    assert abs(got["rot_deg_s"] - TURN) < 0.0006, got


def check_nothing_claimed_without_detail() -> None:
    got = direction(frames(False))
    print("a smooth corona: " + ("no direction" if got is None else f"agreement {got['score']:.3f}, rival {got['rival']:.3f}, "
                                 f"clear {got['clear']}"))
    assert got is None or not got["clear"], got
    fs = frames(True)
    assert direction(fs[:2]) is None                      # two runs
    assert direction(fs, 0.0) is None                     # no speed
    assert direction(fs, 0.01) is None                    # the Moon hardly moved


def sun_drift(sol: dict, fs: list) -> float:
    """How far (px) points around the limb wander on the solved grid between runs."""
    pts = np.array([[C + 1.05 * R * math.cos(a), C + 1.05 * R * math.sin(a), 1] for a in np.radians(range(0, 360, 45))]).T
    seen = []
    for f in fs:
        inframe = np.vstack([f["true"], [0, 0, 1]]) @ pts
        seen.append((np.linalg.inv(sol["maps"][f["run"]]) @ inframe)[:2])
    seen = np.array(seen)
    return float(np.max(np.hypot(*(seen - seen.mean(axis=0)).transpose(1, 0, 2))))


def check_runs_stay_on_the_sun() -> None:
    """solve() with a wrong direction from its aligned frames, and with the limb's."""
    fs = frames(True)
    rng = np.random.default_rng(3)
    listed = []
    for i, f in enumerate(fs):
        blank = (rng.normal(0, 1, (190, 190)).astype(np.float32), np.ones((190, 190), np.uint8))   # nothing for ECC
        listed.append({"id": f["run"], "run": f["run"], "t": f["t"], "t_eff": 0.001 * 2 ** i, "reg": blank,
                       "moon": {"ok": True, "cx": f["moon"][0], "cy": f["moon"][1], "r": R}})
    wrong = {"clear": True, "angle_deg": ANGLE - 30, "rot_deg_s": 0.0, "runs": 9, "score": 0.0, "rival": 0.0}
    off = {n: sun_drift(align.solve(listed, moon_speed=SPEED, limb=lb), fs) for n, lb in (("wrong", wrong), ("limb", direction(fs)))}
    print(f"features at the limb wander by up to {off['wrong']:.1f} px with the direction 30 deg off, {off['limb']:.2f} px "
          "with the limb's direction")
    assert off["wrong"] > 4.0 and off["limb"] < 1.0, off


def check_no_usable_pixel_by_the_limb() -> None:
    lum = np.ones((600, 800), np.float32)
    assert align.limb_view(lum, np.ones((600, 800), bool), (400, 300, 120.0), 0.0) is None
    fs = frames(True)
    views = [align.limb_view(f["lum"], np.zeros((N, N), bool), f["moon"], f["t"]) for f in fs]
    views[len(views) // 2] = align.limb_view(lum, np.ones((600, 800), bool), (400, 300, 120.0), 0.0)
    got = align.limb_direction(views, SPEED)
    assert got and got["clear"] and gap(got["angle_deg"], ANGLE) < 4.0, got
    print("a frame with no usable pixel by the limb: no view, and the others still find the direction")


def check_same_with_workers() -> None:
    """The directions shared out in a pool give the last digit of the same answer (#1202)."""
    from eclipseproc.workers import pool
    views = [align.limb_view(f["lum"], np.zeros((N, N), bool), f["moon"], f["t"]) for f in frames(True)]
    alone = align.limb_direction(views, SPEED)
    with pool(3) as p:
        shared = align.limb_direction(views, SPEED, run_map=p.map, at_once=3)
    assert shared == alone, (shared, alone)
    print("with 3 workers: the same direction, to the last digit")


def check_setting_and_missing_speed() -> None:
    assert hdr.moon_direction([], {}, None, 2, None) is None
    from eclipseproc import config
    assert config.load_config(None, {})["hdr"]["moon_direction"] == "auto"
    print("no speed: no search; hdr.moon_direction is auto by default")


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"moon direction checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

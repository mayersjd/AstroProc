"""How a run comes into the HDR merge next to its Moon, on synthetic run stacks. Fast.

A long exposure, 20 times better exposed than the run that is already there, starts next to its own Moon. In its
first pixels it reads a few percent off, as real runs do where haze spreads the light: high within a few
pixels, then low, fading out over some 40 px. Neither run is wrong anywhere else. The merge must not draw a thin
arc where the long run comes in (#557), and must still use the long run's low noise further out.

Run from the tool's folder:  python tests/fade_in_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402

N, RM = 1000, 240.0
C = (N / 2, N / 2)
ALPHA, READ = 0.42, 8.0
T_SHORT, T_LONG = 0.0125, 0.25


def scene(work: Path) -> tuple[list, np.ndarray, np.ndarray]:
    """The two runs' files as _stack_run writes them; returns the runs, the true radiance and the radius map."""
    rng = np.random.default_rng(557)
    yy, xx = np.mgrid[0:N, 0:N]
    r = np.hypot(xx - C[0], yy - C[1])
    truth = 12000.0 * (np.maximum(r, 0.8 * RM) / RM) ** -4.0
    runs = []
    # the short run's Moon stands 20 px to the right, so the left limb is clear of it; the long run's covers it
    for key, t, mx in (("01", T_SHORT, 20.0), ("02", T_LONG, -8.0)):
        d = np.hypot(xx - C[0] - mx, yy - C[1]) - RM
        err = 0.05 * np.exp(-np.maximum(d, 0) / 3.0) - 0.05 * np.exp(-np.maximum(d, 0) / 18.0) * (1 - np.exp(-np.maximum(d, 0) / 4.0))
        s = truth * t * (1 + (err if key == "02" else 0))
        count = 10.0 * hdr._smoothstep((d - 4) / 6.0)
        noise = np.sqrt((ALPHA * s + READ ** 2) / np.maximum(count, 0.05))
        stack = s[..., None] + rng.normal(0, 1, (N, N, 3)) * noise[..., None]
        stack[count <= 0] = 0
        for name, a in (("stack", stack), ("count", count), ("level", np.minimum(s / 20000.0, 1.0))):
            np.save(work / f"run_{key}_{name}.npy", a.astype(np.float32))
        runs.append({"key": key, "t_eff": t, "iso": 100})
    return runs, truth, r


def arc_and_noise(rad: np.ndarray, truth: np.ndarray, r: np.ndarray) -> tuple[float, float]:
    """The strongest thin arc at the left limb (percent, against the wider surroundings), and the noise of a
    pixel well past the limb there (percent)."""
    yy, xx = np.mgrid[0:N, 0:N]
    left = np.abs(np.degrees(np.arctan2(yy - C[1], C[0] - xx))) < 25
    q = im_lum(rad) / truth
    radii = np.arange(RM + 2, RM + 90)
    prof = np.array([np.mean(q[left & (np.abs(r - x) < 0.75)]) for x in radii]) * 100
    fine = ndimage.gaussian_filter1d(prof, 1.0) - ndimage.gaussian_filter1d(prof, 9.0)
    out = left & (r > RM + 110) & (r < RM + 160)
    return float(np.abs(fine[3:-10]).max()), float(np.std(q[out]) * 100)


def im_lum(rgb: np.ndarray) -> np.ndarray:
    from eclipseproc import imaging
    return imaging.luminance(rgb)


def check_fade_in() -> None:
    got = {}
    with tempfile.TemporaryDirectory() as td:
        runs, truth, r = scene(Path(td))
        now = hdr.edge_feather
        for p, ramp in (("plain", hdr._smoothstep), ("now", now)):
            hdr.edge_feather = ramp
            try:
                rad, valid = hdr.merge(runs, Path(td), {"01": 1.0, "02": 1.0}, {100: READ}, ALPHA, (N, N), feather_px=96.0)
            finally:
                hdr.edge_feather = now
            assert valid[int(C[1]), int(C[0] - RM - 12)], "the left limb is covered"
            got[p] = arc_and_noise(rad, truth, r)
    print(f"thin arc where the long run comes in: {got['plain'][0]:.2f}% with a plain ramp, {got['now'][0]:.2f}% now; "
          f"noise of a pixel further out {got['plain'][1]:.2f}% and {got['now'][1]:.2f}%")
    assert got["plain"][0] > 0.5, "the scene should show the arc with the plain ramp"
    assert got["now"][0] < 0.5 * got["plain"][0], got
    assert got["now"][1] < 1.05 * got["plain"][1], got


def check_at_the_limb() -> None:
    """Right next to the black Moon every run is a few pixels from its own Moon. There the runs must share the
    work much as with a plain ramp: squaring all the way in would hand the limb to whichever Moon stood a
    pixel or two further away, however noisy that run is."""
    plain, now = hdr._smoothstep, hdr.edge_feather
    near = lambda f: float(f(np.array(4 / 96.0)) / f(np.array(2 / 96.0)))  # noqa: E731
    far = lambda f: float(f(np.array(80 / 96.0)) / f(np.array(24 / 96.0)))  # noqa: E731
    print(f"a run 4 px from its Moon against one 2 px: {near(plain):.1f} times the weight with a plain ramp, "
          f"{near(now):.1f} now (squared all the way: {near(plain) ** 2:.1f})")
    assert near(now) < 1.4 * near(plain), near(now)
    assert far(now) > 0.8 * far(plain) ** 2, far(now)            # further out it is the square
    x = np.linspace(0, 1.5, 400)
    assert now(x)[0] == 0 and now(x)[-1] == 1 and (np.diff(now(x)) >= 0).all()


def main() -> int:
    check_fade_in()
    check_at_the_limb()
    print("fade-in check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

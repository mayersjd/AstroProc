"""The HDR gain fields next to the Moon, on small synthetic run maps. Fast.

Each run of an exposure ladder sees the corona with its own smooth brightness error of a few
percent in patches 50-150 px across (haze, scattered light, flat-field residue), and starts at its
own distance from the Moon: the short runs at the limb, the long ones where they stop saturating,
with the Moon placed a little differently in each. The gain fields have to match the runs where
each one starts, or the merge's edge feather turns the mismatch into thin arcs (issue #557).

Run from the tool's folder:  python tests/gain_limb_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402

N = 256            # small-map size (8 px blocks: about 2000 px at full resolution)
RM = 48.0          # Moon radius in small-map pixels
SAT = 6e3          # full scale
RIM = 1.5          # rim (moon_rim 0.012 of a 1000 px radius, in 8 px blocks)
TAPER = (0.5, 0.85)


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def make_runs(seed: int = 0, err_rms: float = 0.025):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    cx = cy = N / 2
    rs = np.hypot(xx - cx, yy - cy)
    lum = (3e3 * (np.maximum(rs, 1.0) / RM) ** -4.0).astype(np.float32)     # falls 16x per doubling of the radius
    runs, small, small_c, small_l, start = [], {}, {}, {}, {}
    for i in range(5):
        key = f"{i + 1:02d}"
        t = 3.0 ** i / 4000.0
        mx = cx + rng.uniform(-6, 6)                                         # the Moon moves between runs
        my = cy + rng.uniform(-3, 3)
        rm = np.hypot(xx - mx, yy - my)
        level = np.minimum(lum * t * 1000.0 / SAT, 4.0)
        # the run's brightness error: smooth patches 50-150 px across (6-20 blocks)
        e = cv2.GaussianBlur(rng.normal(0, 1, (N, N)).astype(np.float32), (0, 0), 7.0)
        e = 1.0 + err_rms * e / float(e.std())
        sig = lum * t * 1000.0 * e * (1 + rng.normal(0, 0.002, (N, N)))
        frame = np.zeros((N, N), bool)
        ox, oy = rng.integers(4, 12, 2)
        frame[oy:N - 12 + oy // 2, ox:N - 12 + ox // 2] = True              # each run's frame ends a little differently
        cnt = 10.0 * frame * _smooth((rm - RM - 0.5) / RIM) * _smooth((TAPER[1] - level) / (TAPER[1] - TAPER[0]))
        runs.append({"key": key, "t_eff": t})
        small[key] = np.where(cnt > 0, sig, 0).astype(np.float32)
        small_c[key] = cnt.astype(np.float32)
        small_l[key] = np.minimum(level, 1.0).astype(np.float32)
        start[key] = cnt
    return runs, small, small_c, small_l, lum


def limb_mismatch(runs, small, small_c, small_l, gains) -> float:
    """Each run against the shorter runs where it starts (count rising from 0 to 99 % of its full
    count, and 6 blocks beyond): the rms log difference, worst run, in percent."""
    keys = [r["key"] for r in runs]
    t = {r["key"]: r["t_eff"] for r in runs}
    corr = {k: np.log(np.maximum(small[k], 1e-9) / t[k]) + gains[k] for k in keys}
    worst = 0.0
    for i, k in enumerate(keys[1:], 1):
        c = small_c[k]
        ramp = (c > 0.05 * c.max()) & (c < 0.99 * c.max())
        band = cv2.dilate(ramp.astype(np.uint8), np.ones((13, 13), np.uint8)).astype(bool) & (c > 0.05 * c.max())
        acc = np.zeros(c.shape, np.float32)
        n = np.zeros(c.shape, np.float32)
        for j in keys[:i]:
            ok = (small_c[j] >= 0.99 * small_c[j].max()) & (small_l[j] < 0.6)
            acc += np.where(ok, corr[j], 0)
            n += ok
        sel = band & (n > 0) & (small_l[k] < 0.6)
        if sel.sum() < 50:
            continue
        d = (corr[k] - acc / np.maximum(n, 1))[sel]
        worst = max(worst, float(np.sqrt(np.mean((d - np.median(d)) ** 2))) * 100)
    return worst


def check_gain_near_limb() -> None:
    runs, s, c, l_, _ = make_runs()
    factors = {r["key"]: 1.0 for r in runs}
    sigma = 0.08 * RM
    keys = [r["key"] for r in runs]
    none = {k: np.zeros_like(s[k]) for k in keys}
    full, erode = hdr.GAIN_FULL_COUNT, hdr.GAIN_ERODE_MOON_SIDE
    hdr.GAIN_FULL_COUNT, hdr.GAIN_ERODE_MOON_SIDE = 0.99, True
    try:
        g_old, _ = hdr.gain_fields(runs, s, c, l_, factors, "03", sigma, max_level=0.6)
    finally:
        hdr.GAIN_FULL_COUNT, hdr.GAIN_ERODE_MOON_SIDE = full, erode
    g_new, _ = hdr.gain_fields(runs, s, c, l_, factors, "03", sigma, max_level=0.6)
    m0 = limb_mismatch(runs, s, c, l_, none)
    m_old = limb_mismatch(runs, s, c, l_, g_old)
    m_new = limb_mismatch(runs, s, c, l_, g_new)
    print(f"run-to-run mismatch where runs start next to the Moon (rms, worst run): {m0:.2f}% unmatched, "
          f"{m_old:.2f}% measured at 99% count with erosion, {m_new:.2f}% measured up to the Moon")
    assert m0 > 2.0, m0
    assert m_new < 0.75 * m_old and m_new < 1.2, (m_old, m_new)


def check_outer_edges_eroded() -> None:
    """Away from the Moon, the measured area still stops short of the frame border."""
    g = np.zeros((40, 40), bool)
    g[5:35, 5:35] = True
    g[15:25, 15:25] = False                                  # the Moon
    hole = hdr._moon_side_hole(g)
    assert hole[20, 20] and not hole[0, 0] and not hole[10, 10]
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    e = cv2.erode((g | hole).astype(np.uint8), k3).astype(bool) & g
    assert not e[5, 20] and not e[6, 20] and e[7, 20]         # outer edge: eroded 2 px
    assert e[14, 20]                                          # next to the Moon: kept
    print("outer edges eroded, Moon side kept")


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"gain limb checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

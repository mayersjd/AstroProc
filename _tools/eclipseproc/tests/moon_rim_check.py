"""The corona next to each frame's Moon: seeing and the optics blur the Moon's dark edge into it, so it reads
low there. A long run's rim must not outweigh a shorter run that sees the same corona clear of its own Moon,
or the merge draws a thin dark arc along every run's Moon edge. Fast (about 20 seconds).

The frames are made in memory and fed to the real stacking and merging code (hdr._stack_run, hdr.merge), with
hdr.load_calibrated replaced by a function that returns them.

Run from the tool's folder:  python tests/moon_rim_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402
from eclipseproc import imaging as im  # noqa: E402

H, W = 240, 360                 # a strip of the frame across the Moon's edge
RM = 1000.0                     # the Moon's radius (px), as on a 900 mm telescope at full resolution
SIGMA = 0.0035 * RM             # the blur (px), and how far past the fitted radius the Moon's dark edge
EDGE = 0.0035 * RM              # reaches (a Moon fit on the coarse alignment grid can fall short by that much)
CFA = [[0, 1], [3, 2]]          # RGGB
BLACK, WHITE = 2048.0, 16383.0
MARGIN = 4.0                    # hdr.moon_margin_px's default
RUNS = {"01": (1 / 4, 40.0), "02": (1.0, 70.0)}    # key: (exposure s, x of the Moon's edge in the frame)
FRAMES = 4


def sun_centre(edge_x: float) -> tuple[float, float]:
    return edge_x - RM, H / 2


def corona(sx: float) -> np.ndarray:
    """Radiance (ADU/s at ISO 100) falling as r^-3 from a fixed Sun centre; the Sun is 0.97 of the Moon's
    radius, centred where the frame's Moon of the first run is."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    r = np.hypot(xx - (sx - RM), yy - H / 2)
    return 3000.0 * (np.maximum(r, 0.97 * RM) / RM) ** -3


SUN_X = RUNS["01"][1]           # the Sun sits where the first run's Moon does: it doesn't move in the frame
TRUTH = corona(SUN_X)


def frame(te: float, edge_x: float, i: int) -> np.ndarray:
    """One frame's raw mosaic: the corona with the Moon's disk dark, blurred, then exposed."""
    mx = edge_x - RM + 0.5 * i                          # the Moon moves half a pixel between frames
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    sky = np.where(np.hypot(xx - mx, yy - H / 2) < RM + EDGE, 0.0, TRUTH)
    sky = cv2.GaussianBlur(sky, (0, 0), SIGMA, borderType=cv2.BORDER_REFLECT)
    return BLACK + sky * te


def moon_of(edge_x: float, i: int) -> tuple:
    return (edge_x - RM + 0.5 * i, H / 2, RM)


def fake_load(path, iso, exp, cal, split=False, level=False):
    key, i = path.split(":")
    te, edge_x = RUNS[key]
    raw = frame(te, edge_x, int(i)).astype(np.float32)
    meta = {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": (H, W)}
    sat = im.saturation_mosaic(raw, meta)
    img = raw - BLACK
    return img, (sat, np.zeros_like(sat)), meta, im.raw_level(raw, meta)


def merged(work: Path, rim: float) -> np.ndarray:
    hdr.load_calibrated = fake_load
    runs = []
    for key, (te, edge_x) in RUNS.items():
        items = [{"path": f"{key}:{i}", "iso": 100, "exp": te, "m": [[1, 0, 0], [0, 1, 0]],
                  "moon": moon_of(edge_x, i)} for i in range(FRAMES)]
        hdr._stack_run((key, items, None, True, (H, W), 3.0, MARGIN, str(work), 8, (0.5, 0.85), (0.42, 8.0), rim))
        runs.append({"key": key, "iso": 100, "t_eff": te})
    rad, _ = hdr.merge(runs, work, {k: 1.0 for k in RUNS}, {100: 8.0}, 0.42, (H, W), feather_px=48.0)
    return im.luminance(rad)


def arcs(lum: np.ndarray, x_from: int, x_to: int) -> float:
    """The worst deficit (%) against the truth, column by column, between x_from and x_to: the long run's
    rim, where the short run sees the corona clear."""
    blurred = cv2.GaussianBlur(TRUTH, (0, 0), SIGMA, borderType=cv2.BORDER_REFLECT)
    rows = slice(H // 2 - 30, H // 2 + 30)                # where the Moon's edge is nearly straight
    ratio = np.median(lum[rows] / blurred[rows], axis=0)
    return float((1 - ratio[x_from:x_to].min()) * 100)


def check_weight() -> None:
    """The weight is 0 out to the margin, full past the rim, and the rim is a fraction of the Moon's radius."""
    mc = (-RM + 40.0, H / 2, RM)
    wgt = hdr.moon_rim_weight((H, W), mc, MARGIN, 0.012)
    row = wgt[H // 2]
    assert row[int(40 + MARGIN)] == 0.0, row[int(40 + MARGIN)]
    assert row[int(40 + MARGIN + 0.012 * RM) + 1] == 1.0
    assert 0 < row[int(40 + MARGIN + 0.006 * RM)] < 1
    assert hdr.moon_rim_weight((H, W), mc, MARGIN, 0.0) is None
    small = hdr.moon_rim_weight((H, W), (-60.0, H / 2, 100.0), MARGIN, 0.012)   # rim at least 2 px
    assert 0 < small[H // 2, 45] < 1, small[H // 2, 45]
    print("rim weight: 0 to the margin, full past the rim, at least 2 px wide")


def main() -> int:
    check_weight()
    # The rim weight by itself: a run now also fades in more gently from its edges (#557, fade_in_check), which
    # hides most of this deficit in a scene with one run clear of the Moon.
    hdr.edge_feather = hdr._smoothstep
    edge_short, edge_long = RUNS["01"][1], RUNS["02"][1]
    x_from, x_to = int(edge_long + MARGIN + 2), int(edge_long + 60)
    # Without the rim weight, and without the merge's speckle weight (#556). Next to the long run's moving
    # Moon the speckle measure sees only lopsided smoothing windows, which it leaves out (#869), so with
    # the speckle weight alone the deficit must be the same.
    tol, hdr.NOISE_EXCESS_TOL = hdr.NOISE_EXCESS_TOL, float("inf")
    try:
        with tempfile.TemporaryDirectory() as td:
            old = arcs(merged(Path(td), 0.0), x_from, x_to)
    finally:
        hdr.NOISE_EXCESS_TOL = tol
    with tempfile.TemporaryDirectory() as td:
        speckle_only = arcs(merged(Path(td), 0.0), x_from, x_to)
    with tempfile.TemporaryDirectory() as td:
        lum = merged(Path(td), 0.012)
    new = arcs(lum, x_from, x_to)
    print(f"the long run's Moon rim in the merge: deficit {old:.2f}% without the rim weight, {new:.2f}% with it "
          f"({speckle_only:.2f}% with the speckle weight alone)")
    assert old > 2.0, old              # the effect is there to remove
    assert abs(speckle_only - old) < 0.05, (speckle_only, old)   # the Moon's edge isn't taken as speckle
    assert new < 0.7 and new < old / 4, new
    # where only the short run sees the corona (inside its rim too), the corona is kept, not cut out
    only = lum[H // 2 - 30:H // 2 + 30, int(edge_short + MARGIN + 1):int(edge_long)]
    assert (only > 0).all(), "a hole next to the Moon"
    print("next to the Moon, where only one run sees the corona, it is kept")
    print("moon rim check passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The picture of each run's brightness correction (#893): the colors, the shared scale and the areas with no
data, from correction maps with known values. Fast (a second).

Run from the tool's folder:  python tests/matching_picture_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import render  # noqa: E402
from astrocore import layout  # noqa: E402

H, W = 160, 240


def check_tile_colors() -> None:
    g = np.log1p(np.array([[0.10, 0.0, -0.10, 0.30, 0.05]]))
    t = render.matching_tile(g, np.array([[True, True, True, False, True]]), 10)
    assert tuple(t[0, 0]) == render.MATCH_BLUE and tuple(t[0, 2]) == render.MATCH_RED, t
    assert tuple(t[0, 1]) == render.MATCH_MID and tuple(t[0, 3]) == render.MATCH_NONE, t
    half = (np.array(render.MATCH_BLUE) + np.array(render.MATCH_MID)) / 2
    assert np.abs(t[0, 4] - half).max() <= 1, t
    print("+10 % blue, 0 near white, -10 % red, no data gray, +5 % half way")


def check_scale() -> None:
    cover = {"a": np.ones((H, W), bool), "b": np.zeros((H, W), bool)}
    cover["b"][:, : W // 2] = True
    b = np.zeros((H, W))
    b[:, W // 2:] = np.log(3.0)                          # huge, but where the run has no data: doesn't count
    assert render.matching_scale({"a": np.full((H, W), np.log(1.12)), "b": b}, cover) == 15
    assert render.matching_scale({"a": np.zeros((H, W)), "b": b * 0}, cover) == 1
    print("the scale holds the largest correction where runs have data: 12 % gives a 15 % scale")


def check_picture() -> None:
    runs = [{"key": f"{i:02d}", "exp": e, "iso": 100} for i, e in enumerate((1 / 4000, 1 / 60, 0.8, 1.0, 1 / 100), 1)]
    x = np.linspace(-1, 1, W)[None].repeat(H, 0)
    gains = {r["key"]: np.log1p(0.02 * (i - 1) * x) for i, r in enumerate(runs)}
    counts = {r["key"]: np.where(np.hypot(*np.mgrid[-80:80, -120:120]) > 40, 10.0, 0.0) for r in runs}
    with tempfile.TemporaryDirectory() as td:
        p = layout.to(Path(td) / "K\u00f6rrektur", "brightness_matching.jpg")     # a folder name outside ASCII, as on Windows
        assert render.matching_picture(runs, gains, counts, p)
        with Image.open(p) as im:
            a = np.asarray(im.convert("RGB")).astype(int)
        assert render.matching_picture(runs, {}, counts, p) is None
    assert a.shape[1] == 16 + 4 * (480 + 16) and a.shape[0] > 2 * 320, a.shape
    # run 05 (first tile of the second row): red on its left, blue on its right, gray in the middle
    y = 64 + (320 + 48 + 16) + 48 + 160
    left, mid, right = a[y, 16 + 20], a[y, 16 + 240], a[y, 16 + 460]
    assert left[0] > left[2] + 60 and right[2] > right[0] + 60, (left, right)
    assert np.abs(mid - np.array(render.MATCH_NONE)).max() < 12, mid
    print("five runs in two rows: run 05 red to blue across, the Moon gray; no corrections, no picture")


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"matching picture checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

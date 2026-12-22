"""The star count that frames are graded on: every star in the frame, not only the ones measured (#909)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import frames as F  # noqa: E402
from astrocore import inventory as INV  # noqa: E402
from astrocore import stars as S  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

H, W, NOISE = 1200, 1600, 5.0


def field(n=2000, seed=1):
    """A field of n stars on a jittered grid, so that they don't run together, with the usual spread of brightness."""
    rng = np.random.default_rng(seed)
    side = int(np.sqrt(H * W / n))
    gx, gy = np.meshgrid(np.arange(side // 2 + 6, W - 12, side), np.arange(side // 2 + 6, H - 12, side))
    x = gx.ravel() + rng.uniform(-side / 5, side / 5, gx.size)
    y = gy.ravel() + rng.uniform(-side / 5, side / 5, gy.size)
    return x, y, 60.0 * (rng.pareto(1.0, x.size) + 1).clip(max=200)


def draw(stars, light=1.0, seed=2):
    x, y, peak = stars
    img = np.zeros((H, W))
    yy, xx = np.mgrid[-6:7, -6:7]
    for a, b, p in zip(x, y, peak, strict=True):
        i, j = int(round(b)), int(round(a))
        img[i - 6:i + 7, j - 6:j + 7] += light * p * np.exp(-((xx - a + j) ** 2 + (yy - b + i) ** 2) / (2 * 1.5 ** 2))
    return img + 100 + np.random.default_rng(seed).normal(0, NOISE, img.shape)


@pytest.fixture(scope="module")
def stars():
    return field()


def test_found_counts_past_the_cap(stars):
    img = draw(stars)
    every = S.detect(img, max_stars=100000)
    capped = S.detect(img, max_stars=400)
    assert every["count"] == every["found"] > 0.9 * len(stars[0]) > 1500
    assert capped["count"] == len(capped["x"]) == 400
    assert capped["found"] == pytest.approx(every["count"], rel=0.05)
    assert S.detect(np.random.default_rng(1).normal(0, 1, (200, 200)) * 0, max_stars=5)["found"] == 0


def test_a_frame_that_lost_most_of_its_stars_is_rejected(stars):
    """Dimmed until about 40 % of its stars are left, still far more than the 400 that are measured."""
    meta = {"black": [100.0] * 4, "clip": 65535.0, "cfa": np.array([[0, 1], [3, 2]])}

    def frame(name, light, seed):
        mosaic = np.repeat(np.repeat(draw(stars, light, seed), 2, 0), 2, 1).astype(np.float32)
        got, _ = F.analyze(mosaic, meta)
        return INV.Frame(path=name, auto_class="light", stars=got["stars"], fwhm_px=got["fwhm_px"], elong=got["elong"],
                         sky=got["sky"]), got["stars"]
    clear = [frame(f"clear{i}", 1.0, 10 + i) for i in range(4)]
    dim = frame("dim", 0.11, 20)
    assert dim[1] > 400 and 0.3 < dim[1] / clear[0][1] < 0.5, (dim[1], clear[0][1])
    fs = [c[0] for c in clear] + [dim[0]]
    INV.grade_group(fs, DEFAULTS["inventory"])
    assert [f.auto_class for f in fs] == ["light"] * 4 + ["reject"] and "few stars" in fs[-1].quality

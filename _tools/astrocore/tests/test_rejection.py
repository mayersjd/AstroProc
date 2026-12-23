"""stack.rejection (#204): Winsorized sigma clipping and generalized ESD next to the default leave-one-out sigma
clipping, on made-up frames with a satellite trail, hot pixels and cosmic rays."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import stack as S  # noqa: E402

H, W = 60, 80
SKY = 2000.0
NOISE = 20.0


def _scene(i):
    """Frame i: the same sky with its own noise; frame 2 has a satellite trail, frame 5 a cosmic ray, frames 1 and 7
    a hot pixel each (where the others have plain sky)."""
    rng = np.random.default_rng(100 + i)
    img = rng.normal(SKY, NOISE, (H, W))
    if i == 2:
        for x in range(W):
            img[int(10 + 0.4 * x), x] += 3000                        # a trail, all across
    if i == 5:
        img[40, 50] += 5000                                          # a cosmic ray
    if i in (1, 7):
        img[20 + i, 30] += 1500                                      # a hot pixel the dithering moved
    return img


def _fake_load(path, group, cal_dir, pattern=None, deband=False):
    i = int(Path(path).stem.split("_")[1])
    mosaic = np.clip(_scene(i), 0, 60000).astype(np.uint16)
    return mosaic, {"black": [0], "clip": 65000, "cfa": None}, mosaic.astype(np.float32) / 1000, np.ones((H, W), bool)


class _Threads(ThreadPoolExecutor):
    def __init__(self, max_workers, threads=None):
        super().__init__(max_workers)


class _Rep:
    def progress(self, *a, **k):
        pass


def _frames(n):
    return [{"path": f"/x/f_{i}.fit", "m": [[1.0, 0, 0], [0, 1.0, 0]], "k": 1.0, "bg": [0.0] * 3, "w": 1.0,
             "noise_norm": NOISE / 1000} for i in range(n)]


def _stack(monkeypatch, tmp_path, n, method, bands=1):
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: None)
    monkeypatch.setattr(S._workers, "pool", _Threads)
    monkeypatch.setattr(S, "demosaic", lambda img, cfa: np.repeat(img.astype(np.float32)[..., None], 3, axis=2))
    job = {"group": "g", "cal_dir": "/x", "shape": [H, W], "ref_bg": [0.0] * 3, "sat_level": 0.99, "interp": "linear",
           "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False, "small_maps": False,
           "rejection": method}
    return S.two_pass(S.accumulate, S.split_frames(_frames(n)), job, (H, W), bands, tmp_path, _Rep(), "g",
                      keep=("sw", "ncount"), workers=2)


@pytest.mark.parametrize("method", ["sigma", "winsorized", "esd"])
@pytest.mark.parametrize("n", [8, 25])
def test_each_method_takes_out_the_trail_the_ray_and_the_hot_pixels(monkeypatch, tmp_path, method, n):
    r = _stack(monkeypatch, tmp_path, n, method)
    st, nrej = r["stack"][..., 0] * 1000, r["nrej"]
    trail = [(int(10 + 0.4 * x), x) for x in range(W)]
    worst = max(abs(st[y, x] - SKY) for y, x in trail + [(40, 50), (21, 30), (27, 30)])
    assert worst < 5 * NOISE / np.sqrt(n - 1) + 5, (method, worst)
    assert all(nrej[y, x] >= 1 for y, x in trail[:-1]) and nrej[40, 50] >= 1
    clean = np.ones((H, W), bool)
    for y, x in trail + [(40, 50), (21, 30), (27, 30)]:
        clean[y, x] = False
    # the plain sky: few values rejected (normal noise at 3 sigma, three colours tested together)
    assert nrej[clean].sum() / (clean.sum() * n) < 0.003, (method, nrej[clean].sum())


@pytest.mark.parametrize("method", ["winsorized", "esd"])
def test_bands_give_the_same_stack(monkeypatch, tmp_path, method):
    one = _stack(monkeypatch, tmp_path, 8, method, bands=1)
    three = _stack(monkeypatch, tmp_path, 8, method, bands=3)
    assert np.allclose(one["stack"], three["stack"], atol=1e-6) and np.array_equal(one["nrej"], three["nrej"])


def test_esd_in_rows_at_a_time_is_the_same(monkeypatch, tmp_path):
    whole = _stack(monkeypatch, tmp_path, 8, "esd")
    monkeypatch.setattr(S, "ESD_BAND_BYTES", 8 * W * 12 * 7)            # 7 rows at a time
    parts = _stack(monkeypatch, tmp_path, 8, "esd")
    assert np.array_equal(whole["stack"], parts["stack"]) and np.array_equal(whole["nrej"], parts["nrej"])


def test_esd_finds_two_outliers_where_one_hides_the_other():
    """Two equal outliers in 8 values: a test of the furthest alone (Grubbs) sees too wide a spread; ESD removes one
    and finds both."""
    rng = np.random.default_rng(3)
    v = rng.normal(100, 1, (8, 1, 1, 3)).astype(np.float32)
    v[2] += 40
    v[6] += 40
    mean, nrej = S.esd_combine(v, np.ones(8), np.full(8, 0.1, np.float32), 3.0, 5)
    assert nrej[0, 0] == 2 and abs(mean[0, 0, 0] - 100) < 1.5


def test_esd_rejects_nothing_below_min_clip_frames_and_skips_missing_values():
    v = np.full((6, 1, 2, 3), 100, np.float32)
    v[:, 0, 0] += np.arange(6)[:, None] * 0.1
    v[0, 0, 0] = 900                                              # an outlier, but only 4 frames have this pixel
    v[4:, 0, 0] = np.nan
    v[:, 0, 1] += np.random.default_rng(1).normal(0, 1, (6, 3))
    mean, nrej = S.esd_combine(v, np.ones(6), np.full(6, 0.1, np.float32), 3.0, 5)
    assert nrej[0, 0] == 0 and abs(mean[0, 0, 0] - np.mean([900, 100.1, 100.2, 100.3])) < 1e-3
    assert nrej[0, 1] == 0


def test_the_plan():
    assert S.rejection_plan(10, {}, None) == {"asked": "sigma", "method": "sigma"}
    assert S.rejection_plan(10, {"rejection": "auto"}, None)["method"] == "esd"
    assert S.rejection_plan(S.AUTO_ESD_MAX_FRAMES + 1, {"rejection": "auto"}, None)["method"] == "winsorized"
    p = S.rejection_plan(10, {"rejection": "winsorized"}, 2.0)
    assert p["method"] == "sigma" and p["asked"] == "winsorized" and "drizzle" in p["note"]
    with pytest.raises(ValueError):
        S.rejection_plan(10, {"rejection": "linear"}, None)

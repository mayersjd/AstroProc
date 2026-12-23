"""stack.measure_pattern in several threads: the same pattern whatever their number, and numpy's median."""
import threading
import warnings

import cv2
import numpy as np
import pytest

from astrocore import resources
from astrocore import stack as S
from astrocore import workers as W

H, W_ = 180, 260
CFA = [[0, 1], [3, 2]]
N = 14


class _Rep:
    def progress(self, *a, **k):
        pass

    info = warning = progress


class _InProcess:
    def __init__(self, max_workers=None, threads=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future
        f = Future()
        f.set_result(fn(*args))
        return f


def _night():
    """Frames of a star field that drifts over a sensor with a pattern of its own: {path: (image, mask)}."""
    rng = np.random.default_rng(21)
    sensor = rng.normal(0, 4, (H, W_)).astype(np.float32)
    yy, xx = np.mgrid[:H, :W_]
    stars = [(rng.uniform(0, W_), rng.uniform(0, H), rng.uniform(200, 3000)) for _ in range(25)]
    lens = {"degree": 3, "centre": [W_ / 2, H / 2], "scale": W_ / 2, "x": [0.0, 0.4, 0, 0.3, 0, 0.2, 0, 0.5, 0, 0.1],
            "y": [0.0, 0.2, 0, 0.1, 0, 0.3, 0, 0.4, 0, 0.2]}
    data, frames = {}, []
    for i in range(N):
        dx, dy = (i * 7) % 40 + 0.3, (i * 5) % 30 + 0.6
        img = 500 + 3 * i + sensor + rng.normal(0, 5, (H, W_))
        for x, y, a in stars:
            img += a * np.exp(-((xx - x + dx) ** 2 + (yy - y + dy) ** 2) / 6)
        mask = None if i % 3 == 0 else rng.random((H, W_)) > 0.01
        p = f"/x/f_{i:02d}.cr2"
        data[p] = img.astype(np.float16), mask
        frames.append({"path": p, "m": [[1, 0.001, dx], [-0.001, 1, dy]], "k": 1 + 0.01 * i, "bg": [500.0 + 3 * i] * 3,
                       "lens": lens if i % 2 else None})
    return data, frames, sensor


_DATA, _FRAMES, _SENSOR = _night()


def _give(path):
    img, mask = _DATA[path]
    return path, img, mask


def _pattern(monkeypatch, threads, **k):
    monkeypatch.setattr(S._workers, "pool", _InProcess)
    ss = {"pattern_frames": 24, "pattern_min_frames": 5, "workers": threads}
    pat, info = S.measure_pattern(_FRAMES, "g", "/x", (H, W_), [500.0] * 3, CFA, ss, 1, _Rep(),
                                  load=lambda f: (_give, (f["path"],)), **k)
    assert info["used"] and info["frames"] == N
    return pat


@pytest.mark.parametrize("overflow_nan", [True, False])
def test_the_pattern_does_not_depend_on_the_threads(monkeypatch, overflow_nan):
    one = _pattern(monkeypatch, 1, overflow_nan=overflow_nan)
    inner = slice(20, -40), slice(20, -50)
    assert np.corrcoef(one[inner].ravel(), _SENSOR[inner].ravel())[0, 1] > 0.85          # and it is the sensor's
    for n in (2, 5, 16):
        np.testing.assert_array_equal(_pattern(monkeypatch, n, overflow_nan=overflow_nan), one)


def test_nor_on_how_many_threads_opencv_has(monkeypatch):
    before = cv2.getNumThreads()
    try:
        got = []
        for n in (1, 4):
            cv2.setNumThreads(n)
            got.append(_pattern(monkeypatch, 3))
            assert cv2.getNumThreads() == n                  # put back afterwards
    finally:
        cv2.setNumThreads(before)
    np.testing.assert_array_equal(*got)


def test_opencvs_threads_come_back_after_a_failure():
    before = cv2.getNumThreads()
    with pytest.raises(ZeroDivisionError), W.one_cv_thread():
        assert cv2.getNumThreads() == 1
        raise ZeroDivisionError
    assert cv2.getNumThreads() == before


def test_the_median_is_numpys():
    rng = np.random.default_rng(8)
    x = rng.normal(0, 3, (9, 40, 50)).astype(np.float32)
    x[rng.random(x.shape) < 0.3] = np.nan
    x[:, 3, 4] = np.nan                                      # no frame has this pixel
    x[1:, 5, 6] = np.nan                                     # one has this one
    x[rng.random(x.shape) < 0.05] = np.inf
    x[rng.random(x.shape) < 0.05] = -np.inf
    x[:, 7] = np.round(x[:, 7])                              # many equal values
    for v in (x, x[:8], x[:1]):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            want = np.nanmedian(v, axis=0)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            got = S.nanmedian0(v)
        assert got.dtype == np.float32
        np.testing.assert_array_equal(got, want)


def test_a_threads_error_reaches_the_caller():
    def rows(r):
        raise ValueError("no")
    with W.threads(3) as pool, pytest.raises(ValueError):
        list(pool.map(rows, range(5)))


def test_threads_fit_in_the_free_memory(monkeypatch):
    px = 24_000_000
    monkeypatch.setattr(resources, "cores_to_use", lambda: 28)
    monkeypatch.setattr(resources, "total_ram", lambda: 32e9)
    each = resources.BYTES_PER_PX["pattern_thread"] * px
    for avail in (4e9, 10e9, 30e9):
        monkeypatch.setattr(resources, "available_ram", lambda a=avail: a)
        n = S._pattern_threads(px, 24, 0, "g", _Rep())
        assert 1 <= n <= 24
        assert n == 1 or resources.PARENT_PER_PX["pattern_sky"] * px + n * each <= resources.memory_to_use(avail)
    assert n > 10
    assert S._pattern_threads(px, 24, 3, "g", _Rep()) == 3   # --workers


def test_the_threads_are_below_normal_priority_and_the_program_is_not():
    import os
    import sys
    if not sys.platform.startswith("linux"):
        print("SKIP: a thread's priority is read here on Linux only")
        return

    def mine():
        return os.getpriority(os.PRIO_PROCESS, threading.get_native_id())
    before = mine()
    with W.threads(2) as pool:
        assert pool.submit(mine).result() == max(5, before)
    assert mine() == before

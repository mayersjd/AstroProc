"""Stacking in bands of rows (so a large sensor fits in memory): the shared pieces, and deepskyproc's
stack in bands giving exactly the whole-frame result."""
import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import resources as R  # noqa: E402
from astrocore import stack as S  # noqa: E402

H, W = 300, 420


def _fake_load(path, group, cal_dir, pattern=None, deband=False):
    """A made-up calibrated frame: stars (some saturated) on a sky, a vignetted corner."""
    i = int(Path(path).stem.split("_")[1])
    mosaic = np.random.default_rng(i).normal(2000, 40, (H, W))
    yy, xx = np.mgrid[0:H, 0:W]
    for x, y in np.random.default_rng(99).uniform([10, 10], [W - 10, H - 10], (25, 2)):
        mosaic += 14000 * np.exp(-((xx - x - 1.3 * i) ** 2 + (yy - y + 0.7 * i) ** 2) / 4.0)
    mosaic = np.clip(mosaic, 0, 15000).astype(np.uint16)
    mask = np.ones((H, W), bool)
    mask[:12, :30] = False
    return mosaic, {"black": [1024], "clip": 15000, "cfa": [[0, 1], [3, 2]]}, mosaic.astype(np.float32) / 1000, mask


_TP = np.clip(np.random.default_rng(5).random((H // 8, W // 8)) + 0.5, 0, 1).astype(np.float32)


def _frames(n=6):
    out = []
    for i in range(n):
        th = 0.002 * i
        out.append({"path": f"/x/f_{i}.cr2", "m": [[np.cos(th), -np.sin(th), 1.3 * i + 0.37],
                                                   [np.sin(th), np.cos(th), -0.7 * i + 0.21]],
                    "k": 1.0 + 0.01 * i, "bg": [0.1] * 3, "w": 1.0 - 0.05 * i, "noise_norm": 0.01})
    return out


def _job(frames, interp, rows, pas, files=None, small=True):
    return {"group": "g", "cal_dir": "/x", "shape": [H, W], "ref_bg": [0.1] * 3, "sat_level": 0.9,
            "interp": interp, "clip_sigma": 3.0, "min_clip_frames": 3, "pattern": None, "deband": False,
            "pass": pas, "frames": frames, "rows": list(rows), "small_maps": small, **(files or {})}


def _save(tmp_path, tag, r):
    files = {}
    for k in ("sw", "swx", "swx2"):
        files[f"{k}_file"] = str(tmp_path / f"{tag}_{k}.npy")
        np.save(files[f"{k}_file"], r[k])
    files["n_file"] = str(tmp_path / f"{tag}_n.npy")
    np.save(files["n_file"], r["ncount"])
    return files


@pytest.mark.parametrize("interp", ["lanczos", "linear"])
def test_deepsky_bands_equal_the_whole_frame(monkeypatch, tmp_path, interp):
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: _TP)
    frames = _frames()
    whole = S.accumulate(_job(frames, interp, (0, H), 1))
    whole2 = S.accumulate(_job(frames, interp, (0, H), 2, _save(tmp_path, "w", whole)))
    bands = S.band_rows(H, 4)
    assert len(bands) == 4 and bands[0][0] == 0 and bands[-1][1] == H
    for bi, (y0, y1) in enumerate(bands):
        part = S.accumulate(_job(frames, interp, (y0, y1), 1, small=bi == 0))
        for k in ("sw", "swx", "swx2", "swsat", "swcov", "ncount"):
            assert np.array_equal(part[k], whole[k][y0:y1]), (k, y0)
        if bi == 0:
            assert np.array_equal(part["swtp"], whole["swtp"])          # the whole frame's small map
        else:
            assert part["swtp"] is None
        p2 = S.accumulate(_job(frames, interp, (y0, y1), 2, _save(tmp_path, f"b{bi}", part)))
        for k in ("sw", "swx", "nrej"):
            assert np.array_equal(p2[k], whole2[k][y0:y1]), (k, y0)
    assert whole["swsat"].any() and whole2["nrej"].sum() >= 0


def test_warp_rows_and_mask_rows_equal_the_whole_warp():
    rng = np.random.default_rng(1)
    img = rng.random((H, W, 3)).astype(np.float32)
    mask = rng.random((H, W)) > 0.3
    m = np.array([[0.9999, -0.012, 3.37], [0.012, 0.9999, -2.21]])
    for interp in ("lanczos", "cubic", "linear"):
        full = S.warp(img, m, (H, W), interp)
        for y0, y1 in ((0, 100), (100, 211), (211, H)):
            assert np.array_equal(S.warp_rows(img, m, (H, W), y0, y1, interp), full[y0:y1]), (interp, y0)
    fm = S.warp_mask(mask, m, (H, W)) > 0.999
    assert np.array_equal(S.mask_rows(mask, m, (H, W), 100, 211, 0.999), fm[100:211])


def test_add_sums_in_place():
    rng = np.random.default_rng(0)
    a = {"sw": rng.random((4, 5)).astype(np.float32), "x": None,
         "anim": {0: (np.ones((2, 2, 3)), np.ones((2, 2)))}}
    b = {"sw": rng.random((4, 5)).astype(np.float32), "x": np.ones(3),
         "anim": {0: (np.ones((2, 2, 3)), np.ones((2, 2))), 1: (np.zeros((2, 2, 3)), np.zeros((2, 2)))}}
    want = a["sw"] + b["sw"]
    tot = S.add_sums(copy.deepcopy(a), b)
    assert np.array_equal(tot["sw"], want) and set(tot["anim"]) == {0, 1} and (tot["anim"][0][0] == 2).all()
    assert np.array_equal(tot["x"], np.ones(3))
    assert S.band_rows(1000, 3) == [(0, 333), (333, 667), (667, 1000)] and len(S.band_rows(100, 64)) == 1


def test_plan_bands_from_memory():
    model = S.STACK_MEMORY
    px = 61_000_000                                      # a 61-megapixel sensor
    per1, parent1 = R.band_memory(px, 1, model)
    assert R.plan_bands("auto", px, model, 2 * (per1 + parent1)) == 1        # plenty of memory: whole frames
    avail = 16e9
    assert per1 + parent1 > 0.85 * avail                                     # one worker doesn't fit whole
    b = R.plan_bands("auto", px, model, avail)
    assert 1 < b < R.MAX_BANDS and sum(R.band_memory(px, b, model)) <= 0.85 * avail
    assert sum(R.band_memory(px, b - 1, model)) > 0.85 * avail              # the fewest bands that fit
    nb = R.plan_bands("auto", px, model, 1e9)                                # can't fit: the fewest bands
    least = sum(R.band_memory(px, R.MAX_BANDS, model))                       # within 5 % of the least
    assert 1 < nb < R.MAX_BANDS and sum(R.band_memory(px, nb, model)) <= 1.05 * least
    assert sum(R.band_memory(px, nb - 1, model)) > 1.05 * least
    assert R.plan_bands(3, px, model, 1e12) == 3 and R.plan_bands("1", px, model, 1e3) == 1
    assert R.plan_bands("auto", px, model, None) == 1                        # free memory unknown
    assert R.band_workers(2, px, b, model, 3, 1e9) == 2                     # the setting wins


def test_stack_plan_whole_frames_unchanged_and_bands_reported():
    class Rep:
        def __init__(self):
            self.msgs = []

        def info(self, m):
            self.msgs.append(("info", m))

        def warning(self, m):
            self.msgs.append(("warning", m))
    px = 18_000_000
    rep = Rep()
    assert R.stack_plan("auto", 0, px, S.STACK_MEMORY, "stack_double", 3, rep, avail=64e9) == \
        (1, R.plan("stack_double", px, 0, cap=3, parent_bytes=R.PARENT_PER_PX["stack_double"] * px, avail=64e9))
    rep = Rep()
    bands, workers = R.stack_plan("auto", 0, 61_000_000, S.STACK_MEMORY, "stack_double", 3, rep, avail=16e9)
    assert bands > 1 and workers >= 1 and any("bands of rows" in m for _, m in rep.msgs)


def test_parts_depend_on_the_frames_alone():
    frames = [{"path": str(i)} for i in range(246)]
    for n in (1, 2, 5, 11, 41, 100, 246):
        parts = S.split_frames(frames[:n])
        assert 1 <= len(parts) <= min(n, S.MAX_PARTS) and all(parts)
        assert sorted(f["path"] for p in parts for f in p) == sorted(f["path"] for f in frames[:n])
    assert [len(S.split_frames(frames[:n])) for n in (1, 5, 11, 41, 246)] == [1, 3, 5, 9, 16]


@pytest.mark.parametrize("bands", [1, 3])
def test_the_stack_is_the_same_for_any_number_of_workers(monkeypatch, tmp_path, bands):
    """Bit for bit: how many workers a computer has room for must not change the picture."""
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: _TP)
    monkeypatch.setattr(S._workers, "pool", _Threads)            # the made-up frames live in this process
    frames = _frames(12)
    job = {k: v for k, v in _job([], "lanczos", (0, H), 1).items() if k not in ("pass", "frames", "rows")}

    class Rep:
        def progress(self, *a, **k):
            pass

    def run(workers):
        _Threads.asked.clear()
        r = S.two_pass(S.accumulate, S.split_frames(frames), {**job, "precision": "single"}, (H, W), bands, tmp_path,
                       Rep(), "g", keep=("sw", "ncount"), first_keys=("swtp",), workers=workers)
        assert set(_Threads.asked) == {min(workers, 5)}
        return r
    one = run(1)
    for workers in (2, 3, 5, 28):
        more = run(workers)
        assert all(np.array_equal(one[k], more[k]) for k in one), workers


class _Threads(ThreadPoolExecutor):
    """The pool's stand-in: threads, so patched functions are seen."""
    asked: list = []

    def __init__(self, max_workers, threads=None):
        self.asked.append(max_workers)
        super().__init__(max_workers)


def test_no_more_results_are_held_than_there_are_workers():
    """in_order hands results over in the jobs' order, with at most `window` jobs under way or waiting."""
    import threading
    import time
    lock, open_, most, got = threading.Lock(), [0], [0], []

    def work(i):
        time.sleep(0.02 if i % 3 == 0 else 0)                    # some finish out of turn
        return i

    class Counting(ThreadPoolExecutor):
        def submit(self, fn, *a):
            with lock:
                open_[0] += 1
                most[0] = max(most[0], open_[0])
            return super().submit(fn, *a)

    def take(r):
        with lock:
            open_[0] -= 1
        got.append(r)
    with Counting(4) as pool:
        S.in_order(pool, work, list(range(30)), 4, take)
    assert got == list(range(30)) and most[0] == 4

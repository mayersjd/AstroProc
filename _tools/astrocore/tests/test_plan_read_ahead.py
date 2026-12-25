"""The calibration plan reads the calibration frames it will judge ahead, a frame each in a pool of workers (#1203):
the plan is the same as with one worker, each frame is read once, and a frame the dry pass missed is still read."""
import copy
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import calib_library as CL  # noqa: E402
from astrocore import inventory as INV  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

NIGHT = "2024-03-01"
H, W = 20, 30


class Rep:
    def progress(self, *a, **k):
        pass

    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass


def _vignetting(strength):
    yy, xx = np.mgrid[:H, :W]
    rr = np.hypot(xx - W / 2, yy - H / 2) / (np.hypot(W, H) / 2)
    return (1 - strength * rr ** 2).astype(np.float64)


def _small(key):
    """A calibration frame's small version, made up from its name: flats whose name says how strong their falloff
    is, and a small level for everything else."""
    path, shape, _full = key
    seed = zlib.crc32(path.encode())
    noise = np.random.default_rng(seed).normal(0, 0.001, shape)
    if "/flat" in path:
        strength = 0.4 if "match" in path else 0.05
        return 20000 * _vignetting(strength)[:shape[0], :shape[1]] + noise
    return 500 + noise


def _night():
    lights, smalls, groups = [], {}, {}
    for g, exp in (("A", 120), ("B", 60), ("C", 30)):
        fs = [INV.Frame(path=f"/n/{g}_{i}.cr2", cls="light", auto_class="light", camera="Cam", iso=800,
                        exposure_s=exp, optics="300mm", timestamp=f"{NIGHT}T21:{i:02d}:00") for i in range(6)]
        for f in fs:
            smalls[f.path] = np.repeat((0.01 * _vignetting(0.4))[..., None], 3, axis=2).astype(np.float32)
        groups[f"{g} {exp}s"] = fs
        lights += fs

    def cal(id_, kind, n, exp, files):
        return CL.CalSet(id=id_, kind=kind, camera="Cam", iso=800, exposure_s=exp, files=files[:n],
                         date=NIGHT, optics="300mm", source="session")
    sets = [cal("flat match", "flat", 9, 0.01, [f"/c/flat_match_{i}.cr2" for i in range(9)]),
            cal("flat other", "flat", 9, 0.01, [f"/c/flat_other_{i}.cr2" for i in range(9)]),
            cal("bias", "bias", 20, 0.0, [f"/c/bias_{i}.cr2" for i in range(20)]),
            cal("dark 120", "dark", 10, 120, [f"/c/dark120_{i}.cr2" for i in range(10)])]
    return groups, sets, smalls


class _Threads(ThreadPoolExecutor):
    made: list = []

    def __init__(self, max_workers, threads=None):
        self.made.append(max_workers)
        super().__init__(max_workers)


@pytest.fixture()
def counted(monkeypatch):
    read = []

    def small_of(key):
        read.append(key)
        return _small(key)
    monkeypatch.setattr(INV, "_small_of", small_of)
    monkeypatch.setattr(INV._workers, "pool", _Threads)
    monkeypatch.setattr(INV, "_frames_pixels", lambda keys: 1000)
    return read


def _plan(tmp_path, workers):
    groups, sets, smalls = _night()
    s = copy.deepcopy(DEFAULTS)
    s["inventory"]["flat_exposure_check"] = False
    return INV.plan_calibration(groups, sets, NIGHT, s, smalls, tmp_path, Rep(), workers=workers)


def test_the_same_plan_with_frames_read_ahead_once_each(counted, tmp_path):
    alone = _plan(tmp_path, 1)
    read_alone = list(counted)
    counted.clear()
    _Threads.made.clear()
    ahead = _plan(tmp_path, 3)
    assert ahead == alone
    assert _Threads.made == [3], "one pool"
    assert len(counted) == len(set(counted)) == len(set(read_alone)), "each frame read once, the same frames"
    assert alone[0]["flat"] == "flat match", "the made-up night has a flat to find"
    assert INV._SMALLS is None and INV._RECORD is None, "nothing kept after the plan"


def test_a_frame_the_dry_pass_missed_is_read_when_needed(counted, tmp_path, monkeypatch):
    alone = _plan(tmp_path, 1)
    real = INV._read_ahead

    def misses_one(*a, **k):
        real(*a, **k)
        INV._SMALLS.pop(sorted(INV._SMALLS)[0])
    monkeypatch.setattr(INV, "_read_ahead", misses_one)
    assert _plan(tmp_path, 3) == alone

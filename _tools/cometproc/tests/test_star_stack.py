"""The star stack of a night with frames that couldn't be aligned on the stars (#1382)."""
import copy
import json
import sys
from concurrent.futures import Future
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import stack as S  # noqa: E402  (first: cometproc finds astrocore)
from astrocore import frames as F  # noqa: E402
from astrocore import stack as _dstack  # noqa: E402
from astrocore.render import read_float  # noqa: E402
from cometproc.config import DEFAULTS  # noqa: E402
from astrocore import layout  # noqa: E402

H, W = 240, 320
STAR, COMET = (90.0, 60.0), (200.0, 150.0)          # in the first frame
FLAT = np.full((H, W), 1000, np.uint16)
META = {"black": [0], "clip": 60000, "white": 60000, "cfa": [[0, 1], [3, 2]]}


class _Here:
    """A worker pool that works in this process, where the made-up frames are."""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *a, **k):
        f = Future()
        f.set_result(fn(*a, **k))
        return f

    def shutdown(self, wait=True, cancel_futures=False):     # stack.one_pool() closes the pools it held (#1201)
        pass


class _Rep:
    def __init__(self):
        self.lines = []

    def info(self, m, *a, **k):
        self.lines.append(m)

    warning = info

    def progress(self, *a, **k):
        pass


def _spot(x, y):
    yy, xx = np.mgrid[0:H, 0:W]
    return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 8.0).astype(np.float32)


def _load(path, group, cal_dir, pattern=None, deband=False):
    """The comet stays where it is on the sensor; the star moves 6 px a frame."""
    i = int(Path(path).stem[1:])
    img = 0.1 + _spot(STAR[0] + 6 * i, STAR[1]) + 0.5 * _spot(*COMET)
    return FLAT, META, img, None


def _night(out, lost, n=24):
    """locate.json of a night of n frames; the ones in `lost` have no star alignment."""
    frames = [{"path": str(out / f"f{i}.fits"), "group": "g", "time_min": float(i), "k": 1.0, "bg": [0.1] * 3,
               "timestamp": f"2023-01-02T20:{i:02d}:00", "exposure_s": 10.0, "w": 1.0, "noise_norm": 0.01,
               "noise": [0.01] * 3, "stars_ok": True, "m_comet": [[1.0, 0, 0], [0, 1.0, 0]],
               "m_star": None if i in lost else [[1.0, 0, -6.0 * i], [0, 1.0, 0]],
               "comet": {"x": COMET[0], "y": COMET[1], "r_coma": 12.0, "r_bright": 10.0}} for i in range(n)]
    out.mkdir(parents=True, exist_ok=True)
    (out / "locate.json").write_text(json.dumps({"frame_list": frames, "reference": frames[0]["path"],
                                                 "star_stack": True}), encoding="utf-8")


@pytest.fixture
def stacked(monkeypatch, tmp_path):
    monkeypatch.setattr(_dstack, "_load_calibrated", _load)
    monkeypatch.setattr(_dstack._workers, "pool", lambda **k: _Here())
    monkeypatch.setattr(F, "read_mosaic", lambda p: (FLAT, META))

    def run(*lost):
        rep, st = _Rep(), copy.deepcopy(DEFAULTS)
        st["stack"].update(workers=1, bands=1, pattern_removal=False, tail_series=False)
        _night(tmp_path, lost)
        return S.run_stack(tmp_path, tmp_path / "calibration", st, rep), rep.lines, tmp_path / "stacks"
    return run


def test_a_frame_without_a_star_alignment_is_used_for_the_comet_only(stacked):
    s, lines, sdir = stacked(23)
    assert s["status"] == "ok" and s["star_stack"] and s["star_frames"] == 23 and s["frames"] == 24
    assert s["stacks"]["stars"]["frames_used"] == 23 and s["stacks"]["comet"]["frames_used"] == 24
    assert s["animation"]["frames"] >= 2
    assert "1 frame without a star alignment used for the comet only" in lines
    stars = read_float(layout.at(sdir / "stars", "stack_float32.tif"))[..., 1]
    assert stars[60, 90] > 0.8                                          # the star is round, where the first frame has it
    assert np.load(layout.at(sdir, "star_mask.npz"))["mask"][60, 90]
    comet = read_float(layout.at(sdir / "comet", "stack_float32.tif"))[..., 1]
    assert comet[150, 200] > 0.4 and abs(comet[60, 60:260] - 0.1).max() < 0.02      # no streak along the star's way,
    # and frame 23's own star, which couldn't be masked, is clipped


def test_too_few_aligned_frames_give_the_comet_stack_only(stacked):
    s, lines, _ = stacked(*range(2, 24))
    assert s["status"] == "ok" and not s["star_stack"] and list(s["stacks"]) == ["comet"]
    assert any("no star alignment" in m for m in lines)

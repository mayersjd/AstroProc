"""stack.best_frames (#210): the best frames, cropped and centred on the disc, written as a SER for
other stackers, in time order with their timestamps. Shared by planetproc, solarproc and lunarproc."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks  # noqa: E402
from astrocore.lucky import discconfig, sources, stack, synthetic  # noqa: E402

T0 = dt.datetime(2026, 5, 1, 14, 0, tzinfo=dt.timezone.utc).timestamp()


@pytest.mark.parametrize("value, want", [
    (0, None), (None, None), ("", None), (0.0, None),
    (0.25, ("share", 0.25)), (1, ("share", 1.0)), ("25%", ("share", 0.25)), ("100%", ("share", 1.0)),
    (500, ("count", 500)), ("40", ("count", 40))])
def test_setting_values(value, want):
    assert discconfig.best_frames(value) == want


@pytest.mark.parametrize("value", [-1, 1.5, "lots", "150%", "0%", [10]])
def test_bad_setting_named(value):
    with pytest.raises(ValueError, match="best_frames"):
        discconfig.best_frames(value)


@pytest.fixture(scope="module")
def frameset(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("best")
    truth = synthetic.sun(240, 300, 140, 120, 80, seed=1)
    frames, _b, _shifts = synthetic.capture(truth, 40, seed=2, drift_px=(0.6, -0.3), bayer="RGGB")
    times = T0 + np.arange(len(frames)) * 0.05
    ser = tmp / "sun.ser"
    sources.write_ser(ser, frames, bayer="RGGB", instrument="ZWO ASI178MC", times=times)
    fs, st = stack.extract_disc(sources.open_source(ser), tmp / "work")
    assert st["status"] == "ok"
    return fs, times, tmp


def test_best_frames_in_time_order_with_their_times(frameset):
    fs, times, tmp = frameset
    info = stack.write_best_ser(fs, tmp / "best.ser", "25%", "ZWO ASI178MC", tool="solarproc")
    assert info == {"file": "best.ser", "frames": 10, "of": 40, "timestamps": True}
    idx, usable = stack.best_frame_indices(fs, 0.25)
    assert usable == 40 and list(idx) == sorted(idx)
    q = np.asarray(fs.quality)
    assert q[idx].min() >= np.sort(q)[-10]                       # the ten best graded
    src = sources.open_source(tmp / "best.ser")
    assert src.n_frames == 10 and src.bayer == "RGGB" and (src.width, src.height) == (fs.size, fs.size)
    assert np.allclose(src.timestamps(), times[idx], atol=1e-6)    # each frame keeps its own time
    for _i, fr in src.iter_frames([0, 9]):                         # the disc is centred in every crop
        lum = fr.astype(np.float64)
        f = disks.fit_limb(lum)
        assert f["ok"] and abs(f["cx"] - fs.size / 2) < 4 and abs(f["cy"] - fs.size / 2) < 4, f


def test_a_count_and_off(frameset):
    fs, _times, tmp = frameset
    assert stack.write_best_ser(fs, tmp / "off.ser", 0) is None and not (tmp / "off.ser").exists()
    info = stack.write_best_ser(fs, tmp / "n.ser", 500)            # more than there are: all of them
    assert info["frames"] == 40
    info = stack.write_best_ser(fs, tmp / "five.ser", 5)
    assert info["frames"] == 5 and sources.open_source(tmp / "five.ser").n_frames == 5


def test_no_frame_times_given_ones_are_used(frameset):
    fs, times, tmp = frameset
    keep = fs.times
    try:
        fs.times = None
        info = stack.write_best_ser(fs, tmp / "t.ser", 4, times=times + 100)
        assert info["timestamps"]
        assert sources.open_source(tmp / "t.ser").timestamps()[0] >= T0 + 100
        info = stack.write_best_ser(fs, tmp / "none.ser", 4)
        assert not info["timestamps"]
    finally:
        fs.times = keep

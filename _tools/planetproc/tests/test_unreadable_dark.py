"""A dark that can't be read is a warning, not the end of the capture (#1188): the scan reads only the headers of
raw calibration photos, so a cut short one is found when the master is made."""
from types import SimpleNamespace

import numpy as np

from planetproc import calibration, config, pipeline


def test_the_capture_goes_on_without_it(monkeypatch, tmp_path):
    cfg = config.load_config(None, {})
    monkeypatch.setattr(calibration, "find_master", lambda *_a: ({"files": ["dark.dng"], "relpath": "dark.dng"}, "dark"))

    def broken(*_a):
        raise OSError("data cut short")
    monkeypatch.setattr(calibration, "build_master", broken)
    monkeypatch.setattr(calibration, "median_of_frames", lambda _src, _n: np.full((32, 48), 100.0, np.float32))
    src = SimpleNamespace(height=32, width=48, bayer="RGGB", channels=1, kind="ser")
    result, reused = {"warnings": []}, {}
    master, hot = pipeline._dark({}, [], cfg, src, tmp_path, result, reused, SimpleNamespace(log=lambda *_a: None))
    assert master is None and hot is not None and not reused
    assert result["warnings"] == ["the dark could not be used: OSError: data cut short"]
    assert result["calibration"]["type"] == "hot-pixel map from lights"

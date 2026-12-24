"""The first look at each capture that says how many fit in the memory at a time (pipeline._side_by_side_plan)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from planetproc import config, pipeline, stack  # noqa: E402
from astrocore import resources  # noqa: E402
from astrocore.lucky import sidebyside, sources  # noqa: E402

W, H = 900, 700


def _capture(path, across, n=30, seen=None):
    """A SER with a disc `across` pixels wide that drifts; `seen`: the frames that show it (None: all)."""
    rng = np.random.default_rng(4)
    yy, xx = np.mgrid[:H, :W]
    frames = []
    for i in range(n):
        f = rng.normal(900, 30, (H, W))
        if seen is None or i in seen:
            f[np.hypot(xx - 450 - 3 * i, yy - 350) < across / 2] += 20000
        frames.append(f.clip(0, 65535).astype(np.uint16))
    sources.write_ser(path, frames)
    return {"id": path.stem, "files": [str(path)], "n_frames": n, "width": W, "height": H}


def test_the_crop_is_told_from_a_few_frames(tmp_path):
    cfg = config.load_config(None, {})
    for across in (40, 160):
        rec = _capture(tmp_path / f"d{across}.ser", across)
        side = pipeline._look(rec, cfg)
        src = sources.open_source(rec["files"][0])
        fs, _ = stack.extract(src, tmp_path / f"w{across}", cfg, lambda *a: None)
        src.close()
        assert fs.size <= side <= 1.4 * fs.size, (fs.size, side)


def test_captures_that_do_not_tell(tmp_path):
    cfg = config.load_config(None, {})
    empty = _capture(tmp_path / "empty.ser", 60, seen=())
    rare = _capture(tmp_path / "rare.ser", 60, seen=(0,))
    gone = {**empty, "files": [str(tmp_path / "gone.ser")]}
    assert [pipeline._look(r, cfg) for r in (empty, rare, gone)] == [None] * 3
    assert pipeline._capture_size({"width": 3840, "height": 2160}, None, cfg).side == pipeline.MAX_CROP
    assert pipeline._capture_size({"width": 640, "height": 480}, None, cfg).side == 480


@pytest.mark.parametrize("across, at_least, at_most", [(60, 8, 8), (560, 2, 6)])
def test_small_planets_run_more_at_a_time(tmp_path, monkeypatch, across, at_least, at_most):
    """9 GB free of 32, 32 threads, frames as large as 4K video's."""
    cfg = config.load_config(None, {})
    rec = {**_capture(tmp_path / "c.ser", across, n=8), "width": 3840, "height": 2160}
    monkeypatch.setattr(resources.os, "cpu_count", lambda: 32)
    monkeypatch.setattr(resources, "total_ram", lambda: 32e9)
    monkeypatch.setattr(resources, "available_ram", lambda: 9e9)

    class Rep:
        def info(self, *a):
            pass
    captures, _measuring = pipeline._side_by_side_plan([(rec, None, None)] * 12, cfg, Rep())
    assert at_least <= captures <= at_most
    cfg["stack"]["backend"] = "as4"
    assert pipeline._side_by_side_plan([(rec, None, None)] * 12, cfg, Rep())[0] == 1
    assert sidebyside.MAX_CAPTURES == 8

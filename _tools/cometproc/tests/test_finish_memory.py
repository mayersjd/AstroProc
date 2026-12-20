"""Peak memory of the finish on a large frame (#328): bytes per pixel, measured with tracemalloc (numpy
reports its arrays to it). The finish held about 290 bytes a pixel (24 colour frames); now about 160."""
import copy
import json
import tracemalloc

import numpy as np

from astrocore.render import write_float
from cometproc import finish as F
from cometproc import science
from cometproc.config import DEFAULTS


class _Quiet:
    def info(self, *a):
        pass

    warning = info


def _night(tmp_path, h, w):
    """A comet stack, a star stack and their maps, as the stack step leaves them."""
    rng = np.random.default_rng(5)
    out, sdir = tmp_path / "out", tmp_path / "stack"
    for d in (out, sdir / "comet", sdir / "stars"):
        d.mkdir(parents=True)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = 0.55 * w, 0.45 * h
    coma = 0.5 * np.exp(-np.hypot(xx - cx, yy - cy) / 30)
    cov = np.clip(1.2 - 0.6 * np.abs(xx / w - 0.5), 0, 1).astype(np.float32)
    for name, extra in (("comet", coma), ("stars", 0)):
        a = (rng.normal(0.05, 0.003, (h, w, 3)) + (extra + 0.01 * xx / w)[..., None]).astype(np.float32)
        for x, y in zip(rng.integers(10, w - 10, 300), rng.integers(10, h - 10, 300), strict=True):
            a[y - 2:y + 3, x - 2:x + 3] += 0.3
        write_float(sdir / name / "stack_float32.tif", a)
        np.savez(sdir / name / "maps.npz", hole=rng.random((h, w)) < 0.001, coverage=cov, depth=cov * 20)
    np.savez(sdir / "star_mask.npz", mask=rng.random((h, w)) < 0.01)
    (sdir / "stacks.json").write_text(json.dumps({"star_stack": True}))
    ref = {"path": "none.cr2", "exposure_s": 30.0, "time_utc": "2026-12-01T03:00:00",
           "comet": {"x": cx, "y": cy}}
    (out / "locate.json").write_text(json.dumps({"frame_list": [ref], "reference": "none.cr2",
                                                 "reference_time": "2026-12-01T03:00:00",
                                                 "comet": {"r_coma_px": 30}}))
    return out, sdir


def test_finish_peak(tmp_path, monkeypatch):
    def no_science(*a, **k):
        raise RuntimeError("not part of this test")
    monkeypatch.setattr(science, "run_science", no_science)
    h, w = 900, 1200
    out, sdir = _night(tmp_path, h, w)
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False, annotate=False)
    tracemalloc.start()
    try:
        r = F.run_finish(out, sdir, settings, _Quiet())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert r["status"] == "ok" and (out / "finished" / "composite.jpg").exists()
    assert peak / (h * w) < 200, peak / (h * w)

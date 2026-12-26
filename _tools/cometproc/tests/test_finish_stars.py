"""The star layer of the composite: stars keep their light, also where their cores are saturated."""
import copy

import numpy as np

from cometproc import finish as F
from cometproc import science
from cometproc.config import DEFAULTS
from astrocore.render import read_float, write_float

from .test_finish_memory import _Quiet, _night

CLIP = 40.0
STARS = [(150, 120, 400.0), (620, 90, 60.0), (700, 500, 12.0)]          # x, y, peak: two saturate, one doesn't


def test_saturated_stars_are_kept_in_the_composite(tmp_path, monkeypatch):
    """A star saturated in every frame has nothing stacked in its core (depth 0). The core was cut out of
    the star mask, then taken for sky when the starless picture was made, and the star vanished (#1385)."""
    def no_science(*a, **k):
        raise RuntimeError("not part of this test")
    monkeypatch.setattr(science, "run_science", no_science)
    h, w = 600, 800
    out, sdir = _night(tmp_path, h, w)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = sum(p * np.exp(-0.5 * (np.hypot(xx - x, yy - y) / 3.0) ** 2) for x, y, p in STARS)
    stack = np.minimum(np.random.default_rng(5).normal(0.05, 0.003, (h, w)) + light, CLIP).astype(np.float32)
    write_float(sdir / "stars" / "stack_float32.tif", np.repeat(stack[..., None], 3, axis=2))
    sat = light >= CLIP
    cov = np.ones((h, w), np.float32)
    np.savez(sdir / "stars" / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov,
             depth=np.where(sat, 0, cov), saturated=np.where(sat, 1, 0).astype(np.float16))
    np.savez(sdir / "comet" / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov, depth=cov)
    np.savez(sdir / "star_mask.npz", mask=light > 0.005)
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False, annotate=False, crop="none", star_white_balance=False)
    assert F.run_finish(out, sdir, settings, _Quiet())["status"] == "ok"
    layer = read_float(out / "finished" / "stars_linear_float32.tif").mean(axis=2)
    for x, y, p in STARS:
        near = np.hypot(xx - x, yy - y) < 25
        assert layer[y, x] > 0.98 * min(p, CLIP), (x, y)
        assert layer[near].sum() > 0.95 * np.minimum(light, CLIP)[near].sum(), (x, y)

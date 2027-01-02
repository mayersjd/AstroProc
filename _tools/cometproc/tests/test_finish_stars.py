"""The star layer of the composite: stars keep their light, also where their cores are saturated."""
import copy

import numpy as np

from cometproc import finish as F
from cometproc import science
from cometproc.config import DEFAULTS
from astrocore.render import read_float, write_float

from .test_finish_memory import _Quiet, _night
from astrocore import layout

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
    layer = read_float(layout.at(out, "finish/stars_linear_float32.tif")).mean(axis=2)
    for x, y, p in STARS:
        near = np.hypot(xx - x, yy - y) < 25
        assert layer[y, x] > 0.98 * min(p, CLIP), (x, y)
        assert layer[near].sum() > 0.95 * np.minimum(light, CLIP)[near].sum(), (x, y)


def test_the_sky_round_a_star_adds_no_grain(tmp_path, monkeypatch):
    """The mask reaches past what can be seen of a star. The bright half of the sky's noise there was added to the
    picture, as a grainy disc (#1593)."""
    monkeypatch.setattr(science, "run_science", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("not part of this test")))
    h, w = 600, 800
    out, sdir = _night(tmp_path, h, w)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng, sky = np.random.default_rng(6), 0.01
    stars = [(150, 120, 3.0), (620, 90, 0.5), (700, 500, 0.15)]
    light = sum(p * np.exp(-0.5 * (np.hypot(xx - x, yy - y) / 2.5) ** 2) for x, y, p in stars)
    stack = (rng.normal(0.05, sky, (h, w)) + light).astype(np.float32)
    write_float(sdir / "stars" / "stack_float32.tif", np.repeat(stack[..., None], 3, axis=2))
    cov = np.ones((h, w), np.float32)
    for part in ("stars", "comet"):
        np.savez(sdir / part / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov, depth=cov)
    mask = np.zeros((h, w), bool)
    for x, y, _ in stars:
        mask |= np.hypot(xx - x, yy - y) < 30                # far wider than what is seen of them
    np.savez(sdir / "star_mask.npz", mask=mask)
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False, annotate=False, crop="none", star_white_balance=False)
    assert F.run_finish(out, sdir, settings, _Quiet())["status"] == "ok"
    layer = read_float(layout.at(out, "finish/stars_linear_float32.tif")).mean(axis=2)
    for x, y, _ in stars:
        r = np.hypot(xx - x, yy - y)
        assert layer[r < 1.5].mean() > 0.9 * light[r < 1.5].mean() and layer[r < 12].sum() > 0.9 * light[r < 12].sum(), (x, y)
        assert layer[(r > 16) & (r < 26)].mean() < 0.05 * sky, (x, y)       # was 0.4 of the noise: its bright half


def test_a_star_on_the_border_of_the_deep_part_is_kept_whole(tmp_path, monkeypatch):
    """Right of x = 403, where the comet was left out, 40 % of the frames saw the stars. The border cut the first star
    off in a straight line (#1694). The second's middle is beyond 420, where 10 % did: that part stays out."""
    monkeypatch.setattr(science, "run_science", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("not part of this test")))
    h, w = 600, 800
    out, sdir = _night(tmp_path, h, w)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = sum(3.0 * np.exp(-0.5 * (np.hypot(xx - x, yy - y) / 2.5) ** 2) for x, y in ((400, 120), (424, 480)))
    stack = (np.random.default_rng(6).normal(0.05, 0.003, (h, w)) + light).astype(np.float32)
    write_float(sdir / "stars" / "stack_float32.tif", np.repeat(stack[..., None], 3, axis=2))
    cov = np.ones((h, w), np.float32)
    depth = np.where(xx <= 403, 1, np.where(xx <= 420, 0.4, 0.1)).astype(np.float32)
    np.savez(sdir / "comet" / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov, depth=cov)
    np.savez(sdir / "stars" / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov, depth=depth)
    np.savez(sdir / "star_mask.npz", mask=light > 0.005)
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False, annotate=False, crop="none", star_white_balance=False)
    assert F.run_finish(out, sdir, settings, _Quiet())["status"] == "ok"
    layer = read_float(layout.at(out, "finish/stars_linear_float32.tif")).mean(axis=2)
    near = np.hypot(xx - 400, yy - 120) < 12
    assert layer[near].sum() > 0.95 * light[near].sum(), layer[near].sum() / light[near].sum()
    assert np.allclose(layer[120, 404:408], layer[120, 396:392:-1], rtol=0.15, atol=0.02), layer[120, 392:409]
    assert layer[480, 424] == 0


def test_only_small_bright_things_are_compact_sources():
    """Two stars are found, a wide glow and what is kept out aren't, and the mask reaches a little round each star."""
    yy, xx = np.mgrid[0:200, 0:300].astype(np.float32)
    def blob(x, y, sigma, peak):
        return peak * np.exp(-0.5 * (np.hypot(xx - x, yy - y) / sigma) ** 2)
    noise = np.random.default_rng(3).normal(0, 0.001, (200, 300, 3)).astype(np.float32)
    img = (noise + (blob(40, 60, 2, 0.05) + blob(240, 150, 2, 0.05) + blob(150, 100, 40, 0.05))[..., None]).astype(np.float32)
    kept_out = np.hypot(xx - 240, yy - 150) < 12
    found = F.compact_sources(img, np.ones((200, 300), bool), None)
    assert found[60, 40] and found[150, 240] and not found[100, 150] and found.mean() < 0.06
    found = F.compact_sources(img, np.ones((200, 300), bool), kept_out)
    assert found[60, 40] and not found[150, 240]

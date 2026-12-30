"""The two ways that bright cores are brought down (finish.hdr_method): a drawn nebula whose core is over 100 times
brighter than its faint parts, with fine detail of a known pattern all over it, a colour camera's noise and stars."""
import cv2
import numpy as np
import pytest

from astrocore import finish as F
from astrocore import starcolour as S
from astrocore.defaults import DEFAULTS

H, W, NOISE = 500, 760, 2.5e-4


@pytest.fixture(scope="module")
def scene():
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot(xx - W / 2, (yy - H / 2) * 1.2)
    fine = cv2.GaussianBlur(rng.normal(size=(H, W)).astype(np.float32), (0, 0), 3)
    fine /= fine.std()
    glow = 0.002 * np.exp(-(r / 200) ** 2) + 0.02 * np.exp(-(r / 90) ** 2) + 0.25 * np.exp(-(r / 40) ** 2)
    light = (glow * np.clip(1 + 0.06 * fine, 0.3, None))[..., None] * np.array([1.25, 0.95, 0.9], np.float32)
    for _ in range(110):
        x, y, f = rng.uniform(15, W - 15), rng.uniform(15, H - 15), 10 ** rng.uniform(-2.6, -0.4)
        light += (f * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.7 ** 2)))[..., None]
    # demosaiced: the noise of neighbouring pixels goes together
    noise = np.stack([cv2.GaussianBlur(rng.normal(size=(H, W)).astype(np.float32), (0, 0), 0.7) * 1.9 for _ in range(3)], axis=2)
    img = (light + 0.004 + noise * (NOISE + 6e-4 * np.sqrt(light))).astype(np.float32)
    valid = np.ones((H, W), bool)
    stars = S.measure_stars(img - 0.004, valid, None)
    bare = S.star_mask(valid.shape, stars, 1.3) < 0.01
    fs = F.resolve_options({**DEFAULTS["finish"], "hdr_strength": 0.9})
    plain, _ = F.stretch(img, valid, NOISE, fs)
    log, _ = F.stretch(F.hdr_compress(img, valid, NOISE, fs)[0], valid, NOISE, fs, white_pct=99.999)
    info = {}

    def tone(y):
        out, said = F.hdr_midtones(y, valid, fs, stars)
        info.update(said)
        return out
    mid, _ = F.stretch(img, valid, NOISE, fs, tone=tone)
    return {"plain": plain, "log": log, "midtones": mid}, r, fine, bare, info, (img, valid, stars, fs)


def detail(y, fine, where):
    """How much of the known pattern shows there: the picture's change for one unit of it."""
    def band(a):
        return cv2.GaussianBlur(a, (0, 0), 2) - cv2.GaussianBlur(a, (0, 0), 7)
    return np.polyfit(band(fine)[where], band(y.mean(axis=2).astype(np.float32))[where], 1)[0]


def test_both_bring_the_core_down_and_leave_the_faint_parts(scene):
    looks, r, _, bare, info, _ = scene
    core, faint = (r < 35) & bare, (r > 150) & (r < 220) & bare
    level = {k: (np.median(y.mean(axis=2)[core]), np.median(y.mean(axis=2)[faint])) for k, y in looks.items()}
    for k in ("log", "midtones"):
        assert level[k][0] < 0.75 * level["plain"][0], level
        assert abs(level[k][1] - level["plain"][1]) < 0.005, level
    assert info["hdr_method"] == "midtones" and 0.5 < info["map_max"] <= 1


def test_midtones_shows_more_of_the_detail_inside_the_core(scene):
    looks, r, fine, bare, _, _ = scene
    shown = {k: detail(y, fine, (r < 35) & bare) for k, y in looks.items()}
    assert shown["midtones"] > 1.8 * shown["plain"] and shown["midtones"] > 1.3 * shown["log"], shown


def test_midtones_leaves_no_dark_ring_and_gives_the_core_its_colour_back(scene):
    looks, r, _, bare, _, _ = scene
    L = looks["midtones"].mean(axis=2)
    out = np.array([np.median(L[(r >= a) & (r < a + 8) & bare]) for a in range(0, 200, 8)])
    assert np.max(out - np.minimum.accumulate(out)) < 0.01, out                   # it only falls, going outward
    core = (r < 35) & bare
    red = {k: float(looks[k][core][:, 0].mean() / looks[k][core][:, 2].mean()) for k in looks}
    assert red["midtones"] > red["plain"] + 0.5 * (red["log"] - red["plain"]) > red["plain"] + 0.02, red


def test_strength_0_and_a_dark_picture_change_nothing(scene):
    _, _, _, _, _, (img, valid, stars, fs) = scene
    y = np.clip(img.mean(axis=2), 0, 1)
    assert np.abs(F.hdr_midtones(y, valid, {**fs, "hdr_strength": 0}, stars)[0] - y).max() < 1e-6
    assert np.abs(F.hdr_midtones(y * 0.2, valid, fs, stars)[0] - y * 0.2).max() < 1e-6

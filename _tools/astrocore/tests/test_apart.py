"""The nebula and the stars stretched apart (finish.apart), on a drawn nebula with stars whose places and light are known."""
import numpy as np
import pytest

from astrocore import finish as F
from astrocore import looks, starlayers
from astrocore import starcolour as S
from astrocore.defaults import DEFAULTS

H, W, NOISE = 420, 640, 4e-4


@pytest.fixture(scope="module")
def scene():
    """(the linear picture, the same without its stars, the drawn stars' places, what the finish measures)"""
    rng = np.random.default_rng(11)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nebula = 0.02 * np.exp(-((xx - 330) ** 2 + (yy - 200) ** 2) / (2 * 65 ** 2)) * (1 + 0.3 * np.sin(xx / 25) * np.cos(yy / 30))
    bare = (0.004 + nebula[..., None] * np.array([1.2, 0.9, 0.8], np.float32)
            + rng.normal(0, NOISE, (H, W, 3))).astype(np.float32)
    x, places = bare.copy(), []
    for _ in range(90):
        cx, cy, f = rng.uniform(20, W - 20), rng.uniform(20, H - 20), 10 ** rng.uniform(-1.7, -0.2)
        x += (f * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 1.8 ** 2)))[..., None] * np.array(
            [rng.uniform(0.7, 1.3), 1, rng.uniform(0.7, 1.3)], np.float32)
        places.append((cx, cy))
    valid = np.ones((H, W), bool)
    stars = S.measure_stars(x, valid, None)
    fs = F.resolve_options({**DEFAULTS["finish"], "apart": True})
    painted, share, _, _ = S.recolour_stars(x, valid, None, fs, "true", 1.0, measured=stars)
    d = np.hypot(*(np.array(places)[:, None, :] - np.stack([stars["x"], stars["y"]], axis=1)[None]).transpose(2, 0, 1))
    places = np.array(places)[(d.min(axis=1) < 1) & stars["starlike"][d.argmin(axis=1)]]     # (two that touch count as none)
    return painted, bare, places, (share, valid, NOISE), stars, starlayers.without_stars(x, valid, stars, fs)


def draw(scene, look="natural", apart=True, **changed):
    x, _, _, (share, valid, noise), stars, (starless, _) = scene
    fs = F.resolve_options({**F.resolve_options({**DEFAULTS["finish"], "apart": apart}), **changed})
    return looks.draw(look, x, share, valid, noise, fs, stars, starless=starless)


def at(y, places, r=1):
    return np.array([y[round(cy) - r:round(cy) + r + 1, round(cx) - r:round(cx) + r + 1].mean() for cx, cy in places])


def test_the_stars_are_taken_out_of_the_linear_picture(scene):
    x, bare, places, _, stars, (starless, engine) = scene
    assert engine == "classic" and len(places) >= 65
    near = S.star_mask((H, W), stars, 1.0) > 0.5
    # what is left where the stars were, against the nebula that was drawn there: a few times the noise at most
    assert np.abs(starless[near] - bare[near]).mean() < 3 * NOISE
    away = S.star_mask((H, W), stars, starlayers.DISC) == 0
    assert np.array_equal(starless[away], x[away])
    assert np.abs(at(starless, places) - at(bare, places)).max() < 12 * NOISE


@pytest.mark.parametrize("look", ["natural", "hdr", "enhanced", "eye"])
@pytest.mark.parametrize("method", ["log", "midtones"])
def test_with_the_same_settings_for_both_the_picture_is_the_one_of_a_single_stretch(scene, look, method):
    one = draw(scene, look, apart=False, hdr_method=method)[0]
    both, p, _ = draw(scene, look, hdr_method=method)
    d = np.abs(both - one) * 255
    assert np.percentile(d, 99.99) < 0.1 and d.max() < 5 and p["apart"] == {"stretch": pytest.approx(0.15), "brightness": 1.0, "colour": 1.0}


def test_the_stars_get_smaller_and_the_nebula_stays(scene):
    was, smaller = draw(scene)[0], draw(scene, apart_stretch=0.05)[0]
    alone = draw(scene, apart=False, stretch_level=0.05)[0]
    away = S.star_mask((H, W), scene[4], starlayers.DISC) == 0
    assert np.abs(smaller - was)[away].max() * 255 < 1
    # a star's size: how much of the picture is brighter than half of white, away from the nebula
    far = np.hypot(*(np.mgrid[0:H, 0:W] - np.array([200, 330])[:, None, None])) > 170
    big = [((y.mean(axis=2) > 0.5) & far).sum() for y in (was, smaller, alone)]
    assert big[1] < 0.7 * big[0] and big[1] < 1.2 * big[2], big


def test_the_stars_have_a_brightness_and_a_colour_of_their_own(scene):
    x, _, places, (share, valid, noise), stars, (starless, _) = scene
    was = draw(scene)[0]
    gone = draw(scene, apart_brightness=0)[0]
    fs = F.resolve_options(DEFAULTS["finish"])
    bare, _ = F.stretch(starless, valid, noise, fs, levels=F.some_levels(x.mean(axis=2), valid))
    assert np.abs(gone - bare).max() * 255 < 0.01, "no stars at 0"
    half = draw(scene, apart_brightness=0.5)[0]
    assert (at(half, places) < at(was, places)).all() and (at(half, places) > at(gone, places)).all()
    grey, vivid = draw(scene, apart_colour=0)[0], draw(scene, apart_colour=2)[0]

    def tint(y):
        return at(np.ptp(y - gone, axis=2)[..., None], places).mean()
    assert tint(grey) < 0.6 * tint(was) < tint(was) < tint(vivid)
    away = S.star_mask((H, W), stars, starlayers.DISC) == 0
    for y in (half, grey, vivid):
        assert np.abs(y - was)[away].max() * 255 < 1, "the nebula between the stars stays"


def test_the_stars_keep_the_natural_curve_when_the_nebula_has_another(scene):
    lifted = draw(scene, stretch_method="ghs", ghs_b=6.0)[0]
    alone = draw(scene, apart=False, stretch_method="ghs", ghs_b=6.0)[0]
    away = S.star_mask((H, W), scene[4], starlayers.DISC) == 0
    assert np.abs(lifted - alone)[away].max() * 255 < 1
    assert np.abs(lifted - alone)[~away].mean() * 255 > 0.3


def test_starnet_gets_a_stretched_picture_and_its_answer_is_linear_again(scene, tmp_path, monkeypatch):
    x, _, _, (_, valid, _), stars, _ = scene
    seen = []

    def fake(exe, y01, args=None, log=None):
        seen.append(float(np.median(y01)))
        return y01                                  # "no star found": the picture must come back as it was
    monkeypatch.setattr(starlayers, "run_starnet", fake)
    monkeypatch.setattr(starlayers, "find_starnet", lambda fs, library: "starnet")
    out, engine = starlayers.without_stars(x, valid, stars, {"star_layers": "off"})
    assert engine == "starnet" and 0.15 < seen[0] < 0.4
    assert np.abs(out - x).max() < 1e-3 * x.max()
    monkeypatch.setattr(starlayers, "run_starnet", lambda *a, **k: None)
    assert starlayers.without_stars(x, valid, stars, {"star_layers": "off"})[1] == "classic", "a failed run falls back"
    assert starlayers.without_stars(x, valid, stars, {"star_layers": "classic"})[1] == "classic"

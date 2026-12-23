"""The bright stars' light as smooth profiles (astrocore.starlight, #1061)."""
import numpy as np

from astrocore import starlight

YY, XX = np.mgrid[0:160, 0:200].astype(np.float32)


def _star(y, x, peak, tall=8.0, wide=8.0):
    return peak * np.exp(-((YY - y) ** 2 / (tall / 2.355) ** 2 + (XX - x) ** 2 / (wide / 2.355) ** 2) / 2)


def test_touching_stars_are_told_apart_and_a_trailed_one_is_one():
    """Two stars that make one patch, shaped like an 8, at 12 times the noise; a trailed star is an ellipse, not two."""
    found = starlight.find(_star(50, 50, 400) + _star(50, 69, 200) + _star(110, 130, 300, wide=18))
    assert [(round(s.y), round(s.x)) for s in found] == [(50, 50), (110, 130), (50, 69)], found
    trailed = found[1]
    assert trailed.yy > 4 * trailed.xx and abs(trailed.yx) < 0.01, trailed


def test_what_never_reaches_twelve_times_the_noise_is_no_clear_star():
    assert starlight.find(_star(50, 50, 11.9)) == []
    assert len(starlight.find(_star(50, 50, 12.1))) == 1


def test_the_profile_holds_the_star_and_little_noise():
    """Two stars on noise: the light found is theirs, off by about half the noise in their faint edges, and it ends
    without a rim."""
    truth = _star(50, 50, 400) + _star(52, 90, 60)
    plane = truth + np.random.default_rng(2).normal(0, 1, truth.shape)
    valid = np.ones(truth.shape, bool)
    light, _ = starlight.round_light(plane.astype(np.float32), valid, starlight.find(truth))
    edge = (truth > 0.5) & (truth < 10)
    assert np.sqrt(np.mean((light - truth)[edge] ** 2)) < 0.6
    assert light[truth < 0.01].max() < 0.35
    past = np.where(truth < 0.3, light, np.nan)
    assert max(np.nanmax(np.abs(np.diff(past, axis=k))) for k in (0, 1)) < 0.25


def test_pixels_without_data_take_no_part():
    """A star beside the stack's empty border keeps its light, and the border stays empty."""
    truth = _star(50, 50, 400)
    valid = XX > 45
    light, _ = starlight.round_light(np.where(valid, truth, -50).astype(np.float32), valid, starlight.find(truth))
    assert light[~valid].max() == 0
    assert np.abs(light - truth)[valid & (truth < 10)].max() < 0.5


def test_a_colour_may_be_below_zero():
    """The part of a blue star in the red channel is negative: it is found too, out to where the star ends."""
    truth = _star(50, 50, 400)
    stars, valid = starlight.find(truth), np.ones(truth.shape, bool)
    _, ends = starlight.round_light(truth, valid, stars)
    red, _ = starlight.round_light(-0.3 * truth, valid, stars, ends)
    edge = (truth > 1) & (truth < 10)
    assert np.abs(red + 0.3 * truth)[edge].max() < 1 and red.min() < -100


def test_no_stars_no_light():
    assert starlight.find(np.zeros((40, 40), np.float32)) == []
    assert not starlight.round_light(np.ones((40, 40), np.float32), np.ones((40, 40), bool), [])[0].any()

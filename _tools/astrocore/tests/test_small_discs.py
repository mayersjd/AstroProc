"""Small discs (#318, a short lens): the Moon found on a Sun only tens of pixels across, and no Moon made up on
a full disc."""
import numpy as np
import pytest

from astrocore import disks


def _sun(r, sep=None, noise=0.01, seed=1):
    """A limb-darkened Sun of radius r px, with the Moon (1.05 r) sep Sun radii from it when given."""
    n = int(8 * r) + 40
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    c = n / 2
    d = np.hypot(xx - c, yy - c) / r
    img = np.where(d < 1, 1 - 0.6 * (1 - np.sqrt(np.clip(1 - d * d, 0, 1))), 0.0)
    moon = None
    if sep is not None:
        moon = (c + 0.8 * sep * r, c - 0.6 * sep * r)
        img[np.hypot(xx - moon[0], yy - moon[1]) < 1.05 * r] = 0
    img = img + 0.02 + np.random.default_rng(seed).normal(0, noise, img.shape)
    return img.astype(np.float32), moon


def test_moon_points_grow_with_the_disc():
    assert disks.moon_points(200) == (30, 40) and disks.moon_points(30) == (30, 40)     # as before from r 30
    assert disks.moon_points(14) == (14, 20) and disks.moon_points(3) == (10, 12)


@pytest.mark.parametrize("r,sep", [(20, 1.5), (14, 1.0), (14, 0.5), (10, 1.0)])
def test_the_moon_is_found_on_a_small_sun(r, sep):
    img, moon = _sun(r, sep)
    f = disks.fit_discs(img, r_sun=r, moon_ratio=1.05, smooth=1.5)
    assert f["ok"] and f["moon"] is not None
    assert abs(f["moon"]["cx"] - moon[0]) < 1.0 and abs(f["moon"]["cy"] - moon[1]) < 1.0


@pytest.mark.parametrize("r", [8, 14, 20])
def test_no_moon_on_a_full_small_disc(r):
    for seed in range(5):
        img, _ = _sun(r, noise=0.02, seed=seed)
        f = disks.fit_discs(img, r_sun=r, moon_ratio=1.05, smooth=1.5)
        assert f["ok"] and f["moon"] is None

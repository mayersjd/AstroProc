"""finish.stretch_method (#206): the generalised hyperbolic stretch and the colour-preserving arcsinh stretch next
to the default natural one."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import finish as F  # noqa: E402


def _fs(**kw):
    return F.resolve_options({"stretch": "normal", "saturation": 1.25, "ghs_b": 2.0, "ghs_lp": 0.0, "ghs_hp": 1.0,
                              **kw})


def _field(seed=0):
    """A linear sky with noise, a faint coloured nebula and a few bright coloured stars."""
    rng = np.random.default_rng(seed)
    h, w = 200, 300
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    lum = 0.02 + rng.normal(0, 0.001, (h, w)).astype(np.float32)
    neb = 0.01 * np.exp(-((xx - 150) ** 2 + (yy - 100) ** 2) / (2 * 40.0 ** 2))
    rgb = np.stack([lum + 1.6 * neb, lum + 0.7 * neb, lum + 0.5 * neb], axis=2)
    for x, y, f, c in ((60, 50, 0.9, (1.0, 0.8, 0.6)), (220, 150, 0.5, (0.6, 0.8, 1.0)), (250, 40, 0.2, (1, 1, 1))):
        star = f * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.5 ** 2))
        rgb += star[..., None] * np.array(c, np.float32)
    return rgb.astype(np.float32), np.ones((h, w), bool)


@pytest.mark.parametrize("b", [-2.0, -1.0, -0.5, 0.0, 1.0, 2.0, 8.0])
@pytest.mark.parametrize("sp", [0.0, 0.05, 0.3])
def test_ghs_is_monotonic_and_keeps_its_ends(b, sp):
    x = np.linspace(0, 1, 2001)
    for lp, hp in ((0.0, 1.0), (0.5 * sp, 0.8)):
        y = F.ghs_curve(x, 20.0, b, sp, lp, hp)
        assert abs(y[0]) < 1e-12 and abs(y[-1] - 1) < 1e-12
        assert np.all(np.diff(y) > 0), (b, sp, lp, hp)


def test_ghs_shapes():
    """b = 0 exponential, b = 1 harmonic, b = -1 logarithmic (from the symmetry point 0)."""
    x = np.linspace(0, 1, 101)
    d = 5.0
    for b, want in ((0.0, 1 - np.exp(-d * x)), (1.0, x * d / (1 + d * x)), (-1.0, np.log1p(d * x))):
        y = F.ghs_curve(x, d, b, 0.0)
        assert np.allclose(y, want / want[-1], atol=1e-9), b
    # the base curve's slope at the symmetry point is D, whatever b
    for b in (-2.0, -1.0, 0.0, 1.0, 4.0):
        assert abs(F.ghs_base(0.0, d, b)[1] - d) < 1e-12


def test_ghs_contrast_is_greatest_at_the_symmetry_point_and_straight_outside_lp_hp():
    x = np.linspace(0, 1, 10001)
    y = F.ghs_curve(x, 50.0, 2.0, 0.2, 0.1, 0.7)
    slope = np.gradient(y, x)
    assert abs(x[np.argmax(slope)] - 0.2) < 0.002
    lo, hi = x < 0.099, x > 0.701
    assert np.ptp(slope[lo][1:-1]) < 1e-6 and np.ptp(slope[hi][1:-1]) < 1e-6


@pytest.mark.parametrize("method", ["natural", "ghs", "arcsinh"])
def test_each_method_puts_the_sky_at_sky_level_and_keeps_black_and_white(method):
    rgb, valid = _field()
    fs = _fs(stretch_method=method)
    out, p = F.stretch(rgb, valid, 0.001, fs)
    # the median brightness lands at sky_level (the plain sky in a corner a little below it: the nebula lifts the
    # median)
    assert abs(float(np.median(out.mean(axis=2))) - fs["sky_level"]) < 0.004, method
    sky = float(np.median(out[150:190, 10:50].mean(axis=2)))
    assert 0.5 * fs["sky_level"] < sky < fs["sky_level"], (method, sky)
    assert out.min() >= 0 and out.max() <= 1
    lum_in, lum_out = rgb.mean(axis=2), out.mean(axis=2)
    # brighter stays brighter (on a coarse grid, so the colour step's rounding doesn't count)
    order = np.argsort(lum_in.ravel())[::997]
    assert np.all(np.diff(lum_out.ravel()[order]) > -0.02), method
    assert out[50, 60].max() > 0.95, method                          # the brightest star reaches white
    if method != "natural":
        assert p["method"] == method


def test_arcsinh_keeps_the_colour_ratios():
    rgb, valid = _field()
    out, p = F.stretch(rgb, valid, 0.001, _fs(stretch_method="arcsinh"))
    black = p["black"]
    lin = np.clip(rgb - black, 0, None)
    for y, x in ((100, 150), (150, 220), (52, 61)):                  # nebula, a blue star, a red star's wing
        assert np.allclose(out[y, x] / out[y, x].sum(), lin[y, x] / lin[y, x].sum(), atol=1e-4), (y, x)


def test_ghs_reports_its_parameters_and_the_default_is_natural():
    rgb, valid = _field()
    _, p = F.stretch(rgb, valid, 0.001, _fs(stretch_method="ghs", ghs_b=4.0))
    assert p["b"] == 4.0 and p["D"] > 0 and 0 < p["SP"] < 0.2 and p["LP"] == 0 and p["HP"] == 1
    assert F.resolve_options({})["stretch_method"] == "natural"
    warned = []
    assert F.resolve_options({"stretch_method": "curves"}, warned.append)["stretch_method"] == "natural" and warned
    a, _ = F.stretch(rgb, valid, 0.001, _fs())
    b, _ = F.stretch_natural(rgb, valid, 0.001, _fs())
    assert np.array_equal(a, b)
    assert math.isclose(F.ghs_curve(np.array([0.3]), 0.0, 2.0, 0.1)[0], 0.3)

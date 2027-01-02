"""The levels that a finish starts from and writes: the sky of a frame with a big nebula, and the linear files of the
Sun and Moon tools (stack_linear.tif and its noise), whose numbers other programs use."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from astrocore import finish, layout
from astrocore.lucky import disctool, sources

SKY = (0.010, 0.014, 0.020)


def test_the_sky_is_measured_where_it_is_dark():
    """A nebula over three fifths of the frame, ten times as bright and of another colour: the level of each colour is
    the sky's."""
    rng = np.random.default_rng(5)
    img = np.empty((240, 320, 3), np.float32)
    img[:] = SKY
    img[:, 128:] += np.array([0.10, 0.02, 0.03], np.float32)
    img += rng.normal(0, 0.002, img.shape).astype(np.float32)
    got = finish.sky_levels(img, np.ones(img.shape[:2], bool))
    assert got == pytest.approx(SKY, abs=0.0005)


@pytest.mark.parametrize("colour", [False, True])
def test_a_linear_stack_and_its_noise_keep_their_ratio(tmp_path, colour):
    """Both files are divided by the same number, which report.json gives, and what a mosaic doesn't cover is 0."""
    rng = np.random.default_rng(6)
    img = rng.uniform(200, 4000, (60, 80, 3) if colour else (60, 80)).astype(np.float32)
    noise = (img / 100).astype(np.float32)
    covered = np.ones((60, 80), bool)
    covered[:, 70:] = False
    result: dict = {}
    norm = disctool.write_linear(result, tmp_path, img, noise, 1.5, SimpleNamespace(covered=covered))
    stack = sources._imread(str(layout.at(tmp_path, "stack_linear.tif")))
    grain = sources._imread(str(layout.at(tmp_path, "noise_linear.tif")))
    assert norm == result["linear"]["normalised_by"] and 3800 < norm < 4000
    assert np.allclose(stack[:, :70] * norm, img[:, :70], rtol=1e-4) and not stack[:, 70:].any()
    assert np.allclose(grain[:, :70] * norm, noise[:, :70], rtol=1e-4)

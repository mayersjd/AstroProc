"""Filling star holes from the sky round them (finish.inpaint)."""
import numpy as np
import pytest

from cometproc import finish as F


@pytest.mark.parametrize("scale", [1e-4, 1.0, 30000.0])
def test_a_filled_hole_looks_like_the_sky_round_it(scale):
    """#1494: OpenCV's method adds up to 1.4 of its own, which was a pattern in the holes of a quiet stack."""
    h, w = 160, 240
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    sky = 0.2 * xx / w + 0.1 * yy / h
    img = (sky[..., None] + np.random.default_rng(2).normal(0, 0.001, (h, w, 3))).astype(np.float32)
    hole = np.zeros((h, w), bool)
    for x, y in ((40, 50), (120, 80), (200, 110)):
        near = np.hypot(xx - x, yy - y) < 9
        img[near] += 5
        hole |= near
    out = F.inpaint(img * np.float32(scale), hole)
    assert np.abs(out[hole] / scale - sky[hole][:, None]).max() < 0.02
    assert np.array_equal(out[~hole], (img * np.float32(scale))[~hole])


def test_a_picture_without_noise_or_light_is_filled_too():
    hole = np.zeros((40, 40), bool)
    hole[15:20, 15:20] = True
    assert np.abs(F.inpaint(np.zeros((40, 40, 3), np.float32), hole)).max() < 2
    assert np.allclose(F.inpaint(np.full((40, 40, 3), 7.0, np.float32), hole), 7, atol=0.01)

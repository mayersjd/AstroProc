"""stack.demosaic: bilinear, exact on a flat field and a slope, and the weights it leaves out are 1."""
import cv2
import numpy as np
import pytest

from astrocore import stack as S

BAYER = {"RGGB": [[0, 1], [3, 2]], "BGGR": [[2, 1], [3, 0]], "GRBG": [[1, 0], [2, 3]], "GBRG": [[1, 2], [0, 1]]}


def _weighted(mosaic, cfa):
    """The definition: each colour's neighbours, weighted, over the sum of their weights."""
    k = {True: np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]], np.float32) / 4,
         False: np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], np.float32) / 4}
    out = np.empty(mosaic.shape + (3,), np.float32)
    for c, m in enumerate(S.channel_masks(mosaic.shape, cfa)):
        num = cv2.filter2D(np.where(m, mosaic, 0).astype(np.float32), -1, k[c == 1], borderType=cv2.BORDER_REFLECT_101)
        out[..., c] = num / cv2.filter2D(m.astype(np.float32), -1, k[c == 1], borderType=cv2.BORDER_REFLECT_101)
    return out


@pytest.mark.parametrize("shape", [(2, 2), (2, 9), (3, 3), (5, 4), (64, 97), (101, 64)])
@pytest.mark.parametrize("name", BAYER)
def test_the_same_values_as_with_the_weights(name, shape):
    a = np.random.default_rng(5).normal(800, 40, shape).astype(np.float32)
    a[0, 1] = np.nan
    got = S.demosaic(a, BAYER[name])
    assert got.dtype == np.float32
    np.testing.assert_array_equal(got, _weighted(a, BAYER[name]))


def test_each_colour_keeps_its_level_up_to_the_edge():
    a = np.zeros((20, 30), np.float32)
    for c, m in enumerate(S.channel_masks(a.shape, BAYER["GRBG"])):
        a[m] = 100.0 * (c + 1)
    np.testing.assert_allclose(S.demosaic(a, BAYER["GRBG"]), np.broadcast_to([100.0, 200.0, 300.0], (20, 30, 3)))


def test_other_colour_layouts_are_still_weighted():
    cfa = [[0, 0], [1, 2]]
    assert not S._is_bayer(cfa) and all(S._is_bayer(v) for v in BAYER.values())
    a = np.random.default_rng(6).normal(800, 40, (16, 16)).astype(np.float32)
    np.testing.assert_array_equal(S.demosaic(a, cfa), _weighted(a, cfa))

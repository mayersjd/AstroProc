"""median.median_filter gives scipy's values, whichever library does the work."""
import numpy as np
import pytest
from scipy import ndimage

from astrocore import median


@pytest.mark.parametrize("size", [3, 5])
@pytest.mark.parametrize("dtype", [np.float32, np.uint8, np.uint16, np.float64, np.int32])
def test_the_same_values_as_scipy(size, dtype):
    rng = np.random.default_rng(size)
    noise = rng.normal(1000, 30, (61, 83))
    spikes = np.where(rng.random(noise.shape) < 0.05, 60000, noise)
    ties = rng.integers(0, 4, noise.shape)                   # many equal values
    slope = np.add.outer(np.arange(61), np.arange(83))
    for img in (noise, spikes, ties, slope, np.zeros((61, 83))):
        a = np.clip(img, 0, np.iinfo(dtype).max if np.issubdtype(dtype, np.integer) else None).astype(dtype)
        got = median.median_filter(a, size)
        assert got.dtype == a.dtype
        np.testing.assert_array_equal(got, ndimage.median_filter(a, size=size, mode="nearest"))


def test_size_3_is_also_scipys_default_mode():
    a = np.random.default_rng(1).normal(0, 1, (40, 50)).astype(np.float32)
    np.testing.assert_array_equal(median.median_filter(a, 3), ndimage.median_filter(a, size=3))


@pytest.mark.parametrize("size", [3, 5])
@pytest.mark.parametrize("shape", [(1, 40), (40, 1), (2, 3), (7, 30), (8, 8), (9, 200)])
def test_small_and_narrow_pictures(shape, size):
    a = np.random.default_rng(2).normal(0, 1, shape).astype(np.float32)
    np.testing.assert_array_equal(median.median_filter(a, size), ndimage.median_filter(a, size=size, mode="nearest"))


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_values_that_are_no_numbers_go_to_scipy(bad, monkeypatch):
    import cv2
    monkeypatch.setattr(cv2, "medianBlur", lambda *a: pytest.fail("OpenCV got a value it can't sort"))
    a = np.random.default_rng(3).normal(0, 1, (30, 30)).astype(np.float32)
    a[10, 10] = bad
    np.testing.assert_array_equal(median.median_filter(a, 5), ndimage.median_filter(a, size=5, mode="nearest"))


def test_every_other_pixel_of_a_frame_and_a_big_endian_frame():
    """One colour of a Bayer mosaic is a view with gaps; a FITS file's numbers can be the other way round."""
    a = np.random.default_rng(4).normal(500, 20, (64, 96)).astype(np.float32)
    want = ndimage.median_filter(a[::2, 1::2], size=5, mode="nearest")
    np.testing.assert_array_equal(median.median_filter(a[::2, 1::2], 5), want)
    np.testing.assert_array_equal(median.median_filter(a[::2, 1::2].astype(">f4"), 5), want)

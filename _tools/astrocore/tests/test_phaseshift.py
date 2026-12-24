"""astrocore.phaseshift: phase correlation without OpenCV's half-pixel error on odd padded sizes (#1076)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.phaseshift import even_dft_size, phase_correlate  # noqa: E402

# (75, 81) and (435, 650) have a padded side of odd length; (434, 648) has none
SIZES = [(75, 81), (135, 125), (435, 650), (434, 648)]


def scene(h, w, dx=0, dy=0):
    big = np.random.default_rng(1).normal(0, 1, (h + 40, w + 40)).astype(np.float32)
    big = cv2.GaussianBlur(big, (0, 0), 2)
    return big[20 - dy:20 - dy + h, 20 - dx:20 - dx + w].copy()


@pytest.mark.parametrize("h,w", SIZES)
@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_a_picture_against_itself_and_moved(h, w, dtype):
    win = cv2.createHanningWindow((w, h), cv2.CV_32F)
    a = scene(h, w).astype(dtype)
    (dx, dy), resp = phase_correlate(a, a, win)
    assert abs(dx) < 0.01 and abs(dy) < 0.01 and resp > 0.8, (dx, dy, resp)
    (dx, dy), _ = phase_correlate(a, scene(h, w, dx=4, dy=-3).astype(dtype), win)
    assert abs(dx - 4) < 0.25 and abs(dy + 3) < 0.25, (dx, dy)


def test_padded_lengths_are_even_and_long_enough():
    for n in range(1, 3000):
        m = even_dft_size(n)
        assert m >= n and m % 2 == 0 and cv2.getOptimalDFTSize(m) == m, (n, m)


def test_pictures_of_different_sizes_are_refused():
    with pytest.raises(ValueError):
        phase_correlate(np.zeros((8, 8), np.float32), np.zeros((8, 9), np.float32))

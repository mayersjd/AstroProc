"""Rounding to 8 bits without steps (astrocore.dither, #1626)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import cvfiles, dither, render  # noqa: E402

SMOOTH = np.repeat(np.tile(np.linspace(0.10, 0.16, 900, dtype=np.float32), (600, 1))[..., None], 3, axis=2)     # 15 levels


def _steps(got8: np.ndarray, want01: np.ndarray) -> float:
    """What is left of the steps, in levels: the difference from the picture before rounding, after a 4 px blur."""
    d = cv2.GaussianBlur(got8.astype(np.float32) - want01 * 255, (0, 0), 4)[24:-24, 24:-24]
    return float((d - d.mean()).std())


def test_a_smooth_picture_has_no_steps():
    rounded = _steps((SMOOTH * 255 + 0.5).astype(np.uint8), SMOOTH)
    assert rounded > 0.2                                                  # the fault: 0.29 of a level, less the blur
    assert _steps(dither.to_uint8(SMOOTH), SMOOTH) < 0.2 * rounded


@pytest.mark.parametrize("quality,share", [(90, 0.8), (95, 0.6), (100, 0.5)])
def test_nor_has_its_jpeg(tmp_path, quality, share):
    """A stronger JPEG compression takes a part of the noise out again."""
    render.write_jpeg(tmp_path / "a.jpg", SMOOTH, quality)
    cvfiles.imwrite(tmp_path / "plain.jpg", (SMOOTH * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, quality])
    got, plain = (_steps(cvfiles.imread(tmp_path / f, -1)[..., ::-1], SMOOTH) for f in ("a.jpg", "plain.jpg"))
    assert got < share * plain, (got, plain)


def test_whole_levels_stay_as_they_are():
    """Black, white, and what was drawn in 8 bits: text and flat colours get no grain."""
    a = np.random.default_rng(0).integers(0, 256, (70, 90, 3)).astype(np.uint8)
    a[:20], a[20:30] = 0, 255
    assert np.array_equal(dither.to_uint8(a.astype(np.float32) / 255), a)
    assert np.array_equal(dither.to_uint8(a / 255), a)


def test_grey_stays_grey_and_every_run_is_the_same():
    a = dither.to_uint8(SMOOTH)
    assert np.array_equal(a[..., 0], a[..., 1]) and np.array_equal(a[..., 0], a[..., 2])
    assert np.array_equal(a, dither.to_uint8(SMOOTH.copy())) and np.array_equal(a[..., 0], dither.to_uint8(SMOOTH[..., 0]))


def test_the_brightness_doesnt_change_and_the_ends_hold():
    tall = np.full((2 * dither.SIZE + 7, dither.SIZE + 5), 0.3337, np.float32)           # more than one strip and one tile
    assert abs(dither.to_uint8(tall).mean() / 255 - 0.3337) < 1e-4
    odd = np.array([[np.nan, -1.0, 2.0, 0.9999]], np.float32)
    assert dither.to_uint8(odd)[0, :3].tolist() == [0, 0, 255] and dither.to_uint8(odd)[0, 3] >= 253

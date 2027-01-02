"""A spot on a close-up of the Sun's surface, with no limb in the frame: its penumbra isn't drawn as black as its umbra (#1779)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "astrocore"))
from solarproc import config  # noqa: E402
from solarproc import finish as F  # noqa: E402

CX, CY = 220, 180


def _close_up(spot: bool, n=480, colour=False):
    """Granulation of 3 %, and a spot: an umbra at 20 % and a penumbra at 75 % of the surface. Also each pixel's distance from it."""
    g = np.random.default_rng(5)
    t = cv2.GaussianBlur(g.normal(size=(n, n)).astype(np.float32), (0, 0), 2)
    x = 1 + 0.03 * t / t.std()
    yy, xx = np.mgrid[0:n, 0:n]
    d = np.hypot(xx - CX, yy - CY)
    if spot:
        x = np.where(d < 6, 0.2, np.where(d < 13, 0.75, x))
    x = (cv2.GaussianBlur(x.astype(np.float32), (0, 0), 0.8) + 0.002 * g.normal(size=(n, n))).astype(np.float32) * 1000
    return (np.dstack([x, x, x]) if colour else x), d


def _finished(img):
    final, rep, geo = F.finish_stack(img, np.full_like(img, 2.0), config.load_config()["finish"])
    assert not geo["fit"].get("ok")
    return final if final.ndim == 2 else final.mean(-1)


@pytest.mark.parametrize("colour", [False, True])
def test_a_penumbra_lies_between_umbra_and_surface(colour):
    img, d = _close_up(True, colour=colour)
    y = _finished(img)
    umbra, penumbra, surface = (float(np.median(y[m])) for m in (d < 4, (d > 8) & (d < 11), d > 30))
    assert umbra < 0.03 and 0.15 < penumbra < 0.35 and surface > 0.45, (umbra, penumbra, surface)
    img, d = _close_up(False, colour=colour)
    assert y[d > 30].std() > 0.65 * _finished(img)[d > 30].std()           # the surface keeps its contrast


def test_a_surface_without_spots_stays_as_it_was(monkeypatch):
    img, _d = _close_up(False)
    new = _finished(img)
    monkeypatch.setattr(F, "TOE", 0.0)
    assert np.array_equal(new, _finished(img))

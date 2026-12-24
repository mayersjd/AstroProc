"""The H-alpha and Ca-K finish (narrowband.py, #36), on synthetic data."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import lightpath  # noqa: E402
from solarproc import finish as F  # noqa: E402
from solarproc import narrowband as NB  # noqa: E402
from solarproc.config import DEFAULTS, load_config  # noqa: E402

H = W = 400
CX, CY, R = 200.0, 200.0, 140.0
PROMS = ((30.0, 0.05), (160.0, 0.03), (250.0, 0.06))        # (position angle on the image, deg; peak share of the disc)
FILAMENT = (CX - 30.0, CY + 40.0)


def halpha_sun(seed=1, noise=0.002):
    """An H-alpha Sun (linear, mono): a gently darkened disc with a mottled chromosphere and one dark filament,
    and three prominences beyond the limb a few percent as bright as the disc, over a dark sky."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rho = np.hypot(xx - CX, yy - CY) / R
    mu = np.sqrt(np.clip(1 - rho ** 2, 0, 1))
    tex = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 2.5)
    tex /= tex.std()
    disc = np.where(rho < 1, (1 - 0.3 * (1 - mu)) * (1 + 0.05 * tex), 0.0)
    fil = np.exp(-(((xx - FILAMENT[0]) * 0.8 + (yy - FILAMENT[1]) * 0.6) / 3.0) ** 2
                 - (((xx - FILAMENT[0]) * 0.6 - (yy - FILAMENT[1]) * 0.8) / 25.0) ** 2)
    disc *= 1 - 0.45 * fil
    prom = np.zeros((H, W), np.float32)
    for pa, peak in PROMS:
        a = np.radians(pa)
        px, py = CX + 1.06 * R * np.cos(a), CY - 1.06 * R * np.sin(a)
        prom += peak * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * 5.0 ** 2))
    prom *= rho >= 1
    img = 0.6 * (disc + prom) + 0.01
    img = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 1.0)
    return (img + rng.normal(0, noise, (H, W))).astype(np.float32)


def _nb(**kw):
    nb = copy.deepcopy(DEFAULTS["narrowband"])
    nb.update(kw)
    return nb


def _fc(**kw):
    fc = copy.deepcopy(DEFAULTS["finish"])
    fc.update(sharpen="none", orientation="as-shot")
    fc.update(kw)
    return fc


def _at(img, pa, rho=1.06):
    a = np.radians(pa)
    x, y = int(round(CX + rho * R * np.cos(a))), int(round(CY - rho * R * np.sin(a)))
    patch = img[y - 2:y + 3, x - 2:x + 3]
    return float(patch.mean())


def _crop_shift(rep):
    """The crop's offset: where the stack's (0, 0) is in the finished picture."""
    cx, cy = rep["crop"]["disc_centre"]
    half = rep["crop"]["size"] / 2
    return round(cx) - half, round(cy) - half


def test_a_red_only_picture_is_h_alpha_and_a_violet_one_ca_k():
    sun = halpha_sun()
    disc = np.hypot(*np.mgrid[0:H, 0:W][::-1] - np.array([[[CX]], [[CY]]])) < 0.9 * R
    bgr = np.dstack([0.05 * sun, 0.1 * sun, sun])
    assert lightpath.guess(bgr, disc)["light"] == "h-alpha"
    assert lightpath.guess(np.dstack([sun, 0.3 * sun, 0.25 * sun]), disc)["light"] == "ca-k"


def test_the_prominences_show_beside_a_disc_that_isnt_burnt_out():
    sun = halpha_sun()
    final, _inv, rep, _geo = NB.finish_stack(sun, None, _fc(), _nb(colour="grey"), "h-alpha", r_hint=R)
    ox, oy = _crop_shift(rep)
    assert rep["prominences"]["found"] and rep["prominences"]["boost"] > 3
    lum = final if final.ndim == 2 else final.mean(-1)
    for pa, _peak in PROMS:
        a = np.radians(pa)
        x, y = CX + 1.06 * R * np.cos(a) - ox, CY - 1.06 * R * np.sin(a) - oy
        v = float(lum[int(round(y)) - 2:int(round(y)) + 3, int(round(x)) - 2:int(round(x)) + 3].mean())
        assert v > 0.12, (pa, v)                              # plainly visible: 6 times the sky
    sky = float(lum[:12, :12].mean())
    assert sky < 0.02                                         # the sky stays black, not grain
    # one stretch for both (white light's) leaves them almost black
    wl, wrep, _ = F.finish_stack(sun, None, _fc(colour="neutral", flatten_limb=0.0), r_hint=R)
    wx, wy = _crop_shift(wrep)
    a = np.radians(PROMS[1][0])
    x, y = CX + 1.06 * R * np.cos(a) - wx, CY - 1.06 * R * np.sin(a) - wy
    assert float(wl[int(round(y)) - 2:int(round(y)) + 3, int(round(x)) - 2:int(round(x)) + 3].mean()) < 0.1


def test_the_disc_keeps_its_filament_and_the_join_leaves_no_ring():
    sun = halpha_sun()
    final, inv, rep, _geo = NB.finish_stack(sun, None, _fc(), _nb(colour="grey"), "h-alpha", r_hint=R)
    ox, oy = _crop_shift(rep)
    fx, fy = int(round(FILAMENT[0] - ox)), int(round(FILAMENT[1] - oy))
    fil = float(final[fy - 1:fy + 2, fx - 1:fx + 2].mean())
    around = float(final[fy - 1:fy + 2, fx + 25:fx + 31].mean())
    assert fil < 0.75 * around                                # the filament stays dark
    # no bright or dark ring at the limb: the profile across it falls monotonically (smoothed)
    a = np.radians(100.0)
    prof = [float(final[int(round(CY - r * R * np.sin(a) - oy)), int(round(CX + r * R * np.cos(a) - ox))])
            for r in np.linspace(0.9, 1.1, 21)]
    sm = np.convolve(prof, np.ones(3) / 3, mode="valid")
    assert all(b <= a_ + 0.04 for a_, b in zip(sm, sm[1:], strict=False)), prof
    # inverted: the filament is now bright against its surroundings; the prominences are unchanged
    assert inv is not None
    assert float(inv[fy - 1:fy + 2, fx - 1:fx + 2].mean()) > float(inv[fy - 1:fy + 2, fx + 25:fx + 31].mean())
    pa = PROMS[2][0]
    a = np.radians(pa)
    x, y = int(round(CX + 1.06 * R * np.cos(a) - ox)), int(round(CY - 1.06 * R * np.sin(a) - oy))
    assert abs(float(inv[y, x]) - float(final[y, x])) < 0.02


@pytest.mark.parametrize("light, order", [("h-alpha", (2, 1, 0)), ("ca-k", (0, 2, 1))])
def test_the_colour_is_the_lights_own(light, order):
    final, _inv, _rep, _geo = NB.finish_stack(halpha_sun(), None, _fc(), _nb(), light, r_hint=R)
    assert final.ndim == 3
    mid = final[int(CY) - 30:int(CY) + 30, int(CX) - 30:int(CX) + 30].reshape(-1, 3).mean(0)
    first, _second, last = order                             # BGR indices, brightest channel first
    assert mid[first] > mid[last] + 0.15, mid


def test_grey_and_no_inverted_when_asked():
    final, inv, rep, _geo = NB.finish_stack(halpha_sun(), None, _fc(), _nb(colour="grey", inverted=False),
                                            "h-alpha", r_hint=R)
    assert final.ndim == 2 and inv is None and rep["inverted"] is False


def test_a_close_up_with_no_limb_gets_the_discs_stretch():
    crop = halpha_sun()[120:280, 120:280]
    final, inv, rep, _geo = NB.finish_stack(crop, None, _fc(), _nb(), "h-alpha")
    assert final.shape[:2] == crop.shape and inv is not None
    assert "no limb" in rep["narrowband"]["limb"]


def test_the_settings_are_checked():
    cfg = load_config()
    assert cfg["narrowband"]["enabled"] is True and cfg["narrowband"]["prominence_level"] == "auto"
    for bad in ({"prominence_level": 2}, {"flatten_limb": 1.5}, {"gamma": 0}, {"prominence_extent": 0},
                {"colour": "pink"}):
        with pytest.raises(ValueError, match="narrowband"):
            load_config(overrides={"narrowband": bad})

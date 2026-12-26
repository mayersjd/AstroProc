"""The sky's gradient told from the comet's tail and coma (#1392): synthetic comets on known skies."""
import copy
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import finish as F  # noqa: E402  (first: cometproc finds astrocore)
from cometproc import skymodel as M  # noqa: E402
from cometproc.config import DEFAULTS  # noqa: E402

H, W = 852, 1112
XY, R_COMA = (600.0, 380.0), 123.0
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)
RHO, ANG = np.hypot(XX - XY[0], YY - XY[1]) + 2, np.degrees(np.arctan2(-(YY - XY[1]), XX - XY[0]))
FAR = RHO > 2 * R_COMA
CORNERS = {"lower left": (1 - XX / W) * YY / H, "lower right": XX / W * YY / H, "upper right": XX / W * (1 - YY / H)}


def _sky(anti, trail, mirrored=False):
    """locate.json's directions for tails at these angles on the picture; north is up."""
    s = -1 if mirrored else 1
    return {"north_deg": 90.0, "east_deg": 90.0 + 90 * s, "antisolar_pa_deg": s * (anti - 90) % 360,
            "neg_velocity_pa_deg": s * (trail - 90) % 360}


def _comet(corner="lower left", anti=1.0, trail=152.0, light=95.0, power=2.0, falloff=1.0):
    """A coma, an ion tail away from the Sun and a dust tail inside the fan, on a sky with one bright corner, in ADU:
    (picture, its sky, the ion tail, the dust tail)."""
    def off(a):
        return (ANG - a + 180) % 360 - 180
    sky = 100 + 5 * XX / W + (light * CORNERS[corner] ** power if light else 0)
    coma = 40 * (3 * R_COMA / RHO) ** falloff
    ion = 15 * np.exp(-(np.radians(off(anti)) * RHO / 14) ** 2 / 2) * (np.abs(off(anti)) < 60) * np.exp(-RHO / 2000)
    turn = (trail - anti + 180) % 360 - 180
    dust = 40 * np.exp(-(off(anti + 0.27 * turn) / 16) ** 2 / 2) * np.exp(-RHO / 500)
    img = (sky + coma + ion + dust)[..., None] * np.array([0.9, 1.0, 1.1]) + np.random.default_rng(1).normal(0, 3, (H, W, 3))
    return img.astype(np.float32), sky, ion, dust


def _error(img, sky, look):
    """The sky model's error in green, less its median: what is left in the picture as a false gradient, or
    taken from the comet."""
    fs = copy.deepcopy(DEFAULTS["finish"])
    r = F._sky(img, np.ones((H, W), bool), fs, R_COMA, XY, M.tail_fan(look) if look else None)
    e = r["model"][..., 1] - sky
    return e - np.median(e), r


CASES = [dict(corner=c, anti=a, trail=t) for c in CORNERS for a, t in ((1.0, 152.0), (85.0, 20.0), (200.0, 230.0))
         if not (c == "lower left" and a == 200.0)]


@pytest.mark.parametrize("case", CASES)
def test_the_gradient_goes_and_the_tails_stay(case):
    img, sky, ion, dust = _comet(**case)
    e, r = _error(img, sky, _sky(case["anti"], case["trail"]))
    before, _ = _error(img, sky, None)
    corner = CORNERS[case["corner"]] > 0.8
    assert r["fitted"] == "with the comet" and np.sqrt((e ** 2).mean()) < 0.5 * np.sqrt((before ** 2).mean())
    assert abs(np.median(e[corner])) < 15 < -np.median(before[corner])       # of the corner's 60 to 95 ADU
    assert abs(np.median(e[(ion > 8) & FAR])) < 4                            # of the ion tail's 15
    assert abs(np.median(e[(dust > 10) & FAR])) < 9                          # of the dust tail's 40


def test_a_bright_corner_stays_in_without_the_fan():
    """The way before: the corner passes for nebula. Kept for nights without Horizons or north."""
    img, sky, _, _ = _comet()
    e, r = _error(img, sky, None)
    assert r["fitted"] == "darkest cells" and np.median(e[CORNERS["lower left"] > 0.8]) < -15


@pytest.mark.parametrize("falloff", [0.8, 1.3, 1.6])
def test_a_coma_that_is_not_quite_one_over_r(falloff):
    img, sky, _, _ = _comet(falloff=falloff)
    e, _ = _error(img, sky, _sky(1.0, 152.0))
    assert np.sqrt((e[FAR] ** 2).mean()) < 6


def test_a_flat_sky_stays_flat():
    img, sky, _, _ = _comet(light=0)
    e, _ = _error(img, sky, _sky(1.0, 152.0))
    assert np.abs(e).max() < 1.5


@pytest.mark.parametrize("mirrored", [False, True])
def test_the_fan_on_the_picture(mirrored):
    start, width = M.tail_fan(_sky(350.0, 40.0, mirrored))
    assert start == pytest.approx(350 - M.FAN_MARGIN) and width == pytest.approx(50 + 2 * M.FAN_MARGIN)
    a = np.radians([15.0, 200.0, 45.0, 345.0, 55.0])
    got = M.in_fan(XY[0] + 100 * np.cos(a), XY[1] - 100 * np.sin(a), XY, (start, width))
    assert got.tolist() == [True, False, True, True, False]


@pytest.mark.parametrize("sky", [{}, {"north_deg": 90.0, "east_deg": 180.0},
                                 {**_sky(1, 2), "antisolar_pa_deg": None}, {**_sky(1, 2), "north_deg": float("nan")}])
def test_no_fan_without_the_directions(sky):
    assert M.tail_fan(sky) is None


def test_too_few_cells_take_the_other_way():
    img, _, _, _ = _comet()
    fs = copy.deepcopy(DEFAULTS["finish"])
    valid = np.zeros((H, W), bool)
    valid[:120, :200] = True
    assert F._sky(img, valid, fs, R_COMA, XY, (0.0, 90.0))["fitted"] == "darkest cells"

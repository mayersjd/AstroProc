"""A finish others can teach (#324): a reference made from a hand-finished picture of the Moon, and the finish
using it."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import sources, synthetic  # noqa: E402
from astrocore.lucky import teach as T  # noqa: E402
from astrocore.lucky.imgutil import to_lum, to_uint16  # noqa: E402
from lunarproc import cli  # noqa: E402
from lunarproc import finish as F  # noqa: E402
from lunarproc import pipeline as P  # noqa: E402
from lunarproc.config import DEFAULTS  # noqa: E402
from lunarproc.teach import TEACHER, colour_of  # noqa: E402
from astrocore import layout  # noqa: E402

HAND = {"sharpen_strength": 1.5, "sharpen_cut": 0.7, "terminator_lift": 0.8, "contrast": 1.2, "gamma": 1.3}


def _stack(seed=1):
    truth = synthetic.moon(380, 380, 190, 190, 150, phase_deg=60, seed=seed)
    rng = np.random.default_rng(seed)
    return (cv2.GaussianBlur(truth, (0, 0), 1.5) + rng.normal(0, 0.003, truth.shape)).astype(np.float32)


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    d = tmp_path_factory.mktemp("teach")
    stack = _stack()
    fc = dict(copy.deepcopy(DEFAULTS["finish"]), **HAND)
    geo = F.measure(to_lum(stack))
    sharp, _ = F.sharpen(stack, None, fc, geo)
    y, _ = F.tone(sharp, fc, geo)
    sources.imwrite(d / "stack_linear.tif", stack)
    sources.imwrite(d / "hand.tif", to_uint16(y[20:360, 15:370]))       # a crop: stands in for a picture made by hand
    return d


def test_the_fit_reproduces_the_hand_made_look(pair):
    got = T.fit_pair(TEACHER, pair / "stack_linear.tif", pair / "hand.tif", copy.deepcopy(DEFAULTS["finish"]),
                     "white-light", log=lambda *a: None)
    assert got["difference_unfitted"] > 2 * got["difference"] and got["difference"] < 0.15, got
    assert got["offset_px"] == pytest.approx([15, 20], abs=0.3) and got["colour"] == "neutral"
    assert abs(got["params"]["terminator_lift"] - HAND["terminator_lift"]) <= 0.3


def test_a_coloured_picture_leaves_the_colour_alone():
    where = np.ones((40, 40), bool)
    grey = np.full((40, 40, 3), 0.4, np.float32)
    assert colour_of(grey, where) == "neutral" and colour_of(grey[..., 0], where) == "neutral"
    assert colour_of(np.dstack([grey[..., 0] * t for t in (1.2, 1.0, 0.8)]), where) is None


def test_the_finish_starts_from_the_reference(tmp_path):
    ref = T.combine(TEACHER, [{"light": "white-light", "colour": "neutral", "params": HAND}], "test")
    T.save(ref, tmp_path / "ref.json")
    fc = dict(copy.deepcopy(DEFAULTS["finish"]), reference=str(tmp_path / "ref.json"), contrast=0.9)
    result = {"warnings": []}
    got = P._with_reference(fc, "white-light", result)
    assert got["terminator_lift"] == HAND["terminator_lift"] and got["contrast"] == 0.9
    assert result["reference"]["kept_as_set"] == ["contrast"]
    result = {"warnings": []}
    assert P._with_reference(fc, "red", result) == fc and "no red settings" in result["warnings"][0]


def test_fit_command(pair, tmp_path):
    out = tmp_path / "ref.json"
    assert cli.main(["fit", str(layout.at(pair, "stack_linear.tif")), str(pair / "hand.tif"), "--out", str(out)]) == 0
    ref = json.loads(out.read_text())
    assert ref["name"] == "the Moon by hand" and "white-light" in ref["lights"] and ref["made_with"].startswith("lunarproc")
    assert cli.main(["fit", str(pair / "missing.tif"), str(pair / "hand.tif"), "--out", str(out)]) == 2

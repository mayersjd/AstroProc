"""A finish others can teach (#321): a reference made from a hand-finished picture, and the finish using it."""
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
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import sources, synthetic  # noqa: E402
from astrocore.lucky.imgutil import to_lum, to_uint16  # noqa: E402
from solarproc import cli  # noqa: E402
from solarproc import finish as F  # noqa: E402
from solarproc import pipeline as P  # noqa: E402
from astrocore.lucky import teach as T  # noqa: E402
from solarproc.teach import TEACHER, colour_of  # noqa: E402
from solarproc.config import DEFAULTS  # noqa: E402
from astrocore import layout  # noqa: E402

HAND = {"sharpen_strength": 1.6, "sharpen_cut": 0.7, "flatten_limb": 0.5, "contrast": 2.0, "gamma": 1.4}


def _stack(seed=2):
    truth = synthetic.sun(400, 400, 200, 200, 160, seed=seed, spots=((0.2, -0.1, 0.03, 0.85), (-0.3, 0.25, 0.02, 0.8)))
    rng = np.random.default_rng(seed)
    return (cv2.GaussianBlur(truth, (0, 0), 1.6) + rng.normal(0, 0.003, truth.shape)).astype(np.float32)


def _by_hand(stack, params, colour="neutral"):
    """The stack finished with known settings, cropped: stands in for a picture made by hand."""
    fc = dict(copy.deepcopy(DEFAULTS["finish"]), **params, colour=colour)
    geo = F.measure(to_lum(stack))
    sharp, _ = F.sharpen(stack, None, fc, geo)
    y, _ = F.tone(sharp, fc, geo)
    return y[25:375, 30:380]


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    d = tmp_path_factory.mktemp("teach")
    stack = _stack()
    sources.imwrite(d / "stack_linear.tif", stack)
    sources.imwrite(d / "hand.tif", to_uint16(_by_hand(stack, HAND)))
    return d


def test_the_fit_reproduces_the_hand_made_look(pair):
    got = T.fit_pair(TEACHER, pair / "stack_linear.tif", pair / "hand.tif", copy.deepcopy(DEFAULTS["finish"]),
                     "white-light", log=lambda *a: None)
    assert got["difference_unfitted"] > 0.5 and got["difference"] < 0.1, got
    assert got["offset_px"] == pytest.approx([30, 25], abs=0.3) and got["colour"] == "neutral"
    # the settings that matter most come back close to the ones used
    assert abs(got["params"]["flatten_limb"] - HAND["flatten_limb"]) <= 0.25
    assert abs(got["params"]["gamma"] - HAND["gamma"]) <= 0.3


def test_the_colour_given_is_recognised():
    where = np.ones((50, 50), bool)
    grey = np.full((50, 50, 3), 0.5, np.float32)
    warm = np.dstack([grey[..., 0] * t for t in F.SOLAR_TINT_BGR])
    assert colour_of(grey, where) == "neutral" and colour_of(warm, where) == "solar"
    assert colour_of(np.dstack([grey[..., 0] * t for t in (1.0, 0.7, 0.4)]), where) == "as-shot"


def test_a_resized_or_unrelated_result_is_refused(pair):
    stack = T.read_picture(layout.at(pair, "stack_linear.tif"))
    with pytest.raises(ValueError, match="resized"):
        T.align_to_stack(stack, cv2.resize(stack, (500, 500)))
    with pytest.raises(ValueError, match="does not match"):
        T.align_to_stack(stack, np.random.default_rng(1).random((200, 200)).astype(np.float32))


def test_pairs_are_averaged_per_kind_of_light():
    pairs = [{"light": "white-light", "colour": "neutral", "params": dict(HAND, sharpen_strength=1.0)},
             {"light": "white-light", "colour": "neutral", "params": dict(HAND, sharpen_strength=4.0)},
             {"light": "h-alpha", "colour": "as-shot", "params": dict(HAND, gamma=2.0)}]
    ref = T.combine(TEACHER, pairs, "test")
    assert set(ref["lights"]) == {"white-light", "h-alpha"}
    assert ref["lights"]["white-light"]["params"]["sharpen_strength"] == pytest.approx(2.0)   # a ratio: geometric mean
    assert ref["lights"]["h-alpha"]["params"]["gamma"] == 2.0 and ref["lights"]["h-alpha"]["colour"] == "as-shot"


def test_the_finish_starts_from_the_reference_and_explicit_settings_win(tmp_path):
    ref = T.combine(TEACHER, [{"light": "white-light", "colour": "solar", "params": HAND}], "test")
    T.save(ref, tmp_path / "ref.json")
    fc = dict(copy.deepcopy(DEFAULTS["finish"]), reference=str(tmp_path / "ref.json"), gamma=2.2)
    result = {"warnings": []}
    got = P._with_reference(fc, "white-light", result)
    assert got["contrast"] == HAND["contrast"] and got["colour"] == "solar" and got["gamma"] == 2.2
    assert result["reference"]["kept_as_set"] == ["gamma"]
    result = {"warnings": []}
    assert P._with_reference(fc, "ca-k", result) == fc and "no ca-k settings" in result["warnings"][0]
    fc["reference"] = str(tmp_path / "missing.json")
    result = {"warnings": []}
    assert P._with_reference(fc, "white-light", result) == fc and "not used" in result["warnings"][0]


def test_fit_command_writes_and_adds_to_a_reference(pair, tmp_path):
    out = tmp_path / "ref.json"
    assert cli.main(["fit", str(layout.at(pair, "stack_linear.tif")), str(pair / "hand.tif"), "--out", str(out),
                     "--name", "a test"]) == 0
    ref = json.loads(out.read_text())
    assert ref["name"] == "a test" and len(ref["pairs"]) == 1 and "white-light" in ref["lights"]
    # the same pair again replaces itself; another kind of light is added beside it
    assert cli.main(["fit", str(layout.at(pair, "stack_linear.tif")), str(pair / "hand.tif"), "--out", str(out)]) == 0
    assert cli.main(["fit", str(layout.at(pair, "stack_linear.tif")), str(pair / "hand.tif"), "--out", str(out),
                     "--light", "h-alpha"]) == 0
    ref = json.loads(out.read_text())
    assert len(ref["pairs"]) == 2 and set(ref["lights"]) == {"white-light", "h-alpha"}
    assert cli.main(["fit", str(pair / "nothing.tif"), str(pair / "hand.tif"), "--out", str(out)]) == 2

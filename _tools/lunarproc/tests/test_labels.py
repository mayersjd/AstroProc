"""The named features near the terminator on the finished picture (labels.py, #325). Which ones they are is
astrocore.moonfeatures's: astrocore/tests/test_moonfeatures.py."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from lunarproc import labels as L  # noqa: E402
from lunarproc.config import load_config  # noqa: E402


def _moon(colong, lib_lon=0.0, lib_lat=0.0, sub_lat=0.0, p=0.0):
    return {"colongitude_deg": colong, "subsolar_lat_deg": sub_lat, "libration_lon_deg": lib_lon,
            "libration_lat_deg": lib_lat, "P_deg": p}


def test_celestial_north_turns_the_moons_pole_by_its_axis():
    pole = {"x": 0.0, "y": 1.0}
    assert L.picture_xy(pole, (100.0, 100.0), 50.0, "lunar", 20.0) == pytest.approx((100.0, 50.0))
    x, y = L.picture_xy(pole, (100.0, 100.0), 50.0, "celestial", 20.0)
    # the axis's north end at position angle 20 deg: up and towards the sky's east, on the left
    assert x == pytest.approx(100 - 50 * math.sin(math.radians(20)))
    assert y == pytest.approx(100 - 50 * math.cos(math.radians(20)))


def test_placement_needs_a_whole_disc_turned_to_north():
    frep = {"crop": {"size": 400, "disc_centre": [312.3, 287.8]}, "limb": {"ok": True, "r": 180.0}}
    centre, r, how = L.placement({"orientation": {"asked": "lunar", "rotation_deg": 12.0}}, frep)
    assert centre == pytest.approx((200.3, 199.8)) and r == 180.0 and how == "lunar"
    assert L.placement({"orientation": {"asked": "as-shot", "rotation_deg": None}}, frep) is None
    assert L.placement({"orientation": {"asked": "celestial", "rotation_deg": None}}, frep) is None
    assert L.placement({"orientation": {"asked": "lunar", "rotation_deg": 0.0}}, {"limb": {"ok": True}}) is None


def test_the_picture_marks_each_feature_where_it_sits():
    img = np.zeros((400, 400), np.uint8)
    feats = L.near_terminator(_moon(0.0), count=3)
    out = L.draw(img, feats, ((200.0, 200.0), 180.0, "lunar"), 0.0)
    assert out.shape == (400, 400, 3)
    for f in feats:
        px, py = L.picture_xy(f, (200.0, 200.0), 180.0, "lunar", 0.0)
        patch = out[max(0, round(py) - 4):round(py) + 5, max(0, round(px) - 30):round(px) + 30]
        assert (patch[..., 2] > 200).any()                       # yellow near it


def test_the_settings_are_checked():
    cfg = load_config()
    assert cfg["labels"] == {"count": 12, "sun_max_deg": 10.0, "picture": False}
    with pytest.raises(ValueError, match="labels.count"):
        load_config(overrides={"labels": {"count": -1}})
    with pytest.raises(ValueError, match="labels.sun_max_deg"):
        load_config(overrides={"labels": {"sun_max_deg": 0}})

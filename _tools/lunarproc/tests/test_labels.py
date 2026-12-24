"""The named features near the terminator (labels.py, #325)."""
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


def _named(name):
    return next(r for r in L.catalogue() if r["name"] == name)


def test_the_catalogue_has_the_large_features_where_they_are():
    cat = L.catalogue()
    assert 1000 < len(cat) < 2000
    assert all(a["km"] >= b["km"] for a, b in zip(cat, cat[1:], strict=False))
    assert all(r["km"] >= 20 for r in cat if r["type"] == "Crater")
    assert not any(r["name"].endswith((" A", " B", " C")) for r in cat if r["type"] == "Crater")
    cop, tycho = _named("Copernicus"), _named("Tycho")
    assert (cop["lat"], cop["lon"]) == (9.7, -20.1) and 90 <= cop["km"] <= 96
    assert (tycho["lat"], tycho["lon"]) == (-43.4, -11.1)
    assert _named("Schrödinger")["type"] == "Crater"                  # names keep their accents
    assert {"Mare", "Montes", "Vallis"} <= {r["type"] for r in cat}


@pytest.mark.parametrize("lon, want", [(0.0, 0.0), (30.0, 30.0), (-30.0, -30.0), (90.0, 90.0), (-120.0, -60.0)])
def test_the_suns_altitude_at_first_quarter(lon, want):
    # colongitude 0: the morning terminator on the central meridian, the Sun overhead at 90 E
    assert float(L.sun_altitude_deg(0.0, lon, 0.0, 0.0)) == pytest.approx(want, abs=1e-9)


def test_the_suns_altitude_falls_towards_the_poles():
    h = L.sun_altitude_deg(np.array([0.0, 45.0, 80.0]), 90.0, 0.0, 0.0)
    assert np.allclose(h, [90.0, 45.0, 10.0])
    assert float(L.sun_altitude_deg(90.0, 0.0, 123.0, 1.5)) == pytest.approx(1.5)   # the pole: the Sun's latitude


def test_the_disc_view_puts_crisium_east_and_the_pole_north():
    cr = _named("Mare Crisium")
    x, y, cosc = L.disc_xy(cr["lat"], cr["lon"], 0.0, 0.0)
    assert x > 0.7 and 0 < y < 0.4 and cosc > 0
    _x, y, _c = L.disc_xy(90.0, 0.0, 0.0, 0.0)
    assert y == pytest.approx(1.0)
    # libration east brings the east limb in: a feature just past it comes into view
    assert L.disc_xy(0.0, 93.0, 0.0, 0.0)[2] < 0 < L.disc_xy(0.0, 93.0, 0.0, 6.0)[2]


def test_first_quarter_lists_the_largest_features_at_sunrise():
    got = L.near_terminator(_moon(0.0), count=10, sun_max_deg=10.0)
    assert len(got) == 10
    assert [f["km"] for f in got] == sorted((f["km"] for f in got), reverse=True)
    for f in got:
        assert -1.0 <= f["sun_deg"] <= 10.0 and f["when"] == "sunrise"
        assert -1.5 <= f["lon"] <= 10.5 or abs(f["lat"]) > 60     # near the central meridian, or near a pole
    names = {f["name"] for f in got}
    assert "Ptolemaeus" in names or "Hipparchus" in names or "Albategnius" in names


def test_last_quarter_is_sunset():
    got = L.near_terminator(_moon(180.0), count=8)
    assert got and all(f["when"] == "sunset" for f in got)


def test_far_side_features_are_left_out_and_small_ones_on_a_small_picture():
    for f in L.near_terminator(_moon(270.0), count=50):            # new Moon: the terminators lie on the limbs
        assert L.disc_xy(f["lat"], f["lon"], 0.0, 0.0)[2] > 0.05
    big = L.near_terminator(_moon(30.0), count=200)
    small = L.near_terminator(_moon(30.0), count=200, r_px=100)
    assert len(small) < len(big)
    assert all(f["km"] / L.MOON_RADIUS_KM * 100 >= L.MIN_SIZE_PX for f in small)


def test_no_count_or_no_moon_gives_nothing():
    assert L.near_terminator(_moon(0.0), count=0) == []
    assert L.near_terminator(None) == []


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
    assert L._ascii("Schrödinger") == "Schrodinger"


def test_the_settings_are_checked():
    cfg = load_config()
    assert cfg["labels"] == {"count": 12, "sun_max_deg": 10.0, "picture": False}
    with pytest.raises(ValueError, match="labels.count"):
        load_config(overrides={"labels": {"count": -1}})
    with pytest.raises(ValueError, match="labels.sun_max_deg"):
        load_config(overrides={"labels": {"sun_max_deg": 0}})

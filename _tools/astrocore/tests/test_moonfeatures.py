"""The Moon's named features (astrocore/moonfeatures.py): where they are and how the Sun stands over them, against
predictions other people published."""
import datetime as dt
import math

import numpy as np
import pytest

from astrocore import moonfeatures as L
from astrocore import sunmoon as sm

UTC = dt.timezone.utc


def _t(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC)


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


@pytest.mark.parametrize("when, colongitude", [
    ("2007-01-26T00:14", 357.8), ("2007-03-26T05:35", 358.7), ("2007-05-24T06:51", 359.2),
    ("2007-07-22T04:20", 358.9), ("2007-09-19T01:39", 358.1), ("2007-11-17T02:50", 357.6)])
def test_the_lunar_x_of_2007(when, colongitude):
    """Larry Phillips's predictions with LTVT for the moment the Sun stands 1.5 degrees over Werner (in Chapman 2007,
    table III). The Sun climbs 0.03 degrees in about 4 minutes there."""
    m, w = sm.moon_disc(_t(when)), L.find("Werner")
    assert m["colongitude_deg"] == pytest.approx(colongitude, abs=0.1)
    assert float(L.sun_altitude_deg(w["lat"], w["lon"], m["colongitude_deg"], m["subsolar_lat_deg"])) \
        == pytest.approx(1.5, abs=0.05)
    assert L.morning(w["lon"], m["colongitude_deg"])


@pytest.mark.parametrize("when, libration", [
    ("2026-01-07T12", 7.0), ("2026-02-11T11", 6.9), ("2026-05-12T19", 7.9), ("2026-06-10T11", 8.5),
    ("2026-07-08T19", 8.6), ("2026-08-18T08", 8.4)])
def test_the_largest_librations_of_2026(when, libration):
    """The almanac of Urania gives the hour and size of each largest libration."""
    def size(t):
        m = sm.moon_disc(t)
        return math.degrees(math.acos(math.cos(math.radians(m["libration_lon_deg"]))
                                      * math.cos(math.radians(m["libration_lat_deg"]))))
    t = _t(when + ":00")
    assert size(t) == pytest.approx(libration, abs=0.07)
    assert max(range(-36, 37, 2), key=lambda h: size(t + dt.timedelta(hours=h))) in (-2, 0, 2)


def test_the_libration_from_a_site():
    """Quaglia et al. (2021) give it for their site near Vale, Oregon, at the 2017 eclipse: 5.200 and -0.172."""
    lib = L.site_libration(dt.datetime(2017, 8, 21, 17, 25, 50, tzinfo=UTC), 43.9530, -117.2194, 711.0)
    assert lib == pytest.approx((5.200, -0.172), abs=0.05)
    m = sm.moon_disc(dt.datetime(2017, 8, 21, 17, 25, 50, tzinfo=UTC))
    assert 0.1 < math.hypot(lib[0] - m["libration_lon_deg"], lib[1] - m["libration_lat_deg"]) < 1.1


def test_the_earths_height_says_how_well_a_feature_shows():
    assert float(L.earth_altitude_deg(0.0, 0.0, 0.0, 0.0)) == pytest.approx(90)
    assert float(L.earth_altitude_deg(0.0, -60.0, 0.0, 0.0)) == pytest.approx(30)
    o = L.find("Mare Orientale")                       # at the western edge: a western libration shows it
    assert float(L.earth_altitude_deg(o["lat"], o["lon"], 0.0, 0.0)) < 0 < float(
        L.earth_altitude_deg(o["lat"], o["lon"], -5.0, -7.0))


@pytest.mark.parametrize("asked, name", [
    ("copernicus", "Copernicus"), ("  RUPES  recta ", "Rupes Recta"), ("Straight Wall", "Rupes Recta"),
    ("schrodinger", "Schrödinger"), ("Alpine Valley", "Vallis Alpes"), ("orientale", "Mare Orientale"),
    ("golden handle", "Sinus Iridum")])
def test_features_are_found_by_the_names_people_use(asked, name):
    assert L.find(asked)["name"] == name


def test_an_unknown_name_gets_suggestions():
    assert L.find("Copernikus") is None and "Copernicus" in L.like("Copernikus")
    assert L.find("") is None and L.like("") == []
    assert L.find("mare") is None and len(L.like("mare")) == 5
    assert all(L.find(n)["name"] == n for n in set(L.OTHER_NAMES.values()))


def test_names_lose_their_accents_on_request():
    assert L.plain("Schrödinger") == "Schrodinger"

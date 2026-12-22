"""Finding the planet from the capture time and the disc (identify.py), on drawn discs with known answers."""
import datetime as dt
import math

import numpy as np
import pytest

from planetproc import gearcheck, identify, pipeline
from astrocore import planets as P  # noqa: E402,I001 - planetproc finds astrocore first

UTC = dt.timezone.utc
JUPITER_OPPOSITION = dt.datetime(2026, 1, 10, 5, tzinfo=UTC)    # Venus and Mars are behind the Sun
VENUS_CRESCENT = dt.datetime(2023, 6, 29, 2, tzinfo=UTC)        # Venus 42 deg from the Sun, a third lit
SATURN_OPEN = dt.datetime(2020, 6, 3, 8, tzinfo=UTC)            # Saturn's rings tilted 21 deg


def _disc(n, cx, cy, a, b, lit=1.0, ang=0.0):
    """A limb-darkened elliptical disc (semi-axes a, b px) lit `lit` of the way across its width, with
    the terminator an ellipse (as a phase looks), on an n x n frame."""
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    u, v = ((x - cx) * ca + (y - cy) * sa) / a, (-(x - cx) * sa + (y - cy) * ca) / b
    r2 = u * u + v * v
    inside = r2 <= 1
    # lit side: v from -1 up to the terminator at v = (2 lit - 1) * sqrt(1 - u^2)
    term = (2 * lit - 1) * np.sqrt(np.clip(1 - u * u, 0, 1))
    on = inside & (v <= term) if lit < 1 else inside
    return np.where(on, 0.4 + 0.6 * np.sqrt(np.clip(1 - r2, 0, 1)), 0.0)


def _saturn(n, scale, t):
    """Saturn's globe and A ring as seen at t, at `scale` arcsec/px."""
    ang = P.builtin("Saturn", t)["ang_diam"] / scale
    b = math.radians(abs(P.saturn_ring_tilt(t)))
    c = n / 2
    img = _disc(n, c, c, ang / 2, ang / 2 * P.POLAR_RATIO["Saturn"])
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    r = np.hypot((x - c) / (ang / 2), (y - c) / (ang / 2 * math.sin(b)))
    ring = (r >= 1.53) & (r <= P.SATURN_RING_RATIO)
    return np.maximum(img, np.where(ring, 0.7, 0.0))


def _blur(img):
    import cv2
    return cv2.GaussianBlur(img.astype(np.float32), (0, 0), 1.2)


def _meas(img):
    return dict(gearcheck.measure_disc(img), symmetry=identify.symmetry(img))


def test_the_sky_matches_known_events():
    # Jupiter at opposition on 2026-01-10; Venus at inferior conjunction on 2023-08-13 (a thin crescent)
    assert identify.sky("Jupiter", JUPITER_OPPOSITION)["elongation"] > 179
    v = identify.sky("Venus", dt.datetime(2023, 8, 13, 12, tzinfo=UTC))
    assert v["elongation"] < 9 and v["lit"] < 0.02 and v["ang_diam"] > 57
    # Mercury at its greatest elongation of 2023-08-10: 27 deg, about half lit
    m = identify.sky("Mercury", dt.datetime(2023, 8, 10, tzinfo=UTC))
    assert 26.5 < m["elongation"] < 28 and 0.4 < m["lit"] < 0.6


def test_altitude():
    # the celestial pole stands at the site's latitude; a star on the meridian at 90 - |lat - dec|
    t = dt.datetime(2026, 3, 1, 3, tzinfo=UTC)
    assert identify.altitude(0.0, 90.0, t, 40.0, -75.0) == pytest.approx(40.0, abs=1e-6)
    lst = (280.46061837 + 360.98564736629 * (P.jd(t) - 2451545.0) - 75.0) % 360.0
    assert identify.altitude(lst, 10.0, t, 40.0, -75.0) == pytest.approx(60.0, abs=1e-6)


def test_jupiter_by_its_size():
    scale = 0.25
    d = P.builtin("Jupiter", JUPITER_OPPOSITION)["ang_diam"] / scale
    img = _blur(_disc(320, 160, 160, d / 2, d / 2 * P.POLAR_RATIO["Jupiter"]))
    found = identify.identify(_meas(img), scale, JUPITER_OPPOSITION)
    assert found["planet"] == "Jupiter"
    assert "size" in found["from"] and "capture time" in found["from"]
    assert "from the Sun" in found["ruled_out"]["Venus"]          # behind the Sun that night
    assert "would measure" in found["ruled_out"]["Saturn"]


def test_venus_by_its_phase():
    # a third-lit Venus, 32" across, at 0.15"/px: Jupiter is about the same size that night, but round
    scale = 0.15
    s = identify.sky("Venus", VENUS_CRESCENT)
    d = s["ang_diam"] / scale
    img = _blur(_disc(300, 150, 150, d / 2, d / 2, lit=s["lit"], ang=30))
    found = identify.identify(_meas(img), scale, VENUS_CRESCENT)
    assert found["planet"] == "Venus", found
    assert "shape" in found["from"]
    assert "round" in found["ruled_out"]["Jupiter"]
    assert "lopsided" in found["ruled_out"]["Saturn"]          # its rings, nearly closed, look about as narrow


def test_symmetry():
    whole = identify.symmetry(_blur(_disc(200, 100, 100, 60, 56)))
    half = identify.symmetry(_blur(_disc(200, 100, 100, 60, 60, lit=0.5)))
    assert whole > 0.95 and half < 0.75
    assert identify.symmetry(_blur(_saturn(280, 0.2, SATURN_OPEN))) > 0.9
    # the margin under MIN_SYMMETRY that whole discs keep, small ones included
    for r in (16, 30, 60):
        assert identify.symmetry(_blur(_disc(200, 100, 100, r, r, lit=0.85))) > identify.MIN_SYMMETRY + 0.05


def test_saturn_by_its_rings_and_size():
    scale = 0.2
    img = _blur(_saturn(280, scale, SATURN_OPEN))
    found = identify.identify(_meas(img), scale, SATURN_OPEN)
    assert found["planet"] == "Saturn", found


def test_a_round_disc_without_a_scale_stays_unknown():
    # with no image scale a round disc could be Jupiter, Mars or Saturn's globe: no guess
    img = _blur(_disc(200, 100, 100, 60, 57))
    found = identify.identify(_meas(img), None, JUPITER_OPPOSITION)
    assert found["planet"] is None
    assert "Jupiter" in found["left"] and len(found["left"]) > 1
    assert "it could be" in identify.describe(found)


def test_below_the_horizon_is_ruled_out():
    # from 40 N at 05 UTC on 2026-01-10 (midnight on the US east coast) Jupiter is up; Saturn has set
    site = {"latitude": 40.0, "longitude": -75.0}
    found = identify.identify(None, None, JUPITER_OPPOSITION, site)
    assert "below the horizon" in found["ruled_out"]["Saturn"]
    assert "Jupiter" in found["left"]


def test_no_time_and_no_disc_names_nothing():
    found = identify.identify(None, None, None)
    assert found["planet"] is None and found["from"] is None and len(found["left"]) == 7


def test_the_capture_is_named_after_the_planet_found(monkeypatch):
    scale = 0.25
    d = P.builtin("Jupiter", JUPITER_OPPOSITION)["ang_diam"] / scale
    img = _blur(_disc(320, 160, 160, d / 2, d / 2 * P.POLAR_RATIO["Jupiter"]))
    monkeypatch.setattr(gearcheck, "reference_image", lambda fs: img)
    rec = {"planet": "Unknown", "start_utc": "2026-01-10T05:00:00", "duration_s": 120}
    result = {"planet": "Unknown", "warnings": []}
    cfg = {"general": {"targets": list(P.EQ_DIAMETER_KM)}}
    logged = []
    prog = type("P", (), {"log": lambda self, m: logged.append(m)})()
    lum = pipeline._find_planet(rec, None, cfg, {"expected_scale_arcsec_px": scale}, result, prog)
    assert lum is img
    assert rec["planet"] == result["planet"] == "Jupiter"
    assert result["planet_found"]["planet"] == "Jupiter"
    assert "system_II" in result["central_meridian"]
    assert any("planet: Jupiter" in m for m in logged)
    assert any("gear check can't also check" in w for w in result["warnings"])

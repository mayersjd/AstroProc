"""The planets' central meridian longitudes against Meeus's worked examples (Astronomical Algorithms,
2nd ed.: Example 42.a for Mars, p. 291, and 43.a for Jupiter, p. 295)."""
import datetime as dt
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import planets as P  # noqa: E402


def utc(jde: float) -> dt.datetime:
    """The UTC moment of a Julian Ephemeris Day (TT), as central_meridian takes it."""
    j2000 = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)
    return j2000 + dt.timedelta(days=jde - 2451545.0, seconds=-P.TT_MINUS_UTC_S)


def phase(planet: str, t: dt.datetime) -> float:
    """Meeus's correction (deg) from the geometric central meridian to the illuminated disc's."""
    x, y, z = P.geocentric(planet, t)
    delta = math.sqrt(x * x + y * y + z * z)
    T = (P.jd(t) - 2451545.0) / 36525.0
    r = math.sqrt(sum(v * v for v in P.helio(planet, T)))
    R = math.sqrt(sum(v * v for v in P.helio("Earth", T)))
    return math.degrees((2 * r * delta + R * R - r * r - delta * delta) / (4 * r * delta))


def test_jupiter_systems_i_and_ii_match_meeus():
    t = utc(2448972.50068)                    # 1992 December 16, 0h TD
    c = phase("Jupiter", t)
    assert c == pytest.approx(0.43, abs=0.01)
    assert P.central_meridian("Jupiter", t, "system_I") + c == pytest.approx(268.06, abs=0.1)
    assert P.central_meridian("Jupiter", t, "system_II") + c == pytest.approx(72.74, abs=0.1)


def test_mars_matches_meeus_with_his_pole_and_rotation(monkeypatch):
    # Meeus gives Mars's pole in the ecliptic of date (352.9065 + 1.17330 T, 63.28181 - 0.00394 T) and
    # W = 11.504 + 350.89200025 d from JDE 2433282.5; on the equator of J2000 and from J2000 here
    t = utc(2448935.500683)                   # 1992 November 9, 0h TD
    T = (P.jd(t) - 2451545.0) / 36525.0
    lon, lat = math.radians(352.9065 + 1.17330 * T), math.radians(63.28181 - 0.00394 * T)
    x, y, z = math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)
    co, so = math.cos(P.OBLIQUITY), math.sin(P.OBLIQUITY)
    pole = (math.degrees(math.atan2(y * co - z * so, x)) % 360, math.degrees(math.asin(y * so + z * co)))
    monkeypatch.setitem(P.POLES, "Mars", pole)
    monkeypatch.setitem(P.ROTATION, "Mars", {"longitude": ((11.504 + 350.89200025 * 18262.5) % 360, 350.89200025)})
    assert P.central_meridian("Mars", t, "longitude") == pytest.approx(111.55, abs=0.15)


def test_mars_with_the_iau_constants_is_within_a_degree_or_so_of_meeus():
    # the IAU 2015 pole and prime meridian differ from Meeus's older ones by about a degree here
    assert P.central_meridian("Mars", utc(2448935.500683), "longitude") == pytest.approx(111.55, abs=1.5)


def test_the_central_meridian_turns_at_the_planets_rotation_rate():
    t = dt.datetime(2026, 1, 10, 3, 0, tzinfo=dt.timezone.utc)
    for planet, system, per_hour in (("Jupiter", "system_II", 870.270 / 24), ("Saturn", "system_III", 810.7939024 / 24),
                                     ("Mars", "longitude", 350.891982443297 / 24)):
        a = P.central_meridian(planet, t, system)
        b = P.central_meridian(planet, t + dt.timedelta(minutes=10), system)
        assert (b - a) % 360 == pytest.approx(per_hour / 6, abs=0.02)


def test_central_meridians_lists_each_planets_systems():
    t = dt.datetime(2026, 1, 10, 3, 0, tzinfo=dt.timezone.utc)
    assert set(P.central_meridians("Jupiter", t)) == {"system_I", "system_II"}
    assert set(P.central_meridians("Saturn", t)) == {"system_III"}
    assert set(P.central_meridians("Mars", t)) == {"longitude"}
    assert P.central_meridians("Venus", t) == {}
    assert all(0 <= v < 360 for v in P.central_meridians("Jupiter", t).values())

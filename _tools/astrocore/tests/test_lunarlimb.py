"""The Moon's real limb (astrocore/lunarlimb.py), against published values and moons with known answers."""
import datetime as dt

import numpy as np
import pytest

from astrocore import lunarlimb as ll
from astrocore import sunmoon as sm

UTC = dt.timezone.utc
# Quaglia et al. (2021): a video of the 2017 August 21 eclipse from the southern edge of the path, near Vale, Oregon
VALE = (43 + 57 / 60 + 10.9 / 3600, -(117 + 13 / 60 + 9.8 / 3600), 711.0)
VALE_DAY = dt.datetime(2017, 8, 21, 12, tzinfo=UTC)
DALLAS = (32.7767, -96.797, 131.0)
DALLAS_DAY = dt.datetime(2024, 4, 8, 12, tzinfo=UTC)


def _seconds(t, hms):
    h, m, s = hms.split(":")
    return (t - t.replace(hour=int(h), minute=int(m), second=0, microsecond=0)).total_seconds() - float(s)


def test_contacts_at_the_edge_of_the_path():
    """At the path's edge the limb decides everything: 0.1 arcsec of height moves the length of totality by
    5 s. The published contacts are for the Sun's radius sunmoon uses. A smooth Moon in Meeus's place was
    11 s off; sunmoon now puts the Moon where JPL Horizons has it (#1017), and a smooth Moon there is 3 to 4 s
    off, the limb's own share."""
    c = ll.contacts(VALE_DAY, *VALE)
    assert abs(_seconds(c["C2"], "17:25:34.3")) < 2.5
    assert abs(_seconds(c["C3"], "17:26:06.9")) < 2.5
    assert abs((c["C3"] - c["C2"]).total_seconds() - 32.6) < 3.5
    smooth = sm.local_circumstances(VALE_DAY, *VALE)
    assert 2.5 < abs((smooth["C3"] - smooth["C2"]).total_seconds() - 32.6) < 5


def test_the_moon_is_seen_from_the_site():
    """The libration at that site (published: 5.200 and -0.172 degrees), up to a degree from the geocentric one."""
    t = dt.datetime(2017, 8, 21, 17, 25, 50, tzinfo=UTC)
    ra, dec, _dist = sm.positions(t, *VALE)["moon"]
    x, y, z = ll._body_axes(t) @ -ll._sky_axes(ra, dec)[0]
    assert np.degrees(np.arctan2(y, x)) == pytest.approx(5.200, abs=0.05)
    assert np.degrees(np.arcsin(z)) == pytest.approx(-0.172, abs=0.05)


def _with_map(monkeypatch, z):
    m = np.hstack([z[:, -1:], z, z[:, :1]]).astype(np.float32)
    monkeypatch.setattr(ll, "_map", lambda: m)


def test_a_smooth_moon_has_a_round_limb(monkeypatch):
    _with_map(monkeypatch, np.zeros((180 * ll.PPD, 360 * ll.PPD)))
    t = dt.datetime(2024, 4, 8, 18, 40, tzinfo=UTC)
    limb = ll.profile(t, *DALLAS)
    dist = sm.positions(t, *DALLAS)["moon"][2]
    assert np.allclose(limb.radius, np.degrees(np.arcsin(ll.RADIUS_KM / dist)), rtol=2e-6)
    assert limb.pa.size == 7200


@pytest.mark.parametrize("lat,lon", [(0, 90), (0, 271), (40, 90), (-60, 268), (88, 5)])
def test_a_mountain_shows_where_it_stands(monkeypatch, lat, lon):
    """One 6 km mountain on a smooth Moon: the limb rises there, and nowhere else."""
    z = np.zeros((180 * ll.PPD, 360 * ll.PPD))
    i, j = int((90 - lat) * ll.PPD), int(lon * ll.PPD)
    z[i - 8:i + 8, j - 8:j + 8] = 6.0
    _with_map(monkeypatch, z)
    t = dt.datetime(2024, 4, 8, 18, 40, tzinfo=UTC)
    limb = ll.profile(t, *DALLAS)
    ra, dec, dist = sm.positions(t, *DALLAS)["moon"]
    to, north, east = ll._sky_axes(ra, dec)
    a, b = np.radians([lat, lon])
    v = np.array([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)]) @ ll._body_axes(t)
    pa = np.degrees(np.arctan2(v @ east, v @ north)) % 360
    rise = (limb.radius - np.degrees(np.arcsin(ll.RADIUS_KM / dist))) * 3600
    away = np.abs((limb.pa - pa + 180) % 360 - 180)
    d, r = np.arcsin(-v @ to), ll.RADIUS_KM + 6                  # in front of the 90 degree circle, or behind it
    top = np.degrees(np.arctan2(r * np.cos(d), dist - r * np.sin(d)) - np.arcsin(ll.RADIUS_KM / dist)) * 3600
    assert top > 0.2                                             # the test's own mountain is one that shows
    assert rise.max() == pytest.approx(top, abs=0.35)            # its near or far foot stands a little nearer the circle
    assert away[rise > 0.5 * rise.max()].max() < 1.5
    assert np.abs(rise[away > 3]).max() < 0.01


def test_the_bundled_strip_covers_every_eclipse(monkeypatch):
    """No limb looks at a part of the Moon that the data file leaves out."""
    keep = ll.strip_mask()
    seen = []

    def height(lat, lon):
        i = np.clip(((90 - lat) * ll.PPD).astype(int), 0, keep.shape[0] - 1)
        j = ((lon % 360) * ll.PPD).astype(int) % keep.shape[1]
        seen.append(bool(keep[i, j].all()))
        return np.zeros_like(lat)
    monkeypatch.setattr(ll, "_height", height)
    for when, _e, _n in ll._positions()[::6]:
        for lat, lon in ((-60, 0), (0, 120), (60, 240)):
            ll.profile(when, lat, lon, 0.0, pa=np.arange(0, 360, 3.0))
    assert len(seen) > 80 and all(seen)


def test_the_moon_is_put_right_only_during_an_eclipse():
    assert ll.moon_shift(dt.datetime(2024, 4, 8, 18, 40, tzinfo=UTC)) != (0.0, 0.0)
    assert ll.moon_shift(dt.datetime(2024, 4, 20, 18, 40, tzinfo=UTC)) == (0.0, 0.0)
    assert len(ll._positions()) == 180 and max(np.hypot(e, n) for _t, e, n in ll._positions()) < 20 / 3600


def test_beads_before_and_after_totality():
    c = ll.contacts(DALLAS_DAY, *DALLAS)
    for name, way in (("C2", -1), ("C3", 1)):
        limb = ll.profile(c[name], *DALLAS)
        light = [ll.exposed(ll.circumstances(c[name] + dt.timedelta(seconds=way * s), *DALLAS), limb).clip(0) for s in (-1, 0.5, 6, 20)]
        assert light[0].max() == 0                               # dark inside totality
        lit = [int((x > 0).sum()) for x in light]
        assert 0 < lit[1] < lit[2] < lit[3]                      # a bead, beads, a crescent
        runs = np.count_nonzero(np.diff((light[2] > 0).astype(int)) == 1)
        assert runs >= 2                                         # broken into beads by the mountains


def test_no_eclipse_no_contacts():
    assert ll.contacts(dt.datetime(2024, 6, 1, tzinfo=UTC), *DALLAS) == {"max": None, "C2": None, "C3": None}
    partial = ll.contacts(DALLAS_DAY, 40.7128, -74.006)          # New York: partial only
    assert partial["C2"] is None and partial["C3"] is None and partial["max"] is not None

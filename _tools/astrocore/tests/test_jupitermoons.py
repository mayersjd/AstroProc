"""Jupiter's moons and shadows (astrocore.jupitermoons) against JPL Horizons: places over 35 years, and what is in front
of the planet, behind it, in its shadow or casting its own on the disc. The reference values are in tests/data."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
import pytest

from astrocore import jupitermoons as JM

REF = json.loads((Path(__file__).parent / "data" / "jupiter_moons_horizons.json").read_text(encoding="utf-8"))


def _when(jd):
    return dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc) + dt.timedelta(days=jd - 2451545.0)


def test_places_agree_with_horizons():
    """Within 0.05 arcsec plus 0.15 % of the size of the moon's orbit (seen from here), and 0.8 arcsec at worst. The error
    goes with the orbit, not with how far the moon looks from the planet: it comes from the direction of the view."""
    off = {n: [] for n in JM.NAMES}
    for row in REF["offsets"]:
        view = JM.at(_when(row[0]))
        for k, m in enumerate(view.moons):
            x, y = row[1 + 2 * k], row[2 + 2 * k]
            d = math.hypot(m.x - x, m.y - y)
            orbit = JM.MODEL[m.name]["a"][0][0] / view.distance_au * JM.planets.ARCSEC_PER_RAD
            assert d < 0.05 + 0.0015 * orbit, (row[0], m.name, d)
            off[m.name].append(d)
    assert max(max(v) for v in off.values()) < 0.8 and np.median(off["Io"]) < 0.1


def test_in_front_behind_and_eclipsed():
    states = {"*": {JM.BESIDE}, "t": {JM.IN_FRONT}, "O": {JM.BEHIND}, "P": {JM.BEHIND}, "U": {JM.BEHIND}, "u": {JM.IN_SHADOW},
              "p": {JM.IN_SHADOW, JM.BESIDE}}                                       # p: only partly in the shadow
    seen = set()
    for jd, *codes in REF["flags"]:
        for m, code in zip(JM.at(_when(jd)).moons, codes, strict=True):
            assert m.state in states[code], (jd, m.name, code, m.state)
            seen.add(m.state)
    assert seen == {JM.BESIDE, JM.IN_FRONT, JM.BEHIND, JM.IN_SHADOW}


def test_shadows_on_the_disc():
    n = 0
    for jd, *codes in REF["shadows"]:
        view = JM.at(_when(jd))
        for m, code in zip(view.moons, codes, strict=True):
            assert (m.shadow is not None) == (code == "t"), (jd, m.name)
            if m.shadow:
                n += 1
                assert math.hypot(*m.shadow) <= view.equator * 1.001
    assert n > 40


def test_the_disc_and_its_pole():
    view = JM.at(dt.datetime(2026, 1, 10, 3, 0, tzinfo=dt.timezone.utc))                 # at opposition: 46.6 arcsec across
    assert 2 * view.equator == pytest.approx(46.6, abs=0.2) and view.distance_au == pytest.approx(4.23, abs=0.01)
    line = np.polyfit([m.x for m in view.moons], [m.y for m in view.moons], 1)[0]        # the moons lie along the equator
    assert math.degrees(math.atan(line)) == pytest.approx(-((view.pole_deg + 180) % 360 - 180), abs=3)

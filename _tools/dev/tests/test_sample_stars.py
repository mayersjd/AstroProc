"""The sample library's real stars (dev/sample_stars.py, #1417): the estimates of visible light from 2MASS's
infrared, what is left out, and the lists in sample_data. No network: the archive's rows here are made up."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS / "dev"))
import sample_stars as S  # noqa: E402


def infrared(g: float, c: float) -> tuple[float, float]:
    """J and Ks of a star of G and BP-RP, by the published relations."""
    return tuple(g - (k[0] + k[1] * c + k[2] * c * c) for k in (S.G_J, S.G_KS))


def row(g=12.0, c=0.8, **over) -> dict:
    j, ks = infrared(g, c)
    return {"ra": "105.1", "dec": "35.1", "j_m": str(j), "k_m": str(ks), "ph_qual": "AAA", "cc_flg": "000", "mp_flg": "0", **over}


def test_brightness_and_colour_come_back():
    c = np.linspace(-0.2, 2.4, 14)
    g = np.linspace(8, 17, 14)
    j, ks = np.array([infrared(*s) for s in zip(g, c, strict=True)]).T
    got_g, got_c = S.visible(j, ks)
    assert got_g == pytest.approx(g, abs=1e-6) and got_c == pytest.approx(c, abs=1e-6)


def test_a_star_without_ks_has_no_colour():
    (_, _, g, c), = S.star_list([row(c=S.USUAL, ph_qual="AAU")], 17.5)
    assert c is None and g == pytest.approx(12.0, abs=1e-3)


def test_what_is_left_out():
    rows = [row(), row(cc_flg="0D0"), row(mp_flg="1"), row(ph_qual="UAA"), row(g=17.6), row(g=9.0, cc_flg="d00")]
    assert [round(s[2], 2) for s in S.star_list(rows, 17.5)] == [9.0, 12.0]        # brightest first


@pytest.mark.parametrize("name", list(S.FIELDS))
def test_the_lists_in_sample_data(name):
    (ra, dec), radius, faintest = S.FIELDS[name]
    sky = json.loads((S.SAMPLES / name).read_text(encoding="utf-8"))
    assert "Two Micron All Sky Survey" in sky["_about"] and "Gaia" not in sky["_about"]
    a = np.array([[s[0], s[1], s[2], S.USUAL if s[3] is None else s[3]] for s in sky["stars"]], float)
    away = np.hypot((a[:, 0] - ra) * np.cos(np.radians(dec)), a[:, 1] - dec)
    assert away.max() < radius * 1.01 and a[:, 2].max() < faintest and (np.diff(a[:, 2]) >= 0).all()
    assert a[:, 3].min() >= S.COLOURS[0] and a[:, 3].max() <= S.COLOURS[1]

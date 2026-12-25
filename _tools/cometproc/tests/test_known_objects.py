"""The known objects on a comet picture's chart (#1291): their place in the cropped picture, and the time asked for."""
from __future__ import annotations

import copy
import datetime as dt

import numpy as np
import pytest

from cometproc.config import DEFAULTS                       # first: it finds astrocore
from cometproc.finish import _known_objects, draw_chart

from astrocore import fieldobjects as FO  # noqa: E402
from astrocore.platesolve import WCS  # noqa: E402


class _Rep:
    def warning(self, text):
        raise AssertionError(text)

    info = warning


@pytest.fixture
def asked(monkeypatch):
    """No internet: the lists are empty and one asteroid passes."""
    got = {}

    def moving(ra, dec, half_ra, half_dec, t, site=None, mag=16.0, cache=None, timeout_s=0):
        got.update(ra=ra, dec=dec, t=t, mag=mag)
        return [FO.FieldObject("(4) Vesta", "Ast", 135.3, 48.2, mag=7.0, source=FO.ASTEROIDS, named="(4) Vesta  mag 7.0")], ""
    monkeypatch.setattr(FO, "moving", moving)
    monkeypatch.setattr(FO, "nebulae", lambda *a, **k: ([], ""))
    return got


def _case(tmp_path):
    s = 5.0 / 3600
    wcs = WCS(135.0, 48.0, 1000.5, 700.5, [[-s, 0.0], [0.0, -s]])
    sky = {"wcs": wcs.as_dict(), "utc_reference": "2020-07-18T22:28:00+00:00"}
    loc = {"reference": "b", "frame_list": [{"path": p, "time_min": t} for p, t in (("a", 0.0), ("b", 10.0), ("c", 40.0))]}
    return wcs, sky, loc, copy.deepcopy(DEFAULTS), tmp_path / "_processed" / "C2020 F3" / "2020-07-18"


def test_places_in_the_cropped_picture_at_the_middle_of_the_captures(tmp_path, asked):
    wcs, sky, loc, settings, out = _case(tmp_path)
    notes = []
    known = _known_objects(loc, sky, (300, 200), (900, 1200), settings["finish"], settings, out, notes, _Rep())
    v = next(o for o in known if o["obj"].designation == "(4) Vesta")
    x, y = wcs.world2pix([[135.3, 48.2]])[0]
    assert (v["x"], v["y"]) == (pytest.approx(x - 300), pytest.approx(y - 200)) and notes == []
    assert asked["t"] == dt.datetime(2020, 7, 18, 22, 38, tzinfo=dt.timezone.utc)            # the middle, not the reference
    plain = draw_chart(np.zeros((900, 1200, 3), np.float32), sky, "C/2020 F3", [])
    marked = draw_chart(np.zeros((900, 1200, 3), np.float32), sky, "C/2020 F3", [], known)
    changed = np.abs(marked - plain).max(axis=2) > 0.3
    assert changed[int(v["y"]) - 25:int(v["y"]) + 26, int(v["x"]) - 25:int(v["x"]) + 26].any()


def test_none_without_a_plate_solve_or_when_turned_off(tmp_path, asked):
    _, sky, loc, settings, out = _case(tmp_path)
    fs = settings["finish"]
    assert _known_objects(loc, {**sky, "wcs": None}, (0, 0), (900, 1200), fs, settings, out, [], _Rep()) == []
    assert _known_objects(loc, sky, (0, 0), (900, 1200), {**fs, "chart_max_labels": 0}, settings, out, [], _Rep()) == []
    known = _known_objects(loc, sky, (0, 0), (900, 1200), {**fs, "chart_labels": []}, settings, out, [], _Rep())
    assert not [o for o in known if getattr(o["obj"], "source", "")]

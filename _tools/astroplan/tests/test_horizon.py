"""astroplan: the site's horizon profile (#211). Trees or houses to the south hide what is low there:
plan and sky count those hours as not visible, and say how many were lost."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astroplan import plan, sky  # noqa: E402
from astroplan import targets as T  # noqa: E402
from astroplan.config import load_config  # noqa: E402

GREENWICH = (51.48, 0.0)
SOUTH_WALL = [[90, 0], [100, 45], [260, 45], [270, 0]]      # 45 deg high from ESE round to WSW


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(m)

    warning = say = info


def _settings(horizon=None):
    s = load_config(None, {"site": {"horizon": horizon}} if horizon is not None else None)
    s["site"].update(latitude=GREENWICH[0], longitude=GREENWICH[1], elevation_m=0, timezone="Europe/London")
    s["plan"]["check_planets"] = False
    s["sky"]["eclipse_months"] = 0
    return s


def test_horizon_altitude():
    assert sky.horizon_alt([], 123.0) == 0.0
    assert np.all(sky.horizon_alt([], np.array([1.0, 2.0])) == 0)
    assert sky.horizon_alt(SOUTH_WALL, 180.0) == pytest.approx(45)
    assert sky.horizon_alt(SOUTH_WALL, 95.0) == pytest.approx(22.5)
    assert sky.horizon_alt(SOUTH_WALL, 0.0) == pytest.approx(0)
    ring = [[350, 10], [10, 30]]                               # straight lines across north
    assert sky.horizon_alt(ring, 0.0) == pytest.approx(20)
    assert list(sky.horizon_alt(ring, np.array([350.0, 10.0]))) == pytest.approx([10, 30])


def test_settings_check_and_tidy_the_horizon():
    s = load_config(None, {"site": {"horizon": [[270, 0], [180, 45], [360, 5]]}})
    assert s["site"]["horizon"] == [[0, 5], [180, 45], [270, 0]]         # sorted, 360 is north
    assert load_config(None)["site"]["horizon"] == []
    with pytest.raises(ValueError, match="site.horizon: horizon point \\[400, 5\\]: azimuth 400"):
        load_config(None, {"site": {"horizon": [[400, 5]]}})
    with pytest.raises(ValueError, match="site.horizon"):
        load_config(None, {"site": {"horizon": [[10, 5, 3]]}})


def test_the_saved_sites_horizon_comes_with_it(tmp_path, monkeypatch):
    from astrocore import site as S
    p = S.save({"name": "Garden", "latitude": 51.48, "longitude": 0.0, "horizon": SOUTH_WALL},
               tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert load_config(None)["site"]["horizon"] == SOUTH_WALL
    own = load_config(None, {"site": {"horizon": [[0, 10]]}})               # the settings' own profile wins
    assert own["site"]["horizon"] == [[0, 10]]


def test_a_target_behind_the_horizon_is_not_observable(tmp_path):
    """M 42 culminates ~33 deg in the south from Greenwich in February: a 45 deg wall there hides it."""
    def no_net(params, timeout):
        raise AssertionError("a deep-sky plan must not ask Horizons")
    open_res = plan.run_plan(T.resolve("M42"), dt.date(2023, 2, 15), 2, _settings(), tmp_path / "a", Rep(),
                             fetch=no_net)
    assert open_res["observable"] == 2
    res = plan.run_plan(T.resolve("M42"), dt.date(2023, 2, 15), 2, _settings(SOUTH_WALL), tmp_path / "b", Rep(),
                        fetch=no_net)
    assert res["status"] == "ok" and res["observable"] == 0
    j = json.loads((tmp_path / "b" / "plan.json").read_text(encoding="utf-8"))
    n0 = j["nights"][0]
    assert n0["hours"] == 0 and n0["blocked_hours"] > 1
    txt = (tmp_path / "b" / "plan.txt").read_text(encoding="utf-8")
    assert "horizon: your site's profile (4 points)" in txt
    assert "clear of your horizon" in txt and "behind your horizon" in txt
    with open(tmp_path / "b" / "plan.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert float(rows[0]["blocked_hours"]) == pytest.approx(n0["blocked_hours"], abs=0.01)


def test_a_low_wall_takes_some_hours(tmp_path):
    """A 25 deg wall in the south: M 42 is still up, for fewer hours, and the plan says how many were lost."""
    wall = [[90, 0], [100, 25], [260, 25], [270, 0]]
    r0 = plan.run_plan(T.resolve("M42"), dt.date(2023, 2, 15), 1, _settings(), tmp_path / "a", Rep())
    r1 = plan.run_plan(T.resolve("M42"), dt.date(2023, 2, 15), 1, _settings(wall), tmp_path / "b", Rep())
    n0 = json.loads((tmp_path / "a" / "plan.json").read_text(encoding="utf-8"))["nights"][0]
    n1 = json.loads((tmp_path / "b" / "plan.json").read_text(encoding="utf-8"))["nights"][0]
    assert r0["observable"] == r1["observable"] == 1
    assert 0 < n1["hours"] < n0["hours"]
    assert n1["hours"] + n1["blocked_hours"] == pytest.approx(n0["hours"])
    assert n0["blocked_hours"] == 0
    assert "more behind your horizon" in (tmp_path / "b" / "plan.txt").read_text(encoding="utf-8")


def test_sky_leaves_out_what_the_horizon_hides(tmp_path):
    from astroplan.whatsup import run_sky
    night = dt.date(2026, 11, 5)
    s = _settings()
    s["sky"]["kinds"] = ["planet", "moon"]
    r0 = run_sky(s, night, None, tmp_path, tmp_path / "a", Rep(), offline=True)
    j0 = json.loads((tmp_path / "a" / "sky.json").read_text(encoding="utf-8"))
    assert r0["up"] > 0 and all(t["hours_blocked"] == 0 for t in j0["targets"])
    s = _settings([[0, 88], [180, 88]])                       # a wall all round, nearly to the zenith
    s["sky"]["kinds"] = ["planet", "moon"]
    r1 = run_sky(s, night, None, tmp_path, tmp_path / "b", Rep(), offline=True)
    assert r1["status"] == "ok" and r1["up"] == 0
    txt = (tmp_path / "b" / "sky.txt").read_text(encoding="utf-8")
    assert "horizon: your site's profile (2 points)" in txt
    at = run_sky(s, night, dt.time(5, 30), tmp_path, tmp_path / "c", Rep(), offline=True)
    assert at["up"] == 0

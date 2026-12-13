"""A site's horizon profile: kept in the shared site file, read from other programs' horizon lists (#196)."""
import json

import pytest

from astrocore import site as S

HOME = {"name": "Home", "latitude": 51.4779, "longitude": -0.0015, "elevation_m": 45.0, "timezone": "Europe/London"}
TREES = [[0, 10], [90, 20], [180, 5], [270, 15]]


@pytest.fixture
def path(tmp_path, monkeypatch):
    p = tmp_path / "astro_site.json"
    monkeypatch.setenv("ASTRO_SITE", str(p))
    return p


def test_a_profile_is_saved_and_read_back(path):
    S.save_all([{**HOME, "horizon": [[270, 15], [0, 10], [180, 5], [90, 20]]}, {**HOME, "name": "Trip"}])
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["sites"][0]["horizon"] == TREES                    # sorted by azimuth
    assert "horizon" not in on_disk["sites"][1]                        # no profile: nothing written
    d = S.load_all()
    assert d["sites"][0]["horizon"] == TREES and "horizon" not in d["sites"][1]


def test_an_older_file_loads_and_saves_unchanged(path):
    old = {"version": 2, "locked": None, "sites": [HOME]}
    path.write_text(json.dumps(old), encoding="utf-8")
    d = S.load_all()
    assert "horizon" not in d["sites"][0]
    S.save_all(d["sites"], d["locked"])
    assert json.loads(path.read_text(encoding="utf-8")) == old
    path.write_text(json.dumps(HOME), encoding="utf-8")               # version 1
    assert S.load()["name"] == "Home" and "horizon" not in S.load()
    assert S.normalise({**HOME, "horizon": []}) == S.normalise(HOME)   # an empty profile is none


def test_the_altitude_between_and_across_north():
    hz = S.normalise_horizon(TREES)
    assert S.horizon_altitude(hz, 90) == 20
    assert S.horizon_altitude(hz, 45) == 15
    assert S.horizon_altitude(hz, 315) == 12.5                       # from 270 round to 360 (= 0)
    assert S.horizon_altitude(hz, 360) == S.horizon_altitude(hz, 0) == 10
    assert S.horizon_altitude(hz, -45) == 12.5
    gap = S.normalise_horizon([[90, 30], [270, 10]])                   # no point at north: joined across it
    assert S.horizon_altitude(gap, 0) == 20 and S.horizon_altitude(gap, 180) == 20
    assert S.horizon_altitude(None, 123) == 0 and S.horizon_altitude([[0, 7]], 200) == 7


def test_360_is_north():
    assert S.normalise_horizon([[0, 10], [180, 5], [360, 10]]) == [[0, 10], [180, 5]]
    assert S.normalise_horizon([[90, 3], [360, 7]]) == [[0, 7], [90, 3]]


def test_bad_profiles_are_named():
    problems = S.validate(S.normalise({**HOME, "horizon": [[400, 5], [10, 95], [20, 1], [20, 2]]}))
    assert "horizon point [400, 5]: azimuth 400 is outside 0 to 360 degrees" in problems
    assert "horizon point [10, 95]: altitude 95 is outside -90 to 90 degrees" in problems
    assert "the horizon has two altitudes at azimuth 20" in problems
    with pytest.raises(ValueError, match="horizon point 2 is not"):
        S.normalise({**HOME, "horizon": [[0, 1], [5]]})
    with pytest.raises(ValueError, match="not a list"):
        S.normalise({**HOME, "horizon": "0 10"})
    with pytest.raises(ValueError, match="azimuth 400"):
        S.save_all([{**HOME, "horizon": [[400, 5]]}])


def test_reading_other_programs_lists():
    nina = "0 10\n90 20\n180 5\n270 15\n360 10\n"                      # N.I.N.A. .hrz: az alt, round to 360
    stellarium = "# horizon_list for Stellarium\n0\t10\n90\t20\n\n180\t5\n270\t15\n"
    commas = "\ufeff// trees\n0, 10\n90 ,20\n180;5\n270 15\n"                 # a byte-order mark, commas
    for text in (nina, stellarium, commas):
        assert S.read_horizon(text) == TREES
    assert S.read_horizon(S.horizon_text(TREES)) == TREES
    assert S.horizon_text(TREES) == "0 10\n90 20\n180 5\n270 15\n"
    assert S.horizon_text(None) == ""


def test_reading_says_which_line_is_wrong():
    with pytest.raises(ValueError, match=r"line 3 is not an azimuth and an altitude: 'trees here'"):
        S.read_horizon("0 10\n90 20\ntrees here\n")
    with pytest.raises(ValueError, match="line 1"):
        S.read_horizon("0 10 5\n")
    with pytest.raises(ValueError, match="no azimuth and altitude pairs"):
        S.read_horizon("# nothing\n\n")
    with pytest.raises(ValueError, match="altitude 120"):
        S.read_horizon("0 120\n")


def test_the_file_check_knows_the_profile():
    good = {"version": 2, "locked": None, "sites": [{**HOME, "horizon": TREES}]}
    assert S.file_problems(good) == {"errors": [], "unknown": []}
    bad = {"version": 2, "locked": None, "sites": [{**HOME, "horizon": [[10, "x"]]}]}
    assert S.file_problems(bad)["errors"] == \
        ['sites, entry 1 (Home): horizon is [[10, "x"]], should be a list of [azimuth, altitude] points']
    far = {"version": 2, "locked": None, "sites": [{**HOME, "horizon": [[0, 100]]}]}
    assert S.file_problems(far)["errors"] == \
        ["sites, entry 1 (Home): horizon point [0, 100]: altitude 100 is outside -90 to 90 degrees"]

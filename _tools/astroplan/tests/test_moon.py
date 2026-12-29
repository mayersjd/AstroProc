"""astroplan moon: when a feature of the Moon is well lit, against published predictions, and what the times rest on."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import astroplan  # noqa: E402,F401  (finds astrocore)
from astroplan import cli, moon as M, sky  # noqa: E402
from astroplan.config import DEFAULTS  # noqa: E402
from astrocore import moonfeatures as MF, sunmoon as SM  # noqa: E402

UTC = dt.timezone.utc
GREENWICH = {"latitude": 51.4779, "longitude": 0.0, "elevation_m": 45.0, "horizon": []}
NEW_YORK = {"latitude": 40.7128, "longitude": -74.0060, "elevation_m": 10.0, "horizon": []}
OPT = dict(DEFAULTS["moon"])
ANY_SKY = dict(OPT, min_altitude_deg=-90)


def _t(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize("feature, published", [
    ("Clavius", ["2026-01-27T02:00", "2026-02-25T18:00", "2026-03-27T10:00", "2026-04-25T23:30"]),
    ("Sinus Iridum", ["2026-01-28T16:00", "2026-02-27T06:00", "2026-03-28T17:00", "2026-04-27T07:00"])])
def test_sunrise_on_features_in_2026(monkeypatch, feature, published):
    """Mary McIntyre's tables for 2026 (approximate times, from NASA's Moon visualisation) for the "Eyes of Clavius" and
    the "Jewelled Handle" of Sinus Iridum, which begin as the Sun comes up there: the Sun is 0.5 to 2.4 degrees up then,
    so the
    published time is inside the window that opens at 0 degrees, near its start."""
    monkeypatch.setattr(M, "_sky_ok", lambda t, site, ms: 45.0)
    f = MF.find(feature)
    got = [w for w in M.windows(f, _t("2026-01-20T12:00"), 100, GREENWICH, dict(OPT, sun_min_deg=0.0))
           if w["when"] == "sunrise"]
    assert len(got) >= len(published)
    for w, when in zip(got, published, strict=False):
        m = SM.moon_disc(_t(when))
        sun = float(MF.sun_altitude_deg(f["lat"], f["lon"], m["colongitude_deg"], m["subsolar_lat_deg"]))
        assert w["from"] < _t(when) < w["to"] and 0.5 <= sun <= 2.4, (feature, when, w["from"], sun)


def test_every_window_keeps_its_promises():
    f = MF.find("Copernicus")
    start = _t("2027-07-15T12:00")
    ws = M.windows(f, start, 120, GREENWICH, OPT)
    assert ws and ws == sorted(ws, key=lambda w: w["from"]) and {w["when"] for w in ws} == {"sunrise", "sunset"}
    for w in ws:
        assert start <= w["from"] <= w["best"] <= w["to"] <= start + dt.timedelta(days=121)
        for t in (w["from"], w["best"], w["to"]):
            m = SM.moon_disc(t)
            sun = float(MF.sun_altitude_deg(f["lat"], f["lon"], m["colongitude_deg"], m["subsolar_lat_deg"]))
            assert OPT["sun_min_deg"] <= sun <= OPT["sun_max_deg"]
            assert sky.sun_alt(t, 51.4779, 0.0) <= -6 and sky.moon_alt(t, 51.4779, 0.0)[0] >= OPT["min_altitude_deg"]


def test_the_suns_height_counts_and_not_the_colongitude():
    """Two places on one meridian: far from the equator the Sun climbs slower, so the window is longer."""
    near = {"name": "a", "lat": 0.0, "lon": -20.0, "km": 50.0, "type": "Crater"}
    far = dict(near, lat=60.0)
    start = _t("2027-01-14T12:00")
    a, b = (M._lit_spans(f, start, 20, 1.0, 10.0)[0] for f in (near, far))
    assert (b[1] - b[0]) > 1.6 * (a[1] - a[0])


def test_the_horizon_hides_the_moon():
    f, start = MF.find("Copernicus"), _t("2027-01-14T12:00")
    free = M.windows(f, start, 60, GREENWICH, OPT)
    wall = M.windows(f, start, 60, dict(GREENWICH, horizon=[[0, 85], [359, 85]]), OPT)
    assert free and not wall


def test_a_feature_at_the_edge_gets_the_nights_with_the_best_tilt():
    f, start = M.resolve("Mare Orientale"), _t("2027-02-01T12:00")
    got = M.best_tilts(f, start, 180, NEW_YORK, OPT)
    assert len(got) == M.TILT_NIGHTS
    assert [w["earth_alt_deg"] for w in got] == sorted((w["earth_alt_deg"] for w in got), reverse=True)
    best = got[0]
    assert best["earth_alt_deg"] > M.mean_view(f) + 3 and best["sun_best_deg"] > 0
    lon, _lat = MF.site_libration(best["best"], 40.7128, -74.0060, 10.0)
    assert lon < -3                                      # the western edge is turned towards us


def test_tonight_lists_what_the_sun_has_just_reached():
    got = M.tonight(dt.date(2027, 1, 14), UTC, GREENWICH, OPT)
    assert 30 < got["moon"]["illuminated"] * 100 < 45 and got["moon"]["waxing"]
    assert len(got["features"]) == OPT["count"]
    for x in got["features"]:
        assert x["when"] == "sunrise" and -1 <= x["sun_deg"] <= 10
    assert M.tonight(dt.date(2027, 1, 7), UTC, GREENWICH, OPT) is None            # new Moon


@pytest.mark.parametrize("name, says", [("Tsiolkovskiy", "far side"), ("Copernikus", "Copernicus"), ("xyzzy", "no feature")])
def test_names_it_cannot_plan(name, says):
    with pytest.raises(M.UnknownFeature, match=says):
        M.resolve(name)


def test_the_picture_has_the_lit_side_where_the_sun_is(tmp_path):
    from PIL import Image
    m = M.moon_from(_t("2027-01-14T17:00"), GREENWICH)               # a waxing Moon: Mare Crisium's side is lit
    p = M.picture(tmp_path / "moon.png", m, "t", [], MF.find("Mare Crisium"))
    g = Image.open(p).convert("L")
    w, _h = g.size
    left, right = g.crop((100, 300, w // 2 - 60, 700)), g.crop((w // 2 + 160, 300, w - 100, 700))
    mean = [sum(i * n for i, n in enumerate(x.histogram())) / (x.size[0] * x.size[1]) for x in (left, right)]
    assert mean[1] > 5 * mean[0]


def test_the_command_writes_the_times_and_a_picture(tmp_path, capsys):
    out = tmp_path / "moon"
    args = ["moon", "straight", "wall", "--site", "51.4779,0.0,45", "--set", "site.timezone=UTC", "--start",
            "2027-01-14", "--nights", "40", "--out", str(out)]
    assert cli.main(args) == 0
    text = (out / "moon.txt").read_text(encoding="utf-8")
    assert "Rupes Recta (scarp" in text and "sunrise on it" in text
    js = json.loads((out / "moon.json").read_text(encoding="utf-8"))
    assert js["feature"]["name"] == "Rupes Recta" and js["windows"] and (out / "moon.png").is_file()
    assert "Mare Crisium" in js["view"]


def test_the_command_for_tonight_and_its_mistakes(tmp_path, capsys):
    site = ["--site", "51.4779,0.0", "--set", "site.timezone=UTC", "--start", "2027-01-14", "--out", str(tmp_path / "a")]
    assert cli.main(["moon", "--tonight", "--count", "5", *site]) == 0
    assert len(json.loads((tmp_path / "a" / "moon.json").read_text(encoding="utf-8"))["features"]) == 5
    assert cli.main(["moon", "Copernikus", *site]) == 2
    assert cli.main(["moon", "Copernicus", "--tonight", *site]) == 2
    assert cli.main(["moon", "Copernicus", "--nights", "0", *site]) == 2
    capsys.readouterr()


def test_info_lists_the_command():
    info = cli.tool_info()
    assert "moon" in info["commands"] and any(c["name"] == "moon" for c in info["extra_commands"])


def test_serve_answers_for_a_feature_and_its_names(tmp_path):
    from astroplan.config import load_config
    from astroplan.serve import Server
    s = load_config(None, {"site": dict(GREENWICH, timezone="UTC")})
    srv = Server(s, tmp_path)
    a = srv.handle({"id": 1, "op": "moon", "feature": "Plato", "start": "2027-01-14", "nights": 30})
    assert a["ok"], a
    assert a["result"]["feature"]["name"] == "Plato" and Path(a["result"]["images"]["moon"]).is_file()
    b = srv.handle({"id": 2, "op": "features", "query": "coper"})
    assert b["result"]["names"] == ["Copernicus"]
    assert "Tsiolkovskiy" not in srv.handle({"id": 3, "op": "features", "query": "tsio"})["result"]["names"]
    assert not srv.handle({"id": 4, "op": "moon", "feature": "nowhere"})["ok"]

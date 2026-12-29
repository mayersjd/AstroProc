"""astroplan path: the path of a solar eclipse against NASA's tables, places in it, on its edge and outside it, and
where a lunar eclipse is seen."""
import csv
import datetime as dt
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import astroplan  # noqa: E402,F401  (finds astrocore)
from astroplan import cli, landmap as L, shadow as S, trip as T  # noqa: E402
from astrocore import sunmoon as SM  # noqa: E402

UTC = dt.timezone.utc
NASA = list(csv.DictReader((HERE / "data" / "nasa_eclipse_paths.csv").open(encoding="utf-8")))
LUXOR = "Luxor=25.69,32.64,80,Africa/Cairo"


@pytest.fixture(scope="module")
def path_2027():
    _kind, e = T.find(dt.date(2027, 8, 2))
    return e, S.path(e["max"])


def _km(a, b):
    return float(np.linalg.norm(S.to_vector(*a) - S.to_vector(*b)))


@pytest.mark.parametrize("day", sorted({r["date"] for r in NASA}))
def test_nasas_path_tables(monkeypatch, day):
    """F. Espenak's tables for a total, two annular and a hybrid eclipse, with his delta T: the centre line and the limits
    within 2 km across the shadow, which a low Sun stretches over the ground, how long it lasts within 1.5 s, the Sun
    within a degree. His table of the hybrid eclipse has the two
    limits the other way round while it is total, so there the pair is compared."""
    for r in (x for x in NASA if x["date"] == day):
        monkeypatch.setattr(SM, "DELTA_T_FIXED", float(r["delta_t_s"]))
        t = dt.datetime.fromisoformat(f"{day}T{r['time_ut']}:00+00:00")
        want = {k: (float(r[f"{k}lat"]), float(r[f"{k}lon"])) for k in ("", "north_", "south_")}
        c = S.centre(S.axis(t))
        lims = S.limits(t)
        near = 2.0 / math.sin(math.radians(float(r["sun_alt"]) - 1))
        assert _km(c, want[""]) < near, (day, r["time_ut"])
        ends = [want["north_"], want["south_"]]
        if day == "2023-04-20":
            ends.sort(key=lambda p: -p[0])
            lims = sorted(lims, key=lambda p: -p[0])
        for got, w in zip(lims, ends, strict=True):
            assert _km(got, w) < near, (day, r["time_ut"])
        assert T._full(*c, t)[0] == pytest.approx(float(r["seconds"]), abs=1.5)
        assert SM.circumstances(t, *c)["sun_alt"] == pytest.approx(float(r["sun_alt"]), abs=1.0)


def test_the_path_from_end_to_end(path_2027):
    e, p = path_2027
    for line in p.lines.values():
        times = [q[0] for q in line]
        assert times == sorted(times) and max((b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)) <= 60
    for t, lat, lon in (p.centre[0], p.centre[-1]):                    # it begins at sunrise and ends at sunset
        assert abs(SM.circumstances(t, lat, lon)["sun_alt"]) < 1.0
    rows = T.along(p, 10)
    assert [r["time"].minute % 10 for r in rows[1:-1]] == [0] * (len(rows) - 2)
    assert T.kind_of(rows) == "total"
    best = T.longest(rows, p)
    assert best["seconds"] == pytest.approx(383.2, abs=1.5)              # NASA: 6 min 23.2 s, 26 49 N, 31 08 E
    assert _km((best["lat"], best["lon"]), (26.82, 31.13)) < 40           # the longest is a flat maximum
    assert best["width_km"] == pytest.approx(257, abs=3)
    assert e["max"] == dt.datetime(2027, 8, 2, 10, 6, 37, tzinfo=UTC).replace(microsecond=e["max"].microsecond)


@pytest.mark.parametrize("day, kind", [("2023-10-14", "annular"), ("2023-04-20", "hybrid"), ("2025-03-29", "partial")])
def test_the_kinds(day, kind):
    _k, e = T.find(dt.date.fromisoformat(day))
    p = S.path(e["max"], step_s=300)
    assert T.kind_of(T.along(p, 30)) == kind
    assert bool(p.centre) == (kind != "partial")


def test_a_place_in_the_path(path_2027):
    e, p = path_2027
    x = T.at_place(T.read_place(LUXOR), e["max"], p)
    assert x["kind"] == "total" and x["C1"] < x["C2"] < x["max"] < x["C3"] < x["C4"]
    assert 370 < x["seconds"] < 385 and x["centre_km"] < 20 and not x["notes"]
    lc = SM.local_circumstances(dt.datetime(2027, 8, 2, tzinfo=UTC), 25.69, 32.64, 80)
    assert abs((lc["C2"] - x["C2"]).total_seconds()) < 10
    words = "\n".join(T.place_lines(x))
    assert "times in Africa/Cairo" in words and "13:0" in words             # Cairo's summer time: UT + 3 h
    assert T.shown(x)["when"].startswith("2027-08-02 13:0")


def test_a_place_with_no_time_zone_says_ut(path_2027):
    e, p = path_2027
    x = T.at_place(T.read_place("Luxor=25.69,32.64"), e["max"], p)
    assert "UT: this place has no time zone set" in T.place_lines(x)[0] and T.shown(x)["when"].endswith(" UT")


def test_near_the_edge_and_outside(path_2027):
    """A walk north over the limit from the centre line: totality shortens, a warning comes within 10 km of the limit,
    and past it no time of second or third contact is ever given."""
    e, p = path_2027
    _t, lat, lon = next(q for q in p.north if q[2] > 20)
    got = []
    for km in (-60, -5, 0.3, 15):
        x = T.at_place({"name": "x", "lat": lat + km / 111.2, "lon": lon, "h": 0.0, "zone": None}, e["max"], p)
        got.append(x)
    inside, near, on, out = got
    assert inside["kind"] == near["kind"] == "total" and inside["seconds"] > near["seconds"] > 0
    assert not inside["notes"] and any("Close to the limit" in n for n in near["notes"])
    assert near["limit"] == "north" and near["limit_km"] < 6
    for x in (on, out):
        assert x["C2"] is None and x["C3"] is None and x["seconds"] is None and x["kind"] == "partial"
        words = "\n".join(T.place_lines(x))
        assert "Totality:" not in words and ("Outside the path" in words or "On the very limit" in words)
    assert any("stay on for the whole eclipse" in n for n in out["notes"])


def test_an_annular_eclipse_never_takes_the_filter_off():
    _k, e = T.find(dt.date(2023, 10, 14))
    p = S.path(e["max"], step_s=300)
    x = T.at_place(T.read_place("Albuquerque=35.08,-106.65"), e["max"], p)
    assert x["kind"] == "annular" and 280 < x["seconds"] < 300             # 4 min 48 s or so, near the centre line
    assert any("during the ring too" in n for n in x["notes"])


def test_distances():
    _k, e = T.find(dt.date(2027, 8, 2))
    a, b = (51.4779, 0.0), (40.7128, -74.0060)                             # Greenwich to New York: 5570 km
    line = [(e["max"], *b)] * 2
    assert S.distance(*a, line)[0] == pytest.approx(5570, rel=0.005)
    assert S.bearing(*a, *b) == pytest.approx(288.3, abs=0.5)
    lat, lon = S.to_place(S.to_vector(-33.9, 151.2, 40.0), 40.0)
    assert (float(lat), float(lon)) == pytest.approx((-33.9, 151.2))


@pytest.mark.parametrize("text, says", [("Nowhere", "neither a saved site"), ("A=95,0", "latitude is -90 to 90"),
                                        ("A=1", "NAME=LAT,LON"), ("=1,2", "NAME=LAT,LON"), ("A=1,2,3,Mars/Olympus", "no time zone"),
                                        ("A=1,2,3,4", "NAME=LAT,LON")])
def test_places_it_cannot_read(text, says):
    with pytest.raises(ValueError, match=says):
        T.read_place(text, {"sites": [], "locked": None})


def test_a_saved_site_is_a_place():
    saved = {"sites": [{"name": "Home", "latitude": 51.4779, "longitude": 0.0, "elevation_m": 45.0,
                        "timezone": "Europe/London"}], "locked": None}
    assert T.read_place("home", saved) == {"name": "Home", "lat": 51.4779, "lon": 0.0, "h": 45.0, "zone": "Europe/London"}


def test_a_line_over_the_date_line_is_cut():
    t = dt.datetime(2027, 1, 1, tzinfo=UTC)
    a, b = T._cut([(t, 10.0, 178.0), (t, 12.0, -178.0), (t, 13.0, -176.0)])
    assert a == [(178.0, 10.0), (180.0, 11.0)] and b[0] == (-180.0, 11.0) and len(b) == 3


def test_the_command_writes_every_file(tmp_path, capsys):
    out = tmp_path / "p"
    assert cli.main(["path", "2027-08-02", "--place", LUXOR, "--place", "Madrid=40.42,-3.70", "--step", "30",
                     "--out", str(out)]) == 0
    assert {f.name for f in out.iterdir()} >= {"path.txt", "path.json", "path.csv", "places.csv", "path.kml", "path.geojson",
                                               "map.png", "places.png"}
    js = json.loads((out / "path.json").read_text(encoding="utf-8"))
    assert js["type"] == "total" and [p["name"] for p in js["places"]] == ["Luxor", "Madrid"] and js["delta_t_s"] > 60
    assert js["places"][1]["C2"] is None and js["places"][0]["date"] == "2027-08-02"
    geo = json.loads((out / "path.geojson").read_text(encoding="utf-8"))
    lines = [f for f in geo["features"] if f["geometry"]["type"] == "MultiLineString"]
    assert [f["properties"]["line"] for f in lines] == ["centre", "north", "south"]
    lon, lat = lines[0]["geometry"]["coordinates"][0][0]
    assert (lon, lat) == pytest.approx((-44.46, 27.97), abs=0.1)              # longitude first
    root = ET.parse(out / "path.kml").getroot()
    names = [n.text for n in root.iter("{http://www.opengis.net/kml/2.2}name")]
    assert {"Centre line", "Northern limit", "Southern limit", "Luxor", "10:00 UT"} <= set(names)
    assert "delta T" in (out / "path.txt").read_text(encoding="utf-8")


def test_dates_with_no_eclipse_and_mistakes(tmp_path, capsys):
    assert cli.main(["path", "2027-01-01", "--out", str(tmp_path / "a")]) == 1
    assert "2027-02-06, solar" in capsys.readouterr().err
    with pytest.raises(T.NoPath, match="2027-02-06, solar; 2027-02-20, lunar"):
        T.find(dt.date(2027, 1, 1))
    assert cli.main(["path", "--out", str(tmp_path / "b")]) == 2
    assert cli.main(["path", "2027-08-02", "--step", "0", "--out", str(tmp_path / "c")]) == 2
    capsys.readouterr()


def test_where_a_lunar_eclipse_is_seen(tmp_path, capsys):
    """2025 March 14: the Moon is high over America, sets eclipsed in Europe and rises eclipsed in New Zealand."""
    kind, e = T.find(dt.date(2025, 3, 14))
    assert kind == "lunar" and e["type"] == "total"
    ny, gr, au = (T.at_place_lunar(T.read_place(t), e) for t in
                  ("New York=40.71,-74.01", "Greenwich=51.48,0", "Auckland=-36.85,174.76"))
    assert ny["seen"] == "all" and gr["seen"] == "part"
    assert au["seen"] == "part" and au["alt"]["U1"] < 0 < au["alt"]["U4"]       # the Moon rises there during the eclipse
    zone = T.moon_up(e, np.array([40.71, 51.48, -80.0]), np.array([-74.01, 0.0, 100.0]))
    assert zone[0] == 2 and zone[1] == 1
    assert cli.main(["path", "2025-03-14", "--place", "New York=40.71,-74.01,10,America/New_York", "--out", str(tmp_path / "l")]) == 0
    assert (tmp_path / "l" / "map.png").is_file() and "All of it can be seen" in capsys.readouterr().err


def test_the_map_has_land_where_there_is_land():
    lat = np.array([[26.0, 0.0, 46.4, 90.0, -33.9, -80.0]])                 # Egypt, the Atlantic, land at the Alps, the pole,
    lon = np.array([[30.0, -30.0, 7.9, 0.0, 18.8, 0.0]])                   # South Africa, Antarctica
    got = L._land(lat, lon, 0.0)[0] > 0.5
    assert got.tolist() == [True, False, True, False, True, True]
    assert L._land(np.array([[-17.8]]), np.array([[178.0]]), 179.0)[0, 0] > 0.5     # Fiji, beside the date line


def test_the_map_puts_places_where_they_are():
    v = L.View(30.0, 10.0, 3000, 600, 400)
    x, y, far = v.to_px(30.0, 10.0)
    assert (float(x), float(y), float(far)) == pytest.approx((300, 200, 0), abs=1e-3)
    lat, lon = v.places()
    for i, j in ((50, 60), (200, 300), (390, 590)):
        px, py, _far = v.to_px(lat[i, j], lon[i, j])
        assert (float(px), float(py)) == pytest.approx((j + 0.5, i + 0.5), abs=0.01)
    edge = v.to_px(30.0 + math.degrees(3000 / L.R_KM), 10.0)
    assert float(edge[1]) == pytest.approx(0, abs=1)                        # 3000 km north of the middle is the top edge

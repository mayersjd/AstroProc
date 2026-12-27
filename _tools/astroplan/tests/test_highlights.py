"""The highlights ahead (#1251), against published dates, worked out offline.

Published values and the tolerances held to:
- oppositions: Star Walk's 2025 calendar gives Mars 2025-01-16 01:17, Saturn 2025-09-21 05:37, Neptune 2025-09-23
  12:45 and Uranus 2025-11-21 12:17 UTC. Within 3 hours: the planets' positions here are good to an arcminute or a
  few, and the Sun gains a degree on them a day, so an arcminute is about half an hour; the rest is light-time and
  aberration, left out.
- greatest elongations: the same calendar gives Venus 2025-01-10 (47°12') and 2025-06-01 (45°54'), Mercury
  2025-03-08 (18°12'), 2025-04-21 (27°24'), 2025-07-04 (25°54') and 2025-08-19 (18°36'). Within a day (the calendar
  gives no hour) and 0.15° (its values are to the arcminute).
- close pairs: timeanddate.com gives Jupiter and Saturn 0.1° apart at about 18:20 UTC on 2020-12-21. Within 0.03°
  of 0.1°, and within 12 hours: the two close at only a few arcminutes a day, so an arcminute's error in either moves
  the least separation by hours.
"""
import datetime as dt
import json

import pytest

from astroplan import highlights as H
from astroplan import orbits as O
from astroplan.cli import main

UTC = dt.timezone.utc


def J(y, m, d, h=0, mi=0):
    return O.jd(dt.datetime(y, m, d, h, mi, tzinfo=UTC))


def hours_off(jd, y, m, d, h, mi):
    return abs(jd - J(y, m, d, h, mi)) * 24


@pytest.mark.parametrize("planet,when", [("Mars", (2025, 1, 16, 1, 17)), ("Saturn", (2025, 9, 21, 5, 37)),
                                         ("Neptune", (2025, 9, 23, 12, 45)), ("Uranus", (2025, 11, 21, 12, 17))])
def test_oppositions_against_published_times(planet, when):
    got = [e for e in H.oppositions(J(2025, 1, 1), J(2025, 12, 31), (planet,))]
    assert len(got) == 1
    assert hours_off(got[0]["jd"], *when) < 3


@pytest.mark.parametrize("planet,day,deg,side", [
    ("Venus", (2025, 1, 10), 47.2, "east"), ("Venus", (2025, 6, 1), 45.9, "west"),
    ("Mercury", (2025, 3, 8), 18.2, "east"), ("Mercury", (2025, 4, 21), 27.4, "west"),
    ("Mercury", (2025, 7, 4), 25.9, "east"), ("Mercury", (2025, 8, 19), 18.6, "west")])
def test_greatest_elongations_against_published_dates(planet, day, deg, side):
    got = [e for e in H.greatest_elongations(J(*day) - 10, J(*day) + 10, (planet,))]
    assert len(got) == 1
    e = got[0]
    assert abs(e["jd"] - (J(*day) + 0.5)) <= 1.0          # the calendar's day, any hour
    assert abs(e["elong_deg"] - deg) <= 0.15 and e["side"] == side


def test_the_great_conjunction_of_2020():
    got = H.close_pairs(J(2020, 12, 15), J(2020, 12, 28), 1.0, bodies=("Jupiter", "Saturn"))
    assert len(got) == 1
    assert abs(got[0]["sep_deg"] - 0.1) <= 0.03
    assert hours_off(got[0]["jd"], 2020, 12, 21, 18, 20) <= 12


def test_close_pairs_with_the_moon_are_found_each_month():
    got = H.close_pairs(J(2025, 1, 1), J(2025, 3, 1), 3.0)
    moon_saturn = [e for e in got if set(e["bodies"]) == {"Moon", "Saturn"}]
    days = [O.from_jd(e["jd"]).date().isoformat() for e in moon_saturn]
    assert days == ["2025-01-04", "2025-02-01", "2025-02-28"]       # once a month (UTC days), as the Moon goes round
    assert all(e["sep_deg"] <= 3.0 for e in got)
    assert not any({"Moon", "Uranus"} <= set(e["bodies"]) for e in got)


def test_meteor_peaks_in_the_span():
    got = H.meteor_peaks(J(2025, 12, 1), J(2026, 1, 10), 5)
    names = [e["name"] for e in got]
    assert "Geminids" in names and "Quadrantids" in names and "Perseids" not in names
    gem = next(e for e in got if e["name"] == "Geminids")
    assert O.from_jd(gem["jd"]).date() in (dt.date(2025, 12, 13), dt.date(2025, 12, 14))


SITE = {"latitude": 40.0, "longitude": -75.0, "elevation_m": 0.0, "timezone": "America/New_York", "horizon": []}


def test_seen_from_the_site_in_the_dark_or_in_twilight():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/New_York")
    mars = next(e for e in H.oppositions(J(2025, 1, 1), J(2025, 2, 1), ("Mars",)))
    s = H.seen_from(mars, 40.0, -75.0, tz, 10.0)
    assert s["visible"] and s["best_alt"] > 70 and s["dark_sun"] == H.DARK_SUN       # up all night, high at midnight
    venus = next(e for e in H.greatest_elongations(J(2025, 1, 1), J(2025, 1, 20), ("Venus",)))
    s = H.seen_from(venus, 40.0, -75.0, tz, 10.0)
    assert s["visible"] and s["dark_sun"] == H.TWILIGHT_SUN
    assert 17 <= s["best"].astimezone(tz).hour <= 20                                 # the evening sky
    south = H.seen_from(mars, -80.0, -75.0, tz, 10.0)                                # near the South Pole in summer
    assert south["visible"] is False


def test_times_follow_daylight_saving_time():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/New_York")
    start = dt.datetime(2025, 3, 1, tzinfo=tz)
    ev = H.find(start, 30, {"site": SITE, "highlights": {"kinds": ["close pair"], "close_pair_deg": 3.0},
                            "sky": {}})
    offs = {e["time"].astimezone(tz).utcoffset() for e in ev}
    assert offs == {dt.timedelta(hours=-5), dt.timedelta(hours=-4)}                  # both sides of 2025-03-09


def test_the_command_works_offline_with_json(tmp_path, capsys):
    lib = tmp_path / "Photos"
    lib.mkdir()
    code = main(["highlights", "--root", str(lib), "--start", "2025-01-01", "--ahead", "45", "--site", "40.0,-75.0",
                 "--set", 'site.timezone="America/New_York"', "--offline", "--json"])
    assert code == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    done = next(x for x in lines if x.get("event") == "stage_done")
    js = json.loads(open(done["outputs"]["json"], encoding="utf-8").read())
    kinds = {e["kind"] for e in js["events"]}
    assert {"close pair", "opposition", "greatest elongation", "meteor shower"} <= kinds
    mars = next(e for e in js["events"] if e["kind"] == "opposition")
    assert mars["planet"] == "Mars" and mars["time"].startswith("2025-01-15T21:")    # local: the evening before
    assert "Mars at opposition" in mars["text"] and mars["seen"]["visible"] is True
    txt = (lib / "_processed").rglob("highlights.txt")
    assert any("Venus at greatest eastern elongation" in p.read_text(encoding="utf-8") for p in txt)


def test_the_command_needs_a_site_and_a_sane_span(tmp_path):
    assert main(["highlights", "--root", str(tmp_path), "--offline", "--set", "site.latitude=null"]) == 2
    assert main(["highlights", "--root", str(tmp_path), "--offline", "--site", "40,-75", "--ahead", "500"]) == 2

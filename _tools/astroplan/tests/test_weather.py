"""The night's forecast (#1301): what is sent, what comes back, and the words. Saved answers in the service's form; no
network."""
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from astroplan import cli
from astroplan import weather as W
from astroplan.config import DEFAULTS, check, load_config

UTC = dt.timezone.utc
NOW = dt.datetime(2027, 1, 10, 15, 0, tzinfo=UTC)
NIGHT = dt.date(2027, 1, 10)
GREENWICH = {"name": "Greenwich", "latitude": 51.4779, "longitude": -0.0015, "timezone": "Europe/London"}
NEW_YORK = {"name": "New York", "latitude": 40.7128, "longitude": -74.0060, "timezone": "America/New_York"}


def on(**kw) -> dict:
    return dict(DEFAULTS["weather"], enabled=True, **kw)


def answer(cloud=10, temp=4.0, dew=-3.0, gust=3.0, start=dt.datetime(2027, 1, 10, tzinfo=UTC), days=16, low=None, high=None) -> dict:
    """One place's answer, as Open-Meteo writes it. A value is a number, or a function of the hour's time."""
    ts = [start + dt.timedelta(hours=k) for k in range(24 * days)]
    col = lambda v: [v(t) if callable(v) else v for t in ts]                                          # noqa: E731
    return {"latitude": 51.5, "longitude": 0.0, "generationtime_ms": 0.2, "utc_offset_seconds": 0, "timezone": "GMT",
            "timezone_abbreviation": "GMT", "elevation": 45.0, "hourly_units": {"time": "unixtime", "temperature_2m": "\u00b0C"},
            "hourly": {"time": [int(t.timestamp()) for t in ts], "cloud_cover": col(cloud),
                       "cloud_cover_low": col(cloud if low is None else low), "cloud_cover_mid": col(0),
                       "cloud_cover_high": col(cloud if high is None else high), "relative_humidity_2m": col(60),
                       "temperature_2m": col(temp), "dew_point_2m": col(dew), "wind_speed_10m": col(2.0), "wind_gusts_10m": col(gust)}}


class Service:
    """A stand-in for Open-Meteo: it keeps what it was asked, and answers with `body` for each position."""

    def __init__(self, body=None):
        self.body, self.asked = answer() if body is None else body, []

    def __call__(self, url, _timeout):
        self.asked.append(url)
        n = len(parse_qs(urlsplit(url).query)["latitude"][0].split(","))
        if isinstance(self.body, Exception):
            raise self.body
        body = self.body if isinstance(self.body, (list, bytes)) else ([self.body] * n if n > 1 else self.body)
        return body if isinstance(body, bytes) else json.dumps(body).encode()


def tonight(tmp_path, body=None, site=GREENWICH, day=NIGHT, now=NOW, **ws) -> dict:
    s = {"weather": on(**ws), "site": site}
    return W.for_sites([site], day, s, tmp_path, fetch=Service(body), now=now)[0]


# ---------------------------------------------------------------- what is sent
def test_only_the_rounded_position_is_sent(tmp_path):
    svc = Service()
    site = dict(NEW_YORK, latitude=40.71284, longitude=-74.00602, elevation_m=10, horizon=[[0, 5]])
    W.for_sites([site], NIGHT, {"weather": on()}, tmp_path, fetch=svc, now=NOW)
    parts = urlsplit(svc.asked[0])
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://api.open-meteo.com/v1/forecast" and len(svc.asked) == 1
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert (q.pop("latitude"), q.pop("longitude")) == ("40.7", "-74.0")
    assert set(q) == {"hourly", "wind_speed_unit", "timeformat", "timezone", "forecast_days"} and q["timezone"] == "GMT"
    assert not re.search(r"40\.71|74\.00|New|elevation|horizon", svc.asked[0])


@pytest.mark.parametrize("lat,lon,want", [(51.4779, -0.0015, (51.5, 0.0)), (-33.86, 151.21, (-33.9, 151.2)), (0.04, 179.98, (0.0, 180.0)),
                                          (10, 286.0, (10.0, -74.0))])
def test_rounding(lat, lon, want):
    got = W.rounded(lat, lon)
    assert got == want or (abs(got[1]) == 180 and abs(want[1]) == 180)
    assert "-0.0" not in W.url([got]), "0 degrees has no sign"


def test_nothing_is_sent_while_it_is_off_or_offline(tmp_path):
    svc = Service()
    assert DEFAULTS["weather"]["enabled"] is False
    off = W.for_sites([GREENWICH], NIGHT, {"weather": DEFAULTS["weather"]}, tmp_path, fetch=svc, now=NOW)[0]
    assert W.for_nights([NIGHT], {"weather": DEFAULTS["weather"], "site": GREENWICH}, tmp_path, fetch=svc) == {}
    gone = W.for_sites([GREENWICH], NIGHT, {"weather": on()}, tmp_path, offline=True, fetch=svc, now=NOW)[0]
    assert svc.asked == [] and off["hours"] == [] and "off" in off["note"] and "offline" in gone["note"]


def test_what_is_kept_has_no_position(tmp_path):
    tonight(tmp_path)
    files = list(W.cache_dir(tmp_path).iterdir())
    assert len(files) == 1 and files[0].suffix == ".json"
    text = files[0].name + files[0].read_text(encoding="utf-8")
    assert "51.5" not in text and "latitude" not in text and "elevation" not in text and "CC BY 4.0" in text


def test_other_sites_only_when_comparing(tmp_path, monkeypatch):
    f = tmp_path / "sites.json"
    f.write_text(json.dumps({"version": 2, "locked": None, "sites": [GREENWICH, NEW_YORK]}), encoding="utf-8")
    monkeypatch.setenv("ASTRO_SITE", str(f))
    own = dict(GREENWICH, name="")
    assert [s["name"] for s in W.places_to_ask(own, False)] == ["Greenwich"], "known by its saved name"
    assert [s["name"] for s in W.places_to_ask(own, True)] == ["Greenwich", "New York"]
    svc = Service()
    got = W.for_sites(W.places_to_ask(own, True), NIGHT, {"weather": on()}, tmp_path, fetch=svc, now=NOW)
    assert len(svc.asked) == 1 and "latitude=51.5,40.7&longitude=0.0,-74.0" in svc.asked[0], "one request for all"
    assert [w["site"] for w in got] == ["Greenwich", "New York"]
    assert got[0]["hours"][0]["t"].endswith("+00:00") and got[1]["hours"][0]["t"].endswith("-05:00"), "each in its own time"
    assert got[1]["hours"][0]["t"][11:13] in ("16", "17"), "New York's sunset"


# ---------------------------------------------------------------- the words
def test_a_clear_night(tmp_path):
    w = tonight(tmp_path)
    assert w["words"] == ["Clear all night."] and w["note"] == "" and not w["old"]
    assert w["hours"][0]["t"] == "2027-01-10T16:00:00+00:00" and w["hours"][-1]["t"] == "2027-01-11T08:00:00+00:00"


def test_clear_for_a_part_of_it(tmp_path):
    w = tonight(tmp_path, answer(cloud=lambda t: 15 if 22 <= t.hour or t.hour <= 2 else 90))
    assert w["words"] == ["Clear from 22:00 to 02:00."]
    w = tonight(tmp_path / "2", answer(cloud=lambda t: 15 if t.hour in (19, 22, 23, 0) else 90))
    assert w["words"] == ["Clear around 19:00 and from 22:00 to 00:00."]


def test_a_cloudy_night(tmp_path):
    assert tonight(tmp_path, answer(cloud=100))["words"] == ["Cloudy all night."]
    assert tonight(tmp_path / "2", answer(cloud=lambda t: 40 if t.hour == 21 else 80))["words"] == ["Not clear: 40 % cloud at best, around 21:00."]
    high = answer(cloud=90, low=lambda t: 5 if 20 <= t.hour else 90, high=90)
    assert tonight(tmp_path / "3", high)["words"] == ["Not clear, but only high cloud from 20:00 to 23:00."]


def test_dew_and_frost(tmp_path):
    damp = answer(temp=6.0, dew=lambda t: 4.0 if t.hour < 12 else 1.0)
    assert tonight(tmp_path, damp)["words"] == ["Clear all night.", "Dew likely from 00:00: use a dew heater."]
    assert tonight(tmp_path / "2", answer(temp=-3.0, dew=-4.0))["words"][1] == "Frost likely all night: use a dew heater."


def test_wind_in_both_units(tmp_path):
    windy = answer(gust=lambda t: 12.5 if t.hour == 23 else 4.0)
    assert tonight(tmp_path, windy)["words"][1] == "Gusts up to 45 km/h around 23:00."
    assert tonight(tmp_path / "2", windy, units="us")["words"][1] == "Gusts up to 28 mph around 23:00."
    text = "\n".join(W.lines(tonight(tmp_path / "3", windy, units="us"), UTC, "us"))
    assert "39\u00b0F" in text and "Open-Meteo.com (CC BY 4.0), asked 2027-01-10 15:00" in text


def test_summer_time_and_the_sites_own_clock(tmp_path):
    """The night when clocks go back in New York (November 1, 2026): two hours read 01:00, and none is lost."""
    start = dt.datetime(2026, 10, 30, tzinfo=UTC)
    w = tonight(tmp_path, answer(start=start), site=NEW_YORK, day=dt.date(2026, 10, 31), now=start)
    clocks = [r["t"][11:16] for r in w["hours"]]
    assert clocks.count("01:00") == 2 and w["hours"][0]["t"].endswith("-04:00") and w["hours"][-1]["t"].endswith("-05:00")


# ---------------------------------------------------------------- when there is none
def test_beyond_its_reach_and_past(tmp_path):
    assert "no forecast yet" in tonight(tmp_path, day=dt.date(2027, 2, 20))["note"]
    assert "passed" in tonight(tmp_path, day=dt.date(2027, 1, 2))["note"]
    assert tonight(tmp_path, day=dt.date(2027, 1, 10), now=dt.datetime(2027, 1, 11, 2, tzinfo=UTC))["hours"], "the night going on"


def test_no_night_in_the_polar_summer(tmp_path):
    start = dt.datetime(2027, 6, 20, tzinfo=UTC)
    far = {"name": "North", "latitude": 78.2, "longitude": 15.6, "timezone": "UTC"}
    assert "doesn't set" in tonight(tmp_path, answer(start=start), site=far, day=dt.date(2027, 6, 21), now=start)["note"]


@pytest.mark.parametrize("body,said", [
    (W.NoForecast("Open-Meteo couldn't be reached (URLError)"), "couldn't be reached"),
    (b"<html>busy</html>", "isn't in the form"), (json.dumps({"hours": []}).encode(), "isn't in the form"),
    (json.dumps({"error": True, "reason": "Daily API request limit exceeded. Please try again tomorrow."}).encode(), "too many questions"),
    (json.dumps({"error": True, "reason": "Cannot initialize"}).encode(), "answered with an error"),
    (json.dumps(answer() | {"hourly": {"time": [1, 2], "cloud_cover": [1]}}).encode(), "isn't in the form")])
def test_a_service_that_fails_or_changed(tmp_path, body, said):
    w = tonight(tmp_path, body)
    assert w["hours"] == [] and said in w["note"]
    assert not W.cache_dir(tmp_path).exists(), "nothing broken is kept"
    assert "\n".join(W.lines(w, UTC, "metric")) == f"Weather at Greenwich: {w['note']}."


def test_the_last_one_is_used_and_marked(tmp_path):
    svc = Service()
    ask = lambda hours, s=svc, off=False: W.for_sites([GREENWICH], NIGHT, {"weather": on()}, tmp_path, off, s,             # noqa: E731
                                                       NOW + dt.timedelta(hours=hours))[0]
    ask(0)
    assert ask(2)["note"] == "" and len(svc.asked) == 1, "kept for three hours"
    assert ask(4)["age_h"] == 0 and len(svc.asked) == 2, "then asked again"
    broken = Service(W.NoForecast("Open-Meteo couldn't be reached (URLError)"))
    w = ask(12, broken)
    assert w["hours"] and w["age_h"] == 8 and not w["old"] and "couldn't be reached" in w["note"]
    w = ask(40, broken, True)
    assert w["old"] and w["words"][-1] == "This forecast is old: it was asked for 2 days ago."


# ---------------------------------------------------------------- in the plans and on the command line
@pytest.fixture
def service(tmp_path, monkeypatch):
    """The commands with the stand-in, a year without a network behind it."""
    today = dt.datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    svc = Service(answer(start=today))
    monkeypatch.setattr(W, "_fetch", svc)
    monkeypatch.chdir(tmp_path)
    return svc


def test_in_sky_and_plan(tmp_path, capsys, service, monkeypatch):
    from astrocore.events import Reporter
    from astroplan import whatsup
    monkeypatch.setenv("ASTRO_GEAR", str(Path(__file__).resolve().parents[2] / "sample_data" / "sample_gear.json"))
    common = ["--site=51.4779,-0.0015", "--set", "site.timezone=Europe/London"]
    assert cli.main(["sky", *common, "--offline", "--out", str(tmp_path / "off")]) == 0
    assert "weather" not in json.loads((tmp_path / "off" / "sky.json").read_text(encoding="utf-8")) and service.asked == []
    assert cli.main(["plan", "--target", "M 31", "--days", "30", *common, "--set", "plan.check_planets=false", "--set", "weather.enabled=true",
                     "--out", str(tmp_path / "p")]) == 0
    plan = json.loads((tmp_path / "p" / "plan.json").read_text(encoding="utf-8"))
    best = [n for n in plan["nights"] if n.get("weather")]
    assert len(best) == 3 and len(service.asked) == 1 and "- Weather: " in (tmp_path / "p" / "plan.txt").read_text(encoding="utf-8")
    cfg = load_config(None, {"site": {"latitude": 51.4779, "longitude": -0.0015, "timezone": "Europe/London"},
                             "weather": {"enabled": True}, "sky": {"kinds": ["planet"], "eclipse_months": 0}})
    whatsup.run_sky(cfg, dt.date.today(), None, tmp_path / "lib", tmp_path / "s", Reporter("astroplan"), True, weather_fetch=service)
    assert "Weather: no forecast was asked for" in (tmp_path / "s" / "sky.txt").read_text(encoding="utf-8")
    capsys.readouterr()


def test_the_command(tmp_path, capsys, service):
    assert cli.main(["weather", "--site=51.4779,-0.0015"]) == 2
    said = capsys.readouterr()
    assert "rounded to 0.1 degree" in said.out + said.err and "non-commercial" in said.out + said.err and service.asked == []
    assert cli.main(["weather", "--site=51.4779,-0.0015", "--set", "weather.enabled=true", "--json"]) == 0
    said = capsys.readouterr()
    ev = [json.loads(ln) for ln in said.out.splitlines()]
    assert ev[-1]["outputs"]["sites"][0]["words"] == ["Clear all night."] and "dew point" in said.err
    assert not positions(said.out + said.err), "no position in what it says"


def positions(text: str) -> list[str]:
    """Greenwich's position in a text, as it is or as it is sent. The times in it are left out: at 51.4 seconds past a
    minute one holds the latitude's digits (#1632)."""
    return re.findall(r"(?<![\d.])(?:51\.[45]\d*|-0\.0015)(?![\d.])", re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:[\d:.]+(?:[+-]\d\d:\d\d|Z)?", "", text))


def test_a_time_is_no_position():
    assert positions('"asked": "2027-01-10T15:00:51.477903+00:00"') == [] and positions("15.51.4, 151.4, 51.60") == []
    assert positions('"latitude": 51.4779, at 51.5, -0.0015 E') == ["51.4779", "51.5", "-0.0015"]


def test_the_settings_are_checked():
    for key, bad in (("units", "metre"), ("refresh_hours", 0.1)):
        cfg = load_config(None)
        cfg["weather"][key] = bad
        with pytest.raises(ValueError, match=f"weather.{key}"):
            check(cfg)


def test_errors_never_name_the_address(monkeypatch):
    import urllib.error

    from astrocore import skyimage
    for e, said in ((urllib.error.HTTPError("https://x/?latitude=51.5", 429, "Too Many", None, None), "too many questions"),
                    (urllib.error.HTTPError("https://x/?latitude=51.5", 500, "x", None, None), "HTTP 500"),
                    (TimeoutError("https://x/?latitude=51.5"), "couldn't be reached (TimeoutError)")):
        def fail(_url, _timeout, e=e):
            raise e
        monkeypatch.setattr(skyimage, "_download", fail)
        with pytest.raises(W.NoForecast) as got:
            W._fetch("https://x/?latitude=51.5", 1)
        assert said in str(got.value) and "51.5" not in str(got.value)


"""astroplan prepare (#1300): a trip prepared with a stand-in network, then the network cut off."""
import datetime as dt
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image
from test_plan import fake_table
from test_sky import fake_sbdb
from test_weather import Service, answer

from astroplan import catalogs as C
from astroplan import cli
from astroplan import prepare as P
from astroplan import targets as T
from astroplan import weather as W
from astrocore import horizons as H
from astrocore import skyimage as SI
from astrocore import sunmoon as SM

UTC = dt.timezone.utc
FIRST, LAST = dt.date(2027, 7, 30), dt.date(2027, 8, 4)            # Luxor, and the total eclipse of 2027-08-02
LUXOR = "Luxor=25.69,32.64,80,Africa/Cairo"
TRIP = ["--start", str(FIRST), "--end", str(LAST), "--place", LUXOR, "--target", "C/2026 Z1", "--target", "M 42", "--months", "2"]
PLACE = ["--site", "25.69,32.64,80", "--set", "site.timezone=Africa/Cairo"]
M42 = "M 42 Great Orion Nebula"
OFF = "Horizons not reachable (URLError: no network)"


class Network:
    """Stand-ins for all the services, which can be switched off one by one. Horizons answers with the Sun and the Moon
    where astrocore's ephemeris has them, so the eclipse is the real one, and with a body that moves evenly for a comet."""

    def __init__(self):
        self.asked, self.off, self.weather = [], set(), Service(answer(start=dt.datetime(2027, 7, 29, tzinfo=UTC)))
        self.sbdb = fake_sbdb()

    def _ask(self, who):
        self.asked.append(who)
        return who in self.off

    def horizons(self, params, _timeout):
        body = params["COMMAND"].strip("'")
        if self._ask("horizons"):
            return None, OFF
        start, stop, step = H._span(params)
        if body not in ("10", "301"):
            return fake_table(start, stop, step, dra=0.5, ddec=-0.5), None
        ts = [start + dt.timedelta(minutes=step * k) for k in range(int((stop - start).total_seconds() // 60 // step) + 1)]
        site = params["CENTER"].startswith("'coord")
        lon, lat, km = (float(x) for x in params["SITE_COORD"].strip("'").split(",")) if site else (0, 0, 0)
        return table(ts, "sun" if body == "10" else "moon", (lat, lon, km * 1000) if site else None), None

    def orbits(self, params, timeout):
        return (None, "JPL SBDB not reachable") if self._ask("orbits") else self.sbdb(params, timeout)

    def picture(self, url, _timeout):
        if self._ask("sky"):
            raise OSError("no network")
        n = int(re.search(r"(?:Pixels|width)=(\d+)", url)[1])
        b = io.BytesIO()
        Image.effect_noise((n, n), 60).save(b, "JPEG")
        return b.getvalue()

    def forecast(self, url, timeout):
        if self._ask("weather"):
            raise W.NoForecast("no network")
        return self.weather(url, timeout)


def table(ts, body, site):
    """A Horizons table of the Sun or the Moon at the times ts, geocentric or from a site."""
    out = ["Target body name: X   {source: x}", " Date__(UT)__HR:MN, , , R.A.___(ICRF), DEC____(ICRF), delta, deldot,", "$$SOE"]
    for t in ts:
        ra, dec, au = position_of(body, t, site)
        out.append(f" {t:%Y-%b-%d %H:%M}, , , {ra:.7f}, {dec:.7f}, {au:.10f}, 0.0,")
    return "\n".join([*out, "$$EOE"])


def position_of(body, t, site):
    """RA and Dec (J2000) and distance in au of the Sun or the Moon, by astrocore's own ephemeris."""
    p = SM.positions(t, *site) if site else SM.geocentric(t)
    T = SM._jd_T(t)[1]
    ra, dec, km = p[body]
    return *SM.precess(ra, dec, T), km / 149597870.7


@pytest.fixture
def net(monkeypatch, tmp_path):
    n = Network()
    monkeypatch.setattr(H, "_fetch", n.horizons)
    monkeypatch.setattr(C, "_fetch", n.orbits)
    monkeypatch.setattr(SI, "_download", n.picture)
    monkeypatch.setattr(W, "_fetch", n.forecast)
    monkeypatch.setattr(P, "PAUSE_S", 0)
    from astroplan import whatsup
    whatsup._ECLIPSE_MEMO.clear()
    return n


def prepare(root, *more, code=0):
    assert cli.main(["prepare", "--root", str(root), *TRIP, "--out", str(root / "ready"), *more]) == code
    return json.loads((root / "ready" / "prepare.json").read_text(encoding="utf-8")), \
        (root / "ready" / "prepare.txt").read_text(encoding="utf-8")


def states(res):
    return {(i["what"], i["target"]): i["state"] for i in res["items"]}


def test_a_trip_prepared_then_without_a_network(net, tmp_path):
    before, text = prepare(tmp_path, "--check")
    assert set(states(before).values()) == {"missing"} and not net.asked        # --check asks nothing
    assert "Missing" in text and "Positions of C/2026 Z1 at Luxor" in text

    res, text = prepare(tmp_path, "--set", "weather.enabled=true", "--set", "catalogs.refresh_hours=1")
    assert set(states(res).values()) <= {"ready", "later"} and not res["failed"], text
    assert states(res)[("positions", "C/2026 Z1")] == states(res)[("sky", M42)] == states(res)[("eclipses", None)] == "ready"
    assert str(tmp_path / "_processed" / "_calibration" / "astroplan") in text
    asked = len(net.asked)
    prepare(tmp_path)                                   # again: everything is there, so nothing is asked for
    assert len(net.asked) == asked

    net.off = {"horizons", "orbits", "sky", "weather"}
    run = lambda *a: cli.main([*a, "--root", str(tmp_path)])                                        # noqa: E731
    # a plan for other nights inside the trip, from a site 10 km away
    out = tmp_path / "plan"
    assert run("plan", "--offline", "--target", "C/2026 Z1", "--start", "2027-08-01", "--days", "2", "--site", "25.75,32.7,80",
               "--set", "site.timezone=Africa/Cairo", "--out", str(out)) == 0
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    n = plan["nights"][0]
    t = dt.datetime.fromisoformat(n["best_time"]) if n.get("best_time") else None
    if t:                                                # the body moves 0.5 degrees a day from where the span started
        gone = (t - dt.datetime(2027, 7, 28, tzinfo=UTC)).total_seconds() / 86400
        assert n["ra"] == pytest.approx(70.5 + 0.5 * gone, abs=0.02)
    assert run("sky", "--offline", "--start", "2027-08-01", *PLACE, "--out", str(tmp_path / "sky")) == 0
    assert run("frame", "--offline", "--target", "M 42", "--start", "2027-08-01", "--out", str(tmp_path / "frame")) == 0
    assert json.loads((tmp_path / "frame" / "frame.json").read_text(encoding="utf-8"))["sky_image"]["source"] == "cache"
    assert run("eclipses", "--offline", "--start", "2027-07-31", "--months", "2", *PLACE, "--out", str(tmp_path / "ecl")) == 0
    ecl = json.loads((tmp_path / "ecl" / "eclipses.json").read_text(encoding="utf-8"))["eclipses"]
    sun = next(e for e in ecl if e["kind"] == "solar")
    assert sun["confirmed"] and sun["local"]["type"] == "total" and sun["local"]["duration_min"] == pytest.approx(6.3, abs=0.2)
    assert run("shoot", "--date", "2027-08-02", "--gear", "Mak", *PLACE, "--out", str(tmp_path / "shoot")) == 0
    assert not [p for p in (tmp_path / "_processed").rglob("*") if p.suffix in (".part", ".tmp", ".old")]


def test_one_service_missing_is_named_and_the_rest_is_there(net, tmp_path):
    net.off = {"sky"}
    res, text = prepare(tmp_path, code=4)
    st = states(res)
    assert st[("sky", M42)] == "missing" and st[("positions", "C/2026 Z1")] == st[("eclipses", None)] == "ready"
    assert res["failed"] == [f for f in res["failed"] if f.startswith(f"Sky images of {M42}")] and res["failed"]
    assert re.search(r"Missing\n  Sky images of M 42 Great Orion Nebula: until then the framing view draws its chart without them", text)
    # and the other way round: without Horizons, a plan still comes from the orbit list, and says so
    net.off = {"horizons"}
    other = tmp_path / "other"
    other.mkdir()
    res, text = prepare(other, code=4)
    st = states(res)
    assert st[("sky", M42)] == st[("orbits", None)] == "ready" and st[("positions", "C/2026 Z1")] == st[("eclipses", None)] == "missing"
    assert "worked out here, good to a few arcminutes" in text and "not worked out for here" in text


def test_the_forecast_when_it_reaches(net, tmp_path):
    """Nearer the time the forecast is fetched too, when it is switched on."""
    from astroplan.config import load_config
    s = load_config(None, {"weather": {"enabled": True}})
    greenwich = {"name": "Greenwich", "lat": 51.4779, "lon": -0.0015, "h": 45.0, "zone": "Europe/London"}
    now = dt.datetime.now(UTC)
    trip = P.Trip(s, tmp_path, [greenwich], now.date(), now.date(), [], months=1)
    row = lambda: next(i for i in P.survey(trip, now) if i.what == "weather")                       # noqa: E731
    assert row().state == "missing"
    row().get(P.Polite())
    assert net.asked == ["weather"] and row().state == "ready" and row().requests == 0
    trip.first = trip.last = now.date() + dt.timedelta(days=30)
    assert row().state == "later" and "16 days ahead" in row().note


def test_what_a_place_elsewhere_lacks(net, tmp_path):
    """The eclipse is worked out for the place prepared; another place is told that its own view needs the internet."""
    prepare(tmp_path)
    net.off = {"horizons"}
    assert cli.main(["eclipses", "--offline", "--root", str(tmp_path), "--start", "2027-07-31", "--months", "2", "--site", "36.53,-6.29",
                     "--out", str(tmp_path / "e")]) == 0
    text = (tmp_path / "e" / "eclipses.txt").read_text(encoding="utf-8")
    assert "total somewhere on Earth; what your site sees of it needs internet to work out" in text


def test_refresh_keeps_the_old_positions_until_new_ones_come(net, tmp_path):
    prepare(tmp_path)
    folder = tmp_path / "_processed" / "_calibration" / "astroplan" / "horizons"
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    net.off = {"horizons"}
    res, _ = prepare(tmp_path, "--refresh", code=4)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert states(res)[("positions", "C/2026 Z1")] == "ready"
    net.off, net.asked = set(), []
    prepare(tmp_path, "--refresh")
    assert net.asked.count("horizons") == 1 and net.asked.count("orbits") == 2         # an eclipse doesn't change


def test_ages_are_shown(net, tmp_path):
    prepare(tmp_path)
    folder = tmp_path / "_processed" / "_calibration" / "astroplan" / "horizons"
    long_ago = (dt.datetime.now(UTC) - dt.timedelta(days=20)).isoformat(timespec="seconds")
    for f in folder.glob("*.json"):
        f.write_text(re.sub(r'"asked": "[^"]+"', f'"asked": "{long_ago}"', f.read_text(encoding="utf-8")), encoding="utf-8")
    res, text = prepare(tmp_path, "--check")
    row = next(i for i in res["items"] if i["what"] == "positions")
    assert row["state"] == "ready" and row["old"] and row["age_days"] == pytest.approx(20, abs=0.1)
    assert "Positions of C/2026 Z1 at Luxor (asked 20 days ago: prepare again nearer the time)" in text


def test_a_stopped_download_leaves_nothing_broken(net, tmp_path, monkeypatch):
    real = Path.replace

    def stop(self, target):
        if "horizons" in str(target):
            raise KeyboardInterrupt
        return real(self, target)
    monkeypatch.setattr(Path, "replace", stop)
    with pytest.raises(KeyboardInterrupt):
        prepare(tmp_path)
    monkeypatch.setattr(Path, "replace", real)
    folder = tmp_path / "_processed" / "_calibration" / "astroplan" / "horizons"
    assert folder.is_dir() and not list(folder.glob("*.json"))
    assert set(states(prepare(tmp_path)[0]).values()) == {"ready"}


def test_one_request_at_a_time_with_a_pause():
    now, slept = [0.0], []

    def sleep(s):
        slept.append(s)
        now[0] += s
    p = P.Polite(sleep=sleep, clock=lambda: now[0])
    for host in ("a", "a", "b", "a"):
        p.one(host, lambda: None)
    assert slept == [P.PAUSE_S] * 2 and p.count == 4           # b is another service: no pause before it


@pytest.mark.parametrize("bad", [["--end", "2027-07-01"], ["--end", "2028-07-01"], ["--months", "0"], ["--place", "nowhere"],
                                 ["--target", "NGC 99999"]])
def test_refused(net, tmp_path, bad):
    assert cli.main(["prepare", "--root", str(tmp_path), "--start", str(FIRST), "--place", LUXOR, *bad]) == 2
    assert not net.asked


def test_no_place(net, tmp_path):
    assert cli.main(["prepare", "--root", str(tmp_path), "--start", str(FIRST)]) == 2



def test_serve_says_what_is_ready_and_marks_what_needs_the_network(net, tmp_path):
    from astroplan.config import load_config
    from astroplan.serve import Server
    s = load_config(None, {"site": {"latitude": 25.69, "longitude": 32.64, "timezone": "Africa/Cairo"}, "sky": {"eclipse_months": 0},
                           "general": {"output_dirname": "_processed"}})
    sv = Server(s, tmp_path / "_processed")
    ask = {"start": str(FIRST), "end": str(LAST), "places": [LUXOR], "targets": ["C/2026 Z1", "M 42"], "months": 2}
    r = sv.op_prepare({"id": 1, **ask}, None)
    assert {i["state"] for i in r["items"]} == {"missing"} and r["requests"] > 5 and r["mb"] > 1 and "Missing" in r["text"]
    assert not net.asked and sv.op_prepare({"id": 2, **ask, "places": ["x=95,0"]}, None)["_error"].startswith("'x=95,0'")
    prepare(tmp_path)
    r = sv.op_prepare({"id": 3, **ask}, None)
    assert {i["state"] for i in r["items"]} == {"ready"} and (r["requests"], r["mb"]) == (0, 0.0)
    rows = [{"target": {**T.resolve(n).to_dict(), "maj_arcmin": None}} for n in ("C/2026 Z1", "C/2026 Z2", "Jupiter")]
    P.lacking(rows, s, sv.lib, dt.date(2027, 8, 1))
    assert [x.get("lacks") for x in rows] == ["", "positions", None]
    rows = [{"target": T.resolve(n).to_dict()} for n in ("M 42", "M 31")]
    P.lacking(rows, s, sv.lib, dt.date(2027, 8, 1))
    assert [x["lacks"] for x in rows] == ["", "sky images"]

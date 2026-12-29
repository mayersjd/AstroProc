"""JPL Horizons client: commands, a stand-in answer parsed, the cache, errors."""
import datetime as dt
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import horizons  # noqa: E402

UTC = dt.timezone.utc

TABLE = """Target body name: Jupiter (599)                  {source: jup365_merged}
 Date__(UT)__HR:MN:SS, , , R.A.___(ICRF), DEC____(ICRF), dRA*cosD,d(DEC)/dt,  APmag,   S-brt, Illu%, Ang-diam,             r,        rdot,             delta,     deldot,     S-O-T,/r,     S-T-O,  PsAng,  PsAMV,
$$SOE
 2026-Nov-05 00:00:00.000, , , 118.10000, 21.50000, -6.000, 1.000, -2.45, 5.4, 99.2, 42.10, 5.2, 0.5, 4.5, -20.0, 120.1,/L, 9.1, 290.0, 100.0,
 2026-Nov-05 01:00:00.000, , , 118.09000, 21.50100, -6.100, 1.000, -2.45, 5.4, 99.2, 42.12, 5.2, 0.5, 4.5, -20.0, 120.2,/L, 9.1, 290.0, 100.0,
$$EOE
"""


def test_commands():
    assert horizons.comet_command("C/2023 A3") == "DES=C/2023 A3;CAP;NOFRAG"
    assert horizons.comet_command("12P") == "DES=12P;CAP;NOFRAG"
    assert horizons.small_body_command("4 Vesta") == "4;"
    assert horizons.small_body_command("(433) Eros") == "433;"
    assert horizons.small_body_command("2024 YR4") == "DES=2024 YR4;"
    assert horizons.small_body_command("Vesta") == "Vesta;"
    assert horizons.designation_from_name("C2020 F3 NEOWISE") == "C/2020 F3"
    assert horizons.designation_from_name("12P Pons-Brooks") == "12P"
    assert horizons.designation_from_name("Orion Nebula") is None


def test_parse_disc_columns():
    rows = horizons.parse(TABLE)
    assert len(rows) == 2
    r = rows[0]
    assert r["ra"] == 118.1 and r["tmag"] == -2.45 and r["ang_diam"] == 42.10 and r["illum"] == 99.2
    assert r["delta"] == 4.5 and r["sot"] == 120.1 and r["phase"] == 9.1
    mid = horizons.at(rows, dt.datetime(2026, 11, 5, 0, 30, tzinfo=UTC))
    assert mid["ang_diam"] == pytest.approx(42.11)
    assert horizons.motion(r)["speed_arcsec_min"] == pytest.approx(math.hypot(6, 1) / 60)


def test_query_cache_and_errors(tmp_path):
    calls = []

    def fetch(params, timeout):
        calls.append(params)
        return TABLE, None
    t0 = dt.datetime(2026, 11, 5, 0, 0, tzinfo=UTC)
    q = horizons.query("599", t0, t0 + dt.timedelta(hours=1), {"latitude": 51.48, "longitude": 0.0}, 60,
                       cache_dir=tmp_path, quantities=horizons.DISC_QUANTITIES, fetch=fetch)
    assert q["ok"] and q["target"] == "Jupiter (599)" and q["center"] == "topocentric"
    assert calls[0]["COMMAND"] == "'599'" and calls[0]["QUANTITIES"] == f"'{horizons.DISC_QUANTITIES}'"
    q2 = horizons.query("599", t0, t0 + dt.timedelta(hours=1), {"latitude": 51.48, "longitude": 0.0}, 60,
                        cache_dir=tmp_path, quantities=horizons.DISC_QUANTITIES, fetch=fetch)
    assert q2["ok"] and q2["source"].startswith("cache") and len(calls) == 1
    bad = horizons.query("nope;", t0, t0, {}, 60, fetch=lambda p, t: ("No matches found.", None))
    assert not bad["ok"] and "No matches" in bad["error"]
    off = horizons.query("599", t0, t0, {}, 60, fetch=lambda p, t: (None, "Horizons not reachable (test)"))
    assert not off["ok"] and "not reachable" in off["error"]


def test_same_request_as_cometproc_08():
    """cometproc has cached its answers under a hash of these exact parameters: keep them."""
    start = dt.datetime(2023, 2, 15, 1, 0)
    p = horizons.observer_params("DES=C/2022 E3;CAP;NOFRAG", start, start, 5, {"latitude": 51.48, "longitude": 0.0})
    old = {"format": "json", "COMMAND": "'DES=C/2022 E3;CAP;NOFRAG'", "OBJ_DATA": "'NO'", "MAKE_EPHEM": "'YES'",
           "EPHEM_TYPE": "'OBSERVER'", "START_TIME": "'2023-02-15 01:00'", "STOP_TIME": "'2023-02-15 01:00'",
           "STEP_SIZE": "'5 m'", "QUANTITIES": "'1,3,9,19,20,23,27'", "ANG_FORMAT": "'DEG'", "CSV_FORMAT": "'YES'",
           "EXTRA_PREC": "'YES'", "TIME_DIGITS": "'SECONDS'", "CENTER": "'coord@399'", "COORD_TYPE": "'GEODETIC'",
           "SITE_COORD": "'0.00000,51.48000,0.0000'"}
    assert json.dumps(p, sort_keys=True) == json.dumps(old, sort_keys=True)


# --------------------------------------------------------------------------- a kept answer for a longer time (#1300)
SITE = {"latitude": 51.48, "longitude": 0.0, "elevation_m": 45.0}


def _moving(params, _timeout):
    """A body at RA 10 + 1 degree a day from 2027-01-01, on the rows asked for."""
    start, stop, step = horizons._span(params)
    lines = ["Target body name: Test body   {source: x}", " Date__(UT)__HR:MN, , , R.A.___(ICRF), DEC____(ICRF), delta,", "$$SOE"]
    for k in range(int((stop - start).total_seconds() // 60 // step) + 1):
        t = start + dt.timedelta(minutes=step * k)
        lines.append(f" {t:%Y-%b-%d %H:%M}, , , {10 + (t - dt.datetime(2027, 1, 1, tzinfo=UTC)).total_seconds() / 86400:.6f}, 5.0, 1.0,")
    return "\n".join([*lines, "$$EOE"]), None


def _off(_params, _timeout):
    return None, f"{horizons.NOT_REACHABLE} (test)"


def test_a_kept_answer_for_a_longer_time_is_used_without_a_network(tmp_path):
    d = lambda day, h=0: dt.datetime(2027, 1, day, h, tzinfo=UTC)                                    # noqa: E731
    ask = lambda a, b, fetch=_off, site=SITE, step=20, near=0.5, **kw: horizons.query("X;", a, b, site, step, cache_dir=tmp_path, fetch=fetch,   # noqa: E731
                                                                                      near_deg=near, **kw)
    assert ask(d(1), d(12), _moving)["source"] == "horizons"
    r = ask(d(3, 12), d(5, 12))
    assert r["ok"] and r["source"].startswith("kept") and r["target"] == "Test body" and r["center"] == "topocentric"
    assert abs((dt.datetime.now(UTC) - r["asked"]).total_seconds()) < 60
    direct = horizons.query("X;", d(3, 12), d(5, 12), SITE, 20, fetch=_moving)["rows"]
    assert [x["time"] for x in r["rows"]] == [x["time"] for x in direct]                             # the rows a request would have got
    assert [x["ra"] for x in r["rows"]] == pytest.approx([x["ra"] for x in direct])
    # another start and a coarser step: between the kept rows
    r = ask(d(3) + dt.timedelta(minutes=7), d(4), step=30)
    t = r["rows"][5]["time"]
    assert r["rows"][5]["ra"] == pytest.approx(10 + (t - d(1)).total_seconds() / 86400, abs=1e-5)
    # a site 0.3 degrees away will do; not one further off, a finer step, other values, more time or another body
    assert ask(d(3), d(4), site=dict(SITE, latitude=51.78))["ok"]
    for bad in ({"site": dict(SITE, latitude=52.1)}, {"site": {}}, {"step": 10}, {"quantities": "1,20"}, {"near": 0.0, "site": dict(SITE, latitude=51.5)}):
        assert not ask(d(3), d(4), **bad)["ok"], bad
    assert not ask(d(3), d(20))["ok"] and not horizons.query("Y;", d(3), d(4), SITE, 20, cache_dir=tmp_path, fetch=_off, near_deg=0.5)["ok"]
    assert not horizons.query("X;", d(3), d(4), SITE, 20, cache_dir=tmp_path, fetch=_off)["ok"]      # only when asked to
    # an answer that isn't "not reachable" is passed on, and a broken file is left alone
    assert ask(d(3), d(4), lambda *_: (None, "Horizons: no such body"))["error"] == "Horizons: no such body"
    (tmp_path / "0.json").write_text('{"params": {"COMMAND"', encoding="utf-8")
    assert ask(d(3, 12), d(5, 12))["ok"]


def test_the_newest_kept_answer_wins_and_old_files_still_count(tmp_path):
    a, b = dt.datetime(2027, 1, 1, tzinfo=UTC), dt.datetime(2027, 1, 9, tzinfo=UTC)
    for k, extra in enumerate((0, 1)):
        horizons.query("X;", a, b + dt.timedelta(days=extra), SITE, 20, cache_dir=tmp_path, fetch=_moving)
        f = max(tmp_path.glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
        body = json.loads(f.read_text(encoding="utf-8"))
        body["asked"] = f"2027-02-0{k + 1}T00:00:00+00:00"
        f.write_text(json.dumps(body), encoding="utf-8")
    r = horizons.query("X;", a + dt.timedelta(days=1), a + dt.timedelta(days=2), SITE, 20, cache_dir=tmp_path, fetch=_off, near_deg=0)
    assert r["asked"].day == 2
    for f in tmp_path.glob("*.json"):                 # as written before 1.8.0: no time in it, so the file's own
        body = json.loads(f.read_text(encoding="utf-8"))
        f.write_text(json.dumps({"params": body["params"], "result": body["result"]}), encoding="utf-8")
    r = horizons.query("X;", a + dt.timedelta(days=1), a + dt.timedelta(days=2), SITE, 20, cache_dir=tmp_path, fetch=_off, near_deg=0)
    assert r["ok"] and abs((dt.datetime.now(UTC) - r["asked"]).total_seconds()) < 60

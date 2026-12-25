"""How high the target stood (astrocore.targetheight): heights against Astropy's for a public observatory, and what
the advice, the session health report, the optics history and the log say of them."""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import time

import numpy as np
import pytest

from astrocore import advisor, health, history, targetheight
from astrocore import site as site_file
from astrocore.targetheight import Track, airmass

LAT, LON = 51.4769, -0.0005                        # the Royal Observatory, Greenwich
SITE = {"name": "Royal Observatory, Greenwich", "latitude": LAT, "longitude": LON, "elevation_m": 46.0, "timezone": "UTC"}
M42, M57, M8 = (83.822, -5.391), (283.396, 33.029), (270.904, -24.387)

# apparent altitudes from Astropy 8.0.3 (AltAz, 1010 hPa, 10 degC), an implementation of its own
KNOWN = [("rising", M42, "2026-01-10", [("18:30", 15.737), ("20:00", 26.267), ("23:00", 32.351)]),
         ("setting", M57, "2026-11-20", [("19:00", 42.751), ("21:00", 24.585), ("23:00", 9.040)]),
         ("never high", M8, "2026-07-10", [("22:30", 14.075), ("23:30", None)])]


def _t(day, clock):
    return dt.datetime.fromisoformat(f"{day}T{clock}:00")


def _track(target, **more):
    return Track(*target, LAT, LON, "UTC", **more)


@pytest.fixture
def new_york_computer(monkeypatch):
    """A computer whose own zone is New York's, where the system lets a program set it (not Windows)."""
    if not hasattr(time, "tzset"):
        pytest.skip("this system has no time.tzset")
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


# ---------------------------------------------------------------------------- the heights
@pytest.mark.parametrize("what,target,day,points", KNOWN, ids=[k[0] for k in KNOWN])
def test_heights_agree_with_astropy(what, target, day, points):
    tr = _track(target)
    for clock, alt in points:
        if alt is not None:
            assert tr.altitude(_t(day, clock)) == pytest.approx(alt, abs=0.03), (what, clock)


def test_air_mass_is_kasten_and_youngs():
    assert [round(airmass(a), 2) for a in (90, 60, 30, 10)] == [1.0, 1.15, 1.99, 5.59]
    assert airmass(0) == pytest.approx(38, abs=0.1)
    assert np.isnan(airmass(-1)) and np.isnan(airmass(float("nan")))


def test_the_camera_clock_its_zone_and_its_error():
    t = _t("2026-01-10", "20:00")
    want = _track(M42).altitude(t)
    assert Track(*M42, LAT, LON, "UTC-5").altitude(t - dt.timedelta(hours=5)) == pytest.approx(want)
    late = t + dt.timedelta(minutes=30)
    assert _track(M42, clock_offset_s=-1800).altitude(late) == pytest.approx(want)
    own = late.replace(tzinfo=dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=9)))       # a photo with its own offset
    assert Track(*M42, LAT, LON, "UTC-5", clock_offset_s=-1800).altitude(own) == pytest.approx(want)


def test_the_best_of_the_night_and_of_the_site():
    # M 57 on a November evening: the meridian is crossed before dark, so the best is as it gets dark
    h = _track(M57).session([_t("2026-11-20", c) for c in ("19:00", "21:00", "23:00")])
    assert h["altitude_night_best_deg"] == pytest.approx(57.5, abs=1.0) and h["altitude_night_best_at"][11:13] == "17"
    assert h["altitude_site_best_deg"] == pytest.approx(71.6, abs=0.1) and h["altitude_site_best_month"] in ("June", "July")
    # M 8 never gets far up from there
    h = _track(M8).session([_t("2026-07-10", "22:30")])
    assert h["altitude_site_best_deg"] == pytest.approx(14.2, abs=0.1)


def test_a_midsummer_night_without_darkness_still_has_a_best():
    tr = Track(*M57, 65.0, 25.0, "UTC")
    alt, when = tr.night_best(dt.datetime(2026, 6, 21, 22, 0))
    assert alt > 50 and abs((when - dt.datetime(2026, 6, 21, 22, 20)).total_seconds()) < 2 * 3600


# ---------------------------------------------------------------------------- the advice
def _advice(target, day, clocks):
    return advisor.height_item(_track(target).session([_t(day, c) for c in clocks]), "g")


def test_advice_for_a_target_shot_as_it_set():
    a = _advice(M57, "2026-11-20", ("19:00", "21:00", "23:00"))
    assert a["level"] == advisor.CHANGE and "sank from 43° to 9°" in a["message"] and "start earlier" in a["message"]
    assert "1.5 to 6.1 times as much air" in a["message"] or "1.5 to 6.2 times as much air" in a["message"]


def test_advice_for_a_target_shot_as_it_rose():
    a = _advice(M42, "2026-01-10", ("17:30", "18:00", "18:30"))
    assert a["level"] == advisor.CHANGE and "rose from" in a["message"] and "start later" in a["message"]


def test_advice_for_a_target_that_is_better_before_dawn():
    a = _advice(M57, "2026-01-20", ("17:50", "18:10", "18:30"))              # sinking, but up again by morning
    assert a["level"] == advisor.CHANGE and a["altitude_night_best_at"].startswith("2026-01-21T06") \
        and "start later" in a["message"]


def test_advice_for_a_target_that_never_rises_high():
    a = _advice(M8, "2026-07-10", ("22:15", "22:45", "23:15"))
    assert a["level"] == advisor.INFO and "never stands higher than 14° from this site" in a["message"]


def test_advice_for_a_better_month_and_for_a_high_target():
    # M 42 in April, low in the west at dusk and gone: another month
    a = _advice(M42, "2026-04-10", ("20:10", "20:20", "20:30"))
    assert a["level"] == advisor.CHANGE and "in December, when it is highest around midnight" in a["message"], a["message"]
    a = _advice(M57, "2026-07-10", ("23:00", "23:30", "23:59"))
    assert a["level"] == advisor.OK and "high enough" in a["message"]


def test_a_comet_gets_no_advice_on_another_month():
    h = _track(M42, moves=True).session([_t("2026-04-10", c) for c in ("20:10", "20:30")])
    a = advisor.height_item(h, "g")
    assert a["level"] == advisor.INFO and "best for that night" in a["message"] and "December" not in a["message"]


def test_below_the_horizon_points_at_the_clock():
    a = _advice(M42, "2026-07-10", ("22:00", "23:00"))
    assert a["level"] == advisor.INFO and "time zone" in a["message"]


# ---------------------------------------------------------------------------- a night's run folder
FIELDS = ["path", "timestamp", "cls", "group", "stars", "fwhm_px", "elong", "sky", "exposure_s"]
GROUP = "1000mm_ISO800_120s"


def _night(tmp_path, target, day, start, hours, seeing=2.5, loss=0.25, cloud=None, focus=0.0, scale=1.0, n=90,
           suffix=".CR2", frames=True):
    """A night whose stars grow and dim as the air over the target says, plus a drifting focus or a cloud."""
    t0, tr, rng = _t(day, start), _track(target), np.random.default_rng(4)
    rows, listed = [], []
    for i in range(n):
        t = t0 + dt.timedelta(hours=hours * i / (n - 1))
        x = airmass(tr.altitude(t))
        size = np.hypot(seeing * x ** 0.6 / scale, 1.5) * (1 + focus * i / (n - 1)) * (1 + 0.02 * rng.standard_normal())
        light = 10 ** (-0.4 * loss * x) * (0.4 if cloud and cloud[0] <= i <= cloud[1] else 1.0)
        rows.append({"path": f"C:/n/IMG_{i:04d}{suffix}", "timestamp": t.isoformat(), "cls": "light", "group": GROUP,
                     "stars": f"{900 * light:.0f}", "fwhm_px": f"{size:.3f}", "elong": "1.10", "sky": "0.02",
                     "exposure_s": "120"})
        listed.append({"path": rows[-1]["path"], "m": [[1, 0, 9 * rng.standard_normal()], [0, 1, 9 * rng.standard_normal()]],
                       "k": 1 / light})
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    if frames:
        (tmp_path / "stacks" / GROUP).mkdir(parents=True)
        (tmp_path / "stacks" / GROUP / "report.json").write_text(
            json.dumps({"group": GROUP, "frames": listed, "fwhm_px_median": 3.0, "image_scale_arcsec_px": scale}), encoding="utf-8")
    (tmp_path / "gear.json").write_text(json.dumps({"groups": {GROUP: {"measured_scale_arcsec_px": scale}}}), encoding="utf-8")
    return tmp_path


def _kinds(rep):
    return [f["kind"] for f in rep["findings"] if f["kind"] != "dithered"]


def test_health_puts_a_sinking_target_down_to_the_air(tmp_path):
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 3.5)
    before = health.night_report(out, "deepskyproc", "stack")
    assert set(_kinds(before)) & {"focus_drift", "soft", "haze", "cloud", "fewer_stars"}      # what it was taken for
    rep = health.night_report(out, "deepskyproc", "stack", track=_track(M57))
    assert _kinds(rep) == ["height"], rep["findings"]
    f = rep["findings"][0]
    assert "as wide" in f["message"] and "dimmer" in f["message"] and "sank from 43°" in f["message"]
    assert "the focus or cloud" in f["message"]
    assert not rep["focus"][0].get("refocus_every_min") and "thicker air explains" in rep["focus"][0]["advice"]


def test_health_still_finds_cloud_and_a_drifting_focus(tmp_path):
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 2.0, cloud=(40, 52), focus=0.5)
    rep = health.night_report(out, "deepskyproc", "stack", track=_track(M57))
    k = _kinds(rep)
    assert {"focus_drift"} <= set(k) and set(k) & {"haze", "cloud", "fewer_stars"}, rep["findings"]
    assert "more than the target's height explains" in next(f for f in rep["findings"] if f["kind"] == "focus_drift")["message"]


def test_a_short_lens_gets_no_excuse_from_the_air(tmp_path):
    """At 15 arcsec per pixel the seeing is a small part of a star: stars that grow are the focus."""
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 3.5, seeing=0.0, loss=0.0, focus=0.6, scale=15.0)
    rep = health.night_report(out, "deepskyproc", "stack", track=_track(M57))
    assert "focus_drift" in _kinds(rep) and "height" not in _kinds(rep), rep["findings"]


def test_a_rising_target_is_no_cooling_telescope(tmp_path):
    out = _night(tmp_path, M42, "2026-01-10", "17:45", 5.0, seeing=4.0)
    assert "cooling" in _kinds(health.night_report(out, "deepskyproc", "stack"))
    rep = health.night_report(out, "deepskyproc", "stack", track=_track(M42))
    assert _kinds(rep) == ["height"] and "rose from" in rep["findings"][0]["message"], rep["findings"]


def test_a_target_that_keeps_its_height_changes_nothing(tmp_path):
    out = _night(tmp_path, M57, "2026-07-10", "22:30", 1.5, focus=0.6)
    a = health.night_report(out, "deepskyproc", "stack")
    b = health.night_report(out, "deepskyproc", "stack", track=_track(M57))
    b.pop("height_note")
    assert a == b


def test_missing_site_or_place_is_said_once(tmp_path):
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 3.5)
    for track, words in ((Track(*M57), "no observing site is saved"), (Track(None, None, LAT, LON), "isn't known")):
        rep = health.night_report(out, "deepskyproc", "stack", track=track)
        assert "height" not in _kinds(rep) and words in rep["height_note"] and words in health.markdown(rep)
        items = [a for a in advisor.night_report(out, "deepskyproc", track=track)["advice"] if a["topic"] == "target height"]
        assert len(items) == 1 and items[0]["level"] == advisor.INFO and words in items[0]["message"]


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(text)


def test_no_height_goes_into_the_log(tmp_path):
    """The log goes into bug reports, and a height, a time and a target together tell where the site is."""
    out, log, tr = _night(tmp_path, M57, "2026-11-20", "19:00", 3.5), _Log(), _track(M57, site_name="My garden")
    health.night(out, "deepskyproc", "stack", log, "M 57", track=tr)
    advisor.night(out, "deepskyproc", log, "M 57", track=tr)
    text = "\n".join(log.lines)
    assert "target was lowest" in text and "target height: the target was low" in text
    assert "°" not in text.replace("°C", "") and "times as much air" not in text and "My garden" not in text, text
    written = (out / advisor.FILE_MD).read_text(encoding="utf-8")
    assert "sank from 43° to" in written and "My garden" in written


def test_every_number_that_tells_a_height_has_a_key_bug_reports_leave_out():
    h = _track(M57).session([_t("2026-11-20", "19:00")])
    assert h and all(re.search(r"(^|_)(altitude|airmass)(_|$)", k) for k in h)


# ---------------------------------------------------------------------------- a run folder's site, place and clock
def test_the_place_comes_from_the_solve_then_the_name(tmp_path):
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 1.0)
    assert targetheight.of_run(out, "My favourite field", SITE).missing == targetheight.NO_POSITION
    tr = targetheight.of_run(out, "M57 - Ring Nebula", SITE)
    assert (tr.ra, tr.dec) == (pytest.approx(283.396, abs=0.01), pytest.approx(33.03, abs=0.01)) and not tr.missing
    rp = out / "stacks" / GROUP / "report.json"
    rp.write_text(json.dumps({**json.loads(rp.read_text(encoding="utf-8")),
                              "sky": {"centre_ra_deg": 100.0, "centre_dec_deg": 5.0}}), encoding="utf-8")
    assert targetheight.of_run(out, "My favourite field", SITE).ra == 100.0
    assert not targetheight.of_run(out, "M57", SITE).moves
    (out / "locate.json").write_text(json.dumps({"sky": {"ra_deg": 200.0, "dec_deg": 7.0}}), encoding="utf-8")
    tr = targetheight.of_run(out, "C2020 F3", SITE)                                    # a comet's, from JPL Horizons
    assert tr.ra == 200.0 and tr.moves


def test_the_shared_site_file_and_its_name(tmp_path, monkeypatch):
    p = tmp_path / "astro_site.json"
    monkeypatch.setattr(site_file, "default_path", lambda: p)
    out = tmp_path / "run"
    out.mkdir()
    _night(out, M57, "2026-11-20", "19:00", 1.0)
    assert targetheight.of_run(out, "M57").missing == targetheight.NO_SITE
    site_file.save_all([SITE], None, p)
    tr = targetheight.of_run(out, "M57")
    assert tr.lat == pytest.approx(LAT) and tr.site_name == ""                     # one site: nothing to tell apart
    site_file.save_all([SITE, {**SITE, "name": "Elsewhere", "latitude": 40.7, "longitude": -74.0}], None, p)
    assert targetheight.of_run(out, "M57").site_name == SITE["name"]


def test_history_reads_a_fixed_zone(tmp_path, new_york_computer):
    """#1352: a site's zone written as UTC+0 was taken for the computer's."""
    assert os.environ["TZ"] == "America/New_York"
    out = _night(tmp_path, M42, "2026-01-10", "20:00", 0.1)
    for zone in ("UTC", "UTC+0", "Europe/London"):
        r = history.night_rows(out, "deepskyproc", "1.0.0", "M42", "2026-01-10", {**SITE, "timezone": zone})[0]
        assert r["altitude_deg"] == pytest.approx(26.5, abs=0.5), zone


def test_history_reads_fits_times_as_utc(tmp_path):
    """#1353: DATE-OBS is UTC, whatever the site's zone; DATE-LOC is the site's own time."""
    out = _night(tmp_path, M42, "2026-01-10", "20:00", 0.1, suffix=".fits")
    first = tmp_path / "IMG_0000.fits"
    text = (out / "manifest.csv").read_text(encoding="utf-8").replace("C:/n/IMG_0000.fits", first.as_posix())
    (out / "manifest.csv").write_text(text, encoding="utf-8")
    site = {**SITE, "timezone": "UTC-5"}
    for key, want in (("DATE-OBS", 26.5), ("DATE-LOC", _track(M42).altitude(_t("2026-01-11", "01:03")))):
        cards = ["SIMPLE  =                    T", "BITPIX  =                    8", "NAXIS   =                    2",
                 "NAXIS1  =                    4", "NAXIS2  =                    4", f"{key:8}= '2026-01-10T20:00:00'", "END"]
        first.write_bytes("".join(c.ljust(80) for c in cards).ljust(2880).encode() + bytes(2880))
        r = history.night_rows(out, "deepskyproc", "1.0.0", "M42", "2026-01-10", site)[0]
        assert r["altitude_deg"] == pytest.approx(want, abs=0.5), key


def test_session_json_keeps_the_heights(tmp_path):
    from types import SimpleNamespace

    from astrocore.sessions import write_session_info
    out = _night(tmp_path, M57, "2026-11-20", "19:00", 3.5)
    s = SimpleNamespace(out=out, as_dict=lambda: {"name": "x"})
    write_session_info(s, "deepskyproc", "1.0.0", target_altitude=advisor.session_heights(out, _track(M57)))
    write_session_info(s, "deepskyproc", "1.0.0", stages=["stack"])                   # a later write keeps them
    kept = json.loads((out / "session.json").read_text(encoding="utf-8"))["target_altitude"][GROUP]
    assert kept["altitude_start_deg"] == pytest.approx(42.8, abs=0.1) and kept["airmass_end"] == pytest.approx(4.5, abs=0.1)

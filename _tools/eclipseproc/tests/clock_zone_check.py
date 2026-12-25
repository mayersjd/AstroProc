"""The time zone of the labels (eclipseproc.clockzone), also half an hour off the whole hour (#1218).

  * a camera clock that is right within a minute, at places in zones of every kind: the zone is the place's own on that
    day, summer time included, and so are the times on the contact pictures and in the session health report;
  * a clock 10 min 41 s fast in a whole-hour zone, or 8 minutes off in a half-hour one: the same zone, and that error;
  * beside a half-hour zone, a clock in a whole-hour one keeps it;
  * general.timezone, a name or an offset, decides the labels, also when the camera is on another zone's time; the
    camera's own zone, and so its error, stays the camera's (winter time, or the time at home);
  * composite.camera_utc_offset_hours decides the camera's zone;
  * without the time zone table, or with a zone the computer doesn't know, the whole hour is taken as before.

Run from the eclipseproc folder:  python tests/clock_zone_check.py
"""
from __future__ import annotations

import datetime as dt
import io
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared site file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import sunmoon as ephem  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from eclipseproc import clockzone, composite, render, timelapse  # noqa: E402
from eclipseproc.composite import contact_clock  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

UTC = dt.timezone.utc
# cities, and the zones their clocks keep
PLACES = {"Darwin": (-12.46, 130.84, "Australia/Darwin"), "Alice Springs": (-23.70, 133.88, "Australia/Darwin"),
          "Adelaide": (-34.93, 138.60, "Australia/Adelaide"), "Mumbai": (19.08, 72.88, "Asia/Kolkata"),
          "Kathmandu": (27.72, 85.32, "Asia/Kathmandu"), "St. John's": (47.56, -52.71, "America/St_Johns"),
          "Tehran": (35.69, 51.39, "Asia/Tehran"), "Sydney": (-33.87, 151.21, "Australia/Sydney"),
          "Perth": (-31.95, 115.86, "Australia/Perth"), "Dhaka": (23.81, 90.41, "Asia/Dhaka"),
          "Karachi": (24.86, 67.01, "Asia/Karachi"), "Dallas": (32.78, -96.80, "America/Chicago"),
          "Greenwich": (51.48, 0.0, "Europe/London"), "New York City": (40.71, -74.01, "America/New_York"),
          "Halifax": (44.65, -63.57, "America/Halifax")}


def hours(lat, lon, t, offset_h, gen=None, stated=None, zone=clockzone.label_zone_hours) -> float:
    return zone(dt.timedelta(hours=offset_h), t, {"lat": lat, "lon": lon, "h": 0.0}, gen or {},
                {"camera_utc_offset_hours": stated})


def check_places() -> None:
    for name, (lat, lon, zone) in PLACES.items():
        for month in (1, 7):
            t = dt.datetime(2028, month, 15, 3, tzinfo=UTC)
            true = t.astimezone(ZoneInfo(zone)).utcoffset().total_seconds() / 3600
            whole = true % 1 == 0
            for off_s in (0, 50, -50) + ((641, -641) if whole else ()):
                got = hours(lat, lon, t, true + off_s / 3600)
                assert got == true, (name, month, off_s, got, true)
            assert isinstance(hours(lat, lon, t, true), int) == whole
        print(f"{name}: {clockzone.zone_text(true)} in July")
    t = dt.datetime(2028, 7, 22, 3, tzinfo=UTC)
    for off_min in (8, -8):
        assert hours(-23.70, 133.88, t, 9.5 + off_min / 60) == 9.5, off_min


def check_settings() -> None:
    t, darwin = dt.datetime(2028, 7, 22, 3, tzinfo=UTC), PLACES["Darwin"][:2]
    # the camera still on the time of Sydney (UTC+10): labels in the place's own time when it is set, else the camera's
    assert hours(*darwin, t, 10.0) == 10 and hours(*darwin, t, 10.0, {"timezone": "Australia/Darwin"}) == 9.5
    assert hours(*darwin, t, 10.0, {"timezone": "UTC+9:30"}) == 9.5
    assert hours(*darwin, t, 9.8, {}, 9.5) == 9.5 and hours(*darwin, t, 10.2, {}, 9.95) == 10
    for name in (None, "", "local", "Not/AZone"):
        assert hours(*darwin, t, 9.51, {"timezone": name}) == 9.5, name
    assert clockzone.label_zone_hours(dt.timedelta(hours=-5.1), t, None, {}, {}) == -5
    # what the camera's clock is set to, with the site's zone known
    camera = lambda place, off_h, name: hours(*PLACES[place][:2], t, off_h, {"timezone": name}, zone=clockzone.camera_zone_hours)  # noqa: E731
    for place, off_h, name, want in (("Darwin", 9.51, "Australia/Darwin", 9.5), ("Darwin", 10.02, "Australia/Darwin", 10),
                                     ("Darwin", 8.5, "Australia/Darwin", 8.5), ("Dallas", -5.987, "America/Chicago", -6),
                                     ("Dallas", -4.8, "America/Chicago", -5), ("Kathmandu", 5.76, "Asia/Kathmandu", 5.75)):
        assert camera(place, off_h, name) == want, (place, off_h, camera(place, off_h, name))
    for name, want in (("Australia/Darwin", 12.5), ("UTC+9:30", 12.5), (None, 13)):
        assert composite.local_time(t, {"timezone": name}, 10) == dt.datetime(2028, 7, 22) + dt.timedelta(hours=want), name
    keep, clockzone._zone_places = clockzone._zone_places, tuple
    try:
        assert hours(*darwin, t, 9.6) == 10 and hours(32.78, -96.80, t, -4.8) == -5
    finally:
        clockzone._zone_places = keep
    assert [clockzone.zone_text(h) for h in (-4, 9.5, -3.5, 5.75, 0)] == ["UTC-4", "UTC+9:30", "UTC-3:30", "UTC+5:45", "UTC+0"]


def check_labels() -> None:
    """The total eclipse of 2028-07-22 in the north of Australia, the camera on local time and 20 s slow: a contact
    picture, and the clock that the composite hands to the videos."""
    lat, lon, zone = -19.65, 134.19, ZoneInfo("Australia/Darwin")                    # Tennant Creek
    con = ephem.contacts(dt.datetime(2028, 7, 22, tzinfo=UTC), lat, lon, 200.0, hours=8)
    assert con["C2"], "not on the path of totality"
    cam = lambda t: (t.astimezone(zone) - dt.timedelta(seconds=20)).replace(tzinfo=None).isoformat()     # noqa: E731
    rows = [{"cls": "totality", "timestamp": cam(con["C2"] + (con["C3"] - con["C2"]) * f)} for f in np.linspace(0.05, 0.95, 9)]
    clock = contact_clock(rows, load_config(overrides={"general": {"site_lat": lat, "site_lon": lon, "site_height_m": 200.0}}))
    shown, want = render._tile_time({"timestamp": cam(con["C2"])}, clock), con["C2"].astimezone(zone).strftime("%H:%M:%S")
    print(f"second contact at {want} in central Australia: a picture says {shown}, the clock {clock.total_seconds():+.0f} s")
    sec = lambda s: sum(int(v) * k for v, k in zip(s.split(":"), (3600, 60, 1), strict=True))           # noqa: E731
    assert abs(sec(shown) - sec(want)) <= 1 and abs(clock.total_seconds() + 20) <= 1, (shown, want, clock)
    site = {"lat": lat, "lon": lon, "h": 200.0}
    phases = []
    for f in np.linspace(0.1, 0.9, 9):                        # the partial phase before totality, its Moons measured
        t = con["C1"] + (con["C2"] - con["C1"]) * f
        c = ephem.circumstances(t, lat, lon, 200.0)
        phases.append({"cam_time": dt.datetime.fromisoformat(cam(t)), "sep_rs": c["sep_deg"] / c["sd_sun_deg"],
                       "fit": {"sun": {}, "moon": None}, "moon_vec": None})
    log = io.StringIO()
    settings = load_config()
    with tempfile.TemporaryDirectory() as td:
        _cam, found, _mode, _offset = composite._clock_and_angle(
            "", 240.0, settings["composite"], "total", settings["general"], dt.timedelta(hours=9.5, seconds=-20), phases,
            Reporter("t", stream_human=log), Path(td), site)
    print(f"the composite's clock: {found['assumed_zone_hours']} h and {found['camera_clock_error_s']} s")
    assert found["assumed_zone_hours"] == found["label_zone_hours"] == 9.5 and abs(found["camera_clock_error_s"] + 20) < 3, found
    assert "(UTC+9:30 zone assumed)" in log.getvalue(), log.getvalue()
    assert timelapse._site_and_clock({"site": site, "clock": found}, None)[2] == 9.5
    assert timelapse._site_and_clock({"site": site, "clock": {**found, "assumed_zone_hours": 10}}, None)[2] == 9.5
    earlier = {k: v for k, v in found.items() if k != "label_zone_hours"}                       # an earlier run's report
    assert timelapse._site_and_clock({"site": site, "clock": earlier}, None)[2] == 9.5


def main() -> int:
    check_places()
    check_settings()
    check_labels()
    print("clock zone check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

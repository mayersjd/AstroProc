"""The Moon's track in the HDR alignment: its speed from the ephemeris, and what that does for frames
placed far in time from the trusted ones. Fast (a second or two).

Run from the tool's folder:  python tests/align_track_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import align, hdr  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402


def check_track_speed() -> None:
    """Trusted frames over 20 s with 0.3 px of noise in the Moon's position: 100 s away the fitted track
    is off by 1.5 px; with the true speed (the direction still fitted) by under half of that."""
    rng = np.random.default_rng(3)
    v = np.array([0.36, -0.07])                          # px/s
    ts = np.linspace(-10, 10, 30)
    px = 500 + v[0] * ts + rng.normal(0, 0.3, ts.size)
    py = 300 + v[1] * ts + rng.normal(0, 0.3, ts.size)
    far = np.array([-100.0, 100.0])
    truth = np.stack([500 + v[0] * far, 300 + v[1] * far], -1)
    errs = {}
    for name, speed in (("fitted", None), ("ephemeris", float(np.hypot(*v)))):
        cx, cy, _, _ = align._track(ts, px, py, speed)
        pred = np.stack([cx[0] + cx[1] * far, cy[0] + cy[1] * far], -1)
        errs[name] = float(np.max(np.hypot(*(pred - truth).T)))
    print(f"track 100 s from the trusted frames: off by {errs['fitted']:.2f} px fitted, "
          f"{errs['ephemeris']:.2f} px with the ephemeris speed")
    assert errs["ephemeris"] < 0.75 and errs["ephemeris"] < 0.5 * errs["fitted"], errs


def check_speed_from_ephemeris() -> None:
    """The total eclipse of 2024-04-08 seen from Dallas: the Moon moves about half an arcsecond per
    second against the Sun. Without a site, or with "fit", there is no speed; a number is lunar radii
    per second."""
    import datetime as dt

    from astrocore import sunmoon as ephem
    st = load_config(overrides={"general": {"site_lat": 32.7767, "site_lon": -96.7970, "site_height_m": 140}})
    summary = {"time_span": {"first": "2024-04-08T17:00:00"}}
    px = hdr.moon_speed_px("auto", 1000.0, summary, st)
    sd = ephem.apparent_radius_deg("moon", dt.datetime(2024, 4, 8, 18, 42, tzinfo=dt.timezone.utc),
                                   {"lat": 32.7767, "lon": -96.7970, "h": 140})[0] * 3600
    arcsec_s = px / 1000.0 * sd
    print(f"Moon against the Sun from Dallas: {arcsec_s:.3f} arcsec/s")
    assert 0.35 < arcsec_s < 0.6, arcsec_s
    assert hdr.moon_speed_px("auto", 1000.0, summary, load_config()) is None     # no site
    assert hdr.moon_speed_px("fit", 1000.0, summary, st) is None
    assert abs(hdr.moon_speed_px(0.0005, 1000.0, summary, st) - 0.5) < 1e-9


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"align track checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

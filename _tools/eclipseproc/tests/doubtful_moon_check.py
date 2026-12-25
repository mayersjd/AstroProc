"""A phase whose Moon fit is wrong or missing (#1066): composite._clock_and_angle and _phase_image.

Drawn from the ephemeris at Dallas, 2024-04-08: ten faint phases (noise a fifth of the Sun's brightness, as in
underexposed frames), the camera 37 deg round and drifting, seen straight and mirrored. Two phases are given a
wrong Moon and one has none.

  - with the site, their Moon is placed from the ephemeris within 1 % of the Sun's radius, and is drawn black;
  - with no site, the dark side is drawn without the noise, and the lit side stays;
  - a bright, clean phase with no known Moon is drawn exactly as before.

Run from the repository root:  python tests/doubtful_moon_check.py
"""
from __future__ import annotations

import datetime as dt
import io
import math
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import sunmoon as ephem  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from eclipseproc import composite as C  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

SITE = {"lat": 32.7767, "lon": -96.7970, "h": 131.0}
R, HALF, NOISE = 120.0, 135, 0.2
CON = ephem.contacts(dt.datetime(2024, 4, 8, 17, 0, tzinfo=dt.timezone.utc), SITE["lat"], SITE["lon"], SITE["h"],
                     hours=6)
OFFSET = dt.timedelta(hours=-5, seconds=30)             # camera reading - UTC
yy, xx = np.mgrid[0:2 * HALF, 0:2 * HALF].astype(np.float32)


def truth(t, mirrored):
    """The Moon in the picture at the time t (px): worked out here, not with the tool's own function."""
    c = ephem.circumstances(t, SITE["lat"], SITE["lon"], SITE["h"])
    sep, pa = c["sep_deg"] / c["sd_sun_deg"] * R, math.radians(c["pa_deg"])
    psi = math.radians(37 + 0.8 * (t - CON["C1"]).total_seconds() / 3600)
    east = 1 if mirrored else -1
    v = np.array([[math.cos(psi), -math.sin(psi)], [math.sin(psi), math.cos(psi)]]) @ \
        [east * math.sin(pa) * sep, math.cos(pa) * sep]
    return HALF + v[0], HALF - v[1], R * c["sd_moon_deg"] / c["sd_sun_deg"], c


def phase(i, t, mirrored, noise):
    mx, my, rm, _c = truth(t, mirrored)
    ds = np.hypot(xx - HALF, yy - HALF)
    disc = np.where(ds < R, 1 - 0.6 * (1 - np.sqrt(np.clip(1 - (ds / R) ** 2, 0, 1))), 0).astype(np.float32)
    disc[np.hypot(xx - mx, yy - my) < rm] = 0
    img = cv2.GaussianBlur(disc, (0, 0), 1.0) * 7000
    img = np.repeat(img[..., None], 3, -1) + np.random.default_rng(i).normal(0, noise * 7000 * math.sqrt(3),
                                                                            (*disc.shape, 3))
    p = {"idx": i, "cam_time": t.replace(tzinfo=None) + OFFSET, "frames": [f"{i}.CR2"], "stack": img.astype(np.float32),
         "fit": {"ok": True, "sun": {"cx": float(HALF), "cy": float(HALF), "r": R},
                 "moon": {"cx": mx, "cy": my, "r": rm}, "lit_snr": 5.0}, "true": (mx, my, rm)}
    return p


def fitted(p, moon):
    p["fit"]["moon"] = moon
    v = (moon["cx"] - HALF, moon["cy"] - HALF) if moon else None
    p["moon_vec"], p["sep_rs"] = v, math.hypot(*v) / R if v else None
    return p


def phases(mirrored, noise=NOISE):
    times = [CON["C1"] + (CON["C2"] - CON["C1"]) * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)] + \
            [CON["C3"] + (CON["C4"] - CON["C3"]) * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)]
    out = []
    for i, t in enumerate(times):
        p = phase(i, t, mirrored, noise)
        m = p["fit"]["moon"]
        if i in (2, 5):
            m = {**m, "cx": m["cx"] + 0.25 * R, "cy": m["cy"] - 0.2 * R}     # a wrong fit
        out.append(fitted(p, None if i == 7 else m))
    return out


def dark_side(p, img, edge=6):
    """The mean and the brightest percent of the picture where the Moon covers the Sun."""
    mx, my, rm = p["true"]
    sel = (np.hypot(xx - mx, yy - my) < rm - edge) & (np.hypot(xx - HALF, yy - HALF) < R - edge)
    v = img.max(axis=-1)[sel]
    return float(v.mean()), float(np.percentile(v, 99))


def main() -> int:
    cs = load_config()["composite"]
    with tempfile.TemporaryDirectory() as td:
        for mirrored in (False, True):
            ps, log = phases(mirrored), io.StringIO()
            cam, _clock, _mode, _off = C._clock_and_angle("from the totality frames", 240.0, cs, "total", {}, OFFSET, ps,
                                                          Reporter("t", stream_human=log), Path(td), SITE)
            assert cam["mirrored"] == mirrored, cam
            assert [p["moon_from"] for p in ps] == ["ephemeris" if i in (2, 5, 7) else "fit" for i in range(10)], \
                [p["moon_from"] for p in ps]
            for i in (2, 5, 7):
                m, (mx, my, rm) = ps[i]["fit"]["moon"], ps[i]["true"]
                off = math.hypot(m["cx"] - mx, m["cy"] - my) / R
                mean, top = dark_side(ps[i], C._phase_image(ps[i]["stack"], ps[i]["fit"], "white"))
                print(f"mirrored {mirrored}, phase {i + 1}: the Moon {off:.4f} Sun radii off; dark side {mean:.4f}, {top:.4f}")
                assert off < 0.01 and abs(m["r"] - rm) < 0.01 * R, (off, m, rm)
                assert top == 0, "the Moon isn't black"
            assert "3 phase(s) whose Moon could not be measured well: placed from the ephemeris" in log.getvalue()
        # no site: as photographed, without the dark side's noise
        ps, log = phases(False), io.StringIO()
        C._clock_and_angle("", 240.0, cs, "total", {}, None, ps, Reporter("t", stream_human=log), Path(td), None)
        p = ps[7]
        assert p["fit"]["moon"] is None and p["moon_from"] is None
        img = C._phase_image(p["stack"], p["fit"], "white")
        plain = {**p["fit"], "moon": {"cx": -9e3, "cy": -9e3, "r": 1.0}}       # what the stretch alone shows
        before = dark_side(p, C._phase_image(p["stack"], plain, "white"))
        after = dark_side(p, img)
        mx, my, rm = p["true"]
        lit = (np.hypot(xx - mx, yy - my) > rm + 6) & (np.hypot(xx - HALF, yy - HALF) < 0.95 * R)
        kept = float(img.max(-1)[lit].mean() / C._phase_image(p["stack"], plain, "white").max(-1)[lit].mean())
        print(f"no site: dark side {before[0]:.3f} -> {after[0]:.4f}; lit side kept {kept:.3f}")
        assert before[0] > 0.1 and after[0] < 0.01, (before, after)
        assert kept > 0.97, kept
        # a clean phase: the stretch alone, to the last digit
        p = fitted(phase(1, CON["C1"] + (CON["C2"] - CON["C1"]) * 0.5, False, 0.002), None)
        assert np.array_equal(C._phase_image(p["stack"], p["fit"], "white"), C._phase_image(p["stack"], plain, "white"))
    print("doubtful Moon check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

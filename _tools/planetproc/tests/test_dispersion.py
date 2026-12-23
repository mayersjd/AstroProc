"""Atmospheric dispersion and the setup's ADC (dispersion.py, #316). `python tests/test_dispersion.py`."""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, dispersion, identify, pipeline, post  # noqa: E402


def test_the_refractive_index_of_air():
    # Edlén's standard air (15 C, 760 torr): n - 1 = 2.7652e-4 at the helium-neon line, 2.7896e-4 at 500 nm
    assert abs(dispersion.refractivity(0.63299, 760, 15) - 2.7652e-4) < 2e-8
    assert abs(dispersion.refractivity(0.5, 760, 15) - 2.7896e-4) < 2e-8
    # the mean refraction at 45 deg altitude: about a minute of arc
    assert 57 < dispersion.refractivity(0.55) * dispersion.ARCSEC < 60


def test_the_separation_grows_towards_the_horizon_and_falls_with_height():
    seps = [dispersion.separation_arcsec(a) for a in (90, 60, 45, 30, 20, 10)]
    assert seps[0] < 1e-9 and all(b > a for a, b in zip(seps[:-1], seps[1:], strict=True))
    assert 0.9 < seps[3] < 1.3                       # blue to red at 30 deg: about an arcsecond
    assert abs(seps[2] / seps[3] - math.tan(math.radians(45)) / math.tan(math.radians(60))) < 1e-9
    assert dispersion.separation_arcsec(30, 2000) < seps[3]


def test_the_planets_altitude_from_the_site():
    site = {"latitude": 40.0, "longitude": -75.0, "elevation_m": 120.0}
    t = dt.datetime(2026, 12, 1, 3, 0, tzinfo=dt.timezone.utc)
    alt, elev = dispersion.altitude("Jupiter", "2026-12-01T02:59:00Z", 120, site)
    s = identify.sky("Jupiter", t)
    assert abs(alt - identify.altitude(s["ra"], s["dec"], t, 40.0, -75.0)) < 1e-6 and elev == 120.0
    assert dispersion.altitude("Jupiter", None, 0, site) is None
    assert dispersion.altitude("Unknown", "2026-12-01T03:00:00Z", 0, site) is None


def test_what_the_setup_says_about_the_measured_separation():
    far = {"R": [-2.0, 1.0], "B": [2.0, -1.0]}            # 4.5 px apart
    near = {"R": [-0.2, 0.0], "B": [0.2, 0.0]}
    opt = {"adc": True, "altitude_deg": 30.0, "elevation_m": 0.0, "arcsec_px": 0.25}
    rec, warn, smear = dispersion.assess(far, 2.0, opt)
    assert warn and "ADC" in warn and rec["measured_arcsec"] > 1.0 and smear is None
    assert dispersion.assess(near, 2.0, opt)[1] is None
    assert dispersion.assess(dict(far, B_from="centroid"), 2.0, opt)[1] is None   # not a measurement to trust
    # without an ADC: no warning, and the smear's length from the altitude, its direction measured
    rec, warn, smear = dispersion.assess(near, 2.0, dict(opt, adc=False))
    want = dispersion.separation_arcsec(30.0) / 0.25 * 2.0
    assert warn is None and rec["smear_from"] == "altitude"
    assert abs(math.hypot(*smear) - want) < 1e-9 and smear[0] > 0 and abs(smear[1]) < 1e-9
    assert dispersion.assess(dict(near, R_from="centroid"), 2.0, dict(opt, adc=False))[2] is None
    # no setup and no altitude: nothing to say
    assert dispersion.assess(far, 2.0, {"adc": None, "altitude_deg": None}) == (None, None, None)


def _disc(shift_px):
    """A belted colour disc whose red and blue land `shift_px` either side of green, along x."""
    h, w, r = 220, 220, 60
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out = []
    for dx in (shift_px, 0.0, -shift_px):                 # B, G, R
        rr = np.hypot(xx - w / 2 - dx, yy - h / 2)
        d = np.where(rr < r, 0.6 * np.sqrt(np.clip(1 - (rr / r) ** 2, 0, 1)) ** 0.4, 0).astype(np.float32)
        d *= 1 + 0.2 * np.sin((yy - h / 2) / r * 11 + (xx - w / 2 - dx) / r * 3) * (rr < r)
        out.append(cv2.GaussianBlur(d, (0, 0), 1.2) + 0.02)
    return np.dstack(out)


def test_the_finish_reports_an_adc_that_left_the_colours_apart():
    cfg = config.load_config(None, None)
    prof = config.planet_profile(cfg, "Jupiter")
    opt = {"aperture_mm": 200, "arcsec_px": 0.2, "adc": True, "altitude_deg": 35.0, "elevation_m": 0.0}
    _, rep = post.process(_disc(3.0), None, prof, cfg, 1.0, lambda *a: None, planet="Jupiter", optics=opt)
    assert "warning" in rep["dispersion"], rep.get("dispersion")
    _, rep = post.process(_disc(0.2), None, prof, cfg, 1.0, lambda *a: None, planet="Jupiter", optics=opt)
    assert "warning" not in rep["dispersion"], rep["dispersion"]
    _, rep = post.process(_disc(3.0), None, prof, cfg, 1.0, lambda *a: None, planet="Jupiter",
                          optics=dict(opt, adc=False))
    assert "warning" not in rep["dispersion"] and rep["dispersion"]["measured_px"] > 5


def test_without_an_adc_the_faithful_finish_undoes_the_smear_the_altitude_gives():
    cfg = config.load_config(None, None)
    cfg["post"]["style"] = "faithful"
    prof = config.planet_profile(cfg, "Jupiter")
    rng = np.random.default_rng(1)
    img = _disc(1.0) + rng.normal(0, 0.003, (220, 220, 3)).astype(np.float32)
    noise = rng.normal(0, 0.003, img.shape).astype(np.float32)
    opt = {"aperture_mm": 200, "arcsec_px": 0.2, "adc": False, "altitude_deg": 25.0}
    _, rep = post.process(img, noise, prof, cfg, 1.0, lambda *a: None, planet="Jupiter", optics=opt)
    want = dispersion.separation_arcsec(25.0) / 0.2
    assert rep["dispersion"]["smear_from"] == "altitude"
    assert abs(rep["faithful"]["channels"]["B"]["smear_px"] - 0.93 * want) < 0.01
    # with no altitude, the measured separation (2 px here) as before
    _, rep = post.process(img, noise, prof, cfg, 1.0, lambda *a: None, planet="Jupiter",
                          optics={"aperture_mm": 200, "arcsec_px": 0.2})
    assert "dispersion" not in rep and abs(rep["faithful"]["channels"]["B"]["smear_px"] - 0.93 * 2.0) < 0.1


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("PASSED")


def test_a_time_with_the_planet_below_the_horizon_is_said_and_not_used(monkeypatch):
    """A wrong capture time (a file's copying date) or site: a warning, and no altitude to go wrong with (#983)."""
    monkeypatch.setattr(dispersion, "altitude", lambda *a, **k: (-18.0, 0.0))
    o = pipeline.optics_of(None, "2026-01-10", "Jupiter", "2026-01-10T13:00:00Z", 4.0)
    assert o["altitude_deg"] is None and o["elevation_m"] is None and o["below_horizon_deg"] == -18.0
    result, said = {"start_utc": "2026-01-10T13:00:00Z"}, []
    pipeline._horizon_warning(result, o, "Jupiter", type("P", (), {"log": staticmethod(said.append)}))
    assert "18 degrees below the horizon" in result["warnings"][0] and said
    monkeypatch.setattr(dispersion, "altitude", lambda *a, **k: (35.0, 0.0))
    o = pipeline.optics_of(None, "2026-01-10", "Jupiter", "2026-01-10T03:00:00Z", 4.0)
    assert o["altitude_deg"] == 35.0 and o["below_horizon_deg"] is None
    result = {}
    pipeline._horizon_warning(result, o, "Jupiter", None)
    assert result == {}

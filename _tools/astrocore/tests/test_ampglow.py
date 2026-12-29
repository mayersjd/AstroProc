"""Amp glow kept apart when a dark is scaled (#1312), on drawn darks whose glow grows otherwise than their dark current."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import ampglow, calibrate, defaults  # noqa: E402
from astrocore.calibrate import Calibrator  # noqa: E402

H, W, BIAS = 800, 1200, 500.0
META = {"cfa": np.array([[0, 1], [1, 2]]), "black": [BIAS] * 4}
RATE = 0.05                                              # dark current per second


def glow_at(t):
    """Brighter in the lower right corner, and it levels off: 60 at 60 s, 100 at 300 s."""
    yy, xx = np.mgrid[0:H, 0:W]
    return (60 * (t / 60) ** 0.317 if t else 0.0) * np.exp(-((xx - W) ** 2 + (yy - H) ** 2) / (2 * 160.0 ** 2))


def warm():
    r = np.random.default_rng(1)
    return np.where(r.random((H, W)) < 0.03, r.exponential(20.0, (H, W)), 0.0)


def dark(t, seed, glow=True, noise=1.0, k=1.0):
    r = np.random.default_rng(seed)
    return (k * RATE * t * (1 + warm()) + (glow_at(t) if glow else 0) + r.normal(0, noise, (H, W))).astype(np.float32)


def test_the_glow_is_found_and_a_sensor_without_one_has_none():
    g = ampglow.find(dark(300, 2))
    assert g["peak"] == pytest.approx(100, rel=0.1) and 0.02 < g["share"] < 0.4
    assert np.abs(ampglow.picture(g, (H, W)) - glow_at(300)).max() < 5
    assert ampglow.find(dark(300, 3, glow=False)) is None
    # dark current that is uneven over the whole frame is not amp glow
    tilt = np.linspace(0, 40, W)[None, :].repeat(H, 0)
    assert ampglow.find(dark(300, 4, glow=False) + tilt.astype(np.float32)) is None


def test_its_strength_in_another_dark_and_between_exposures():
    g = ampglow.find(dark(300, 2))
    share = ampglow.strength(g, dark(60, 5))
    assert share == pytest.approx(0.6, abs=0.03)
    assert ampglow.strength(g, dark(60, 6, glow=False)) == pytest.approx(0, abs=0.02)
    known = {300.0: 1.0, 60.0: share}
    assert ampglow.growth(known, 300) == 1 and ampglow.growth(known, 60) == share
    assert ampglow.growth(known, 180) == pytest.approx(0.8, abs=0.02) and ampglow.growth(known, 30) == pytest.approx(0.3, abs=0.02)
    assert ampglow.growth(known, 600) == pytest.approx(1.5, abs=0.05) and ampglow.growth({300.0: 1.0}, 150) == 0.5


def test_which_darks_can_say_how_it_grows():
    def s(t, n=10, **more):
        return {"kind": "dark", "camera": "Cam", "iso": 100, "exposure_s": t, "files": ["f"] * n, **more}
    sets = {"a": s(120), "b": s(60, 5), "c": s(60, 20), "d": s(30), "e": s(300), "f": s(600), "g": s(130), "h": s(20, iso=200)}
    assert ampglow.other_darks(sets, "a") == ["c", "e"]
    assert ampglow.other_darks({"a": s(120), "h": s(300, iso=200)}, "a") == []


class Rep:
    def __init__(self):
        self.said, self.warned = [], []

    def info(self, t):
        self.said.append(t)

    def warning(self, t):
        self.warned.append(t)

    def progress(self, *a, **k):
        pass


def planned(tmp_path, exposures, glow, scale):
    """The group's calibration entry for lights of `scale` x 300 s, with darks of these exposures at hand."""
    cal = tmp_path / "calibration"
    cal.mkdir()
    np.save(cal / "bias.npy", np.full((H, W), BIAS, np.float32))
    entries = {"bias": {"file": str(cal / "bias.npy")}}
    sets = {}
    for i, t in enumerate(exposures):
        np.save(cal / f"d{t}.npy", BIAS + dark(t, 10 + i, glow, noise=0.4))
        entries[f"d{t}"] = {"file": str(cal / f"d{t}.npy")}
        sets[f"d{t}"] = {"kind": "dark", "camera": "Cam", "iso": 100, "exposure_s": t, "files": ["f"] * 20}
    row = {"group": "g", "bias": "bias", "dark": "d300", "dark_scale": f"{scale:g}" if scale != 1 else ""}
    cs, rep = defaults.DEFAULTS["calibrate"], Rep()
    info = calibrate._group_masters(row, entries, cs)
    calibrate._group_glow(row, info, calibrate._find_glows([row], (sets, cs, cal, cal), 1, entries, rep), rep)
    (cal / "calibration.json").write_text(json.dumps({"groups": {"g": info}}), encoding="utf-8")
    return Calibrator(cal), info, rep


def left(cal, t, k=1.0, seed=50, glow=True):
    """What is left in the glowing corner of a light of t seconds, against the rest of the frame."""
    light = BIAS + 200 + dark(t, seed, glow, noise=3, k=k)
    out, _ = cal.apply(light, "g", META, cosmetic=False)
    return float(np.median(out[-96:, -96:]) - np.median(out[:400, :400]))


def test_the_corner_comes_out_even_when_the_dark_is_scaled(tmp_path):
    (tmp_path / "two").mkdir()
    (tmp_path / "one").mkdir()
    cal, info, rep = planned(tmp_path / "two", (300, 60), True, 0.4)
    assert info["glow"]["apart"] and set(info["glow"]["strength_at"]) == {"60", "300"} and not rep.warned
    assert abs(left(cal, 120)) < 6                       # straight lines between 60 and 300 s, where the truth is a curve
    cal, info, rep = planned(tmp_path / "one", (300,), True, 0.4)
    assert not info["glow"]["apart"] and "amp glow" in rep.warned[0]
    assert left(cal, 120) > 25                           # scaled whole, as without this


def test_a_warmer_light_takes_its_own_dark_current_but_not_more_glow(tmp_path):
    cal, info, _ = planned(tmp_path, (300, 60), True, 1)
    assert info["glow"]["scale"] == 1
    assert abs(left(cal, 300, k=2.0)) < 3 and cal.last_dark_k == pytest.approx(2.0, rel=0.05)


def test_nothing_changes_without_glow(tmp_path):
    cal, info, rep = planned(tmp_path, (300, 60), False, 0.4)
    assert "glow" not in info and not rep.said and not rep.warned
    assert not list((tmp_path / "calibration").glob("glow*"))
    assert abs(left(cal, 120, glow=False)) < 1

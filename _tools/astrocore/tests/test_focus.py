"""Focus and temperature trend (#233, astrocore.focus): synthetic nights with a known drift, the
session health report's section and chart, and reading the temperature from a file's metadata."""
from __future__ import annotations

import csv
import datetime as dt
from types import SimpleNamespace

import numpy as np

from astrocore import focus, health
from astrocore.frames import Frame, temperature_from_tags

T0 = dt.datetime(2026, 11, 20, 21, 0, 0)
FIELDS = ["path", "timestamp", "cls", "group", "stars", "fwhm_px", "elong", "sky", "exposure_s", "temperature_c"]


def _rows(n=120, every=120, px_per_c=0.0, c_per_hour=-1.0, temp=True, px_per_hour=None, noise=0.02, seed=3,
          bumps=()):
    """A night of n frames every `every` s; star size 3 px growing with the cooling, or `px_per_hour`."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        t = i * every
        c = 12.0 + c_per_hour * t / 3600
        fw = 3.0 + (px_per_hour * t / 3600 if px_per_hour is not None else px_per_c * (12.0 - c))
        fw *= 1 + noise * rng.standard_normal()
        if i in bumps:
            fw *= 2.5
        rows.append({"t": float(t), "fwhm": fw, "temp": round(c + 0.2 * rng.standard_normal(), 1) if temp else
                     float("nan"), "cls": "light"})
    return rows


def test_cooling_night_gives_an_interval_in_time_and_degrees():
    # 0.3 px per °C, 1 °C an hour: 0.3 px an hour; 10 % of 3 px = 0.3 px: about every 60 min, or 1 °C
    tr = focus.analyse(_rows(px_per_c=0.3), "g")
    assert tr and not tr["steady"]
    assert 0.25 < tr["px_per_hour"] < 0.35 and tr["r_time"] > 0.9
    assert -0.35 < tr["px_per_c"] < -0.25
    assert 45 <= tr["refocus_every_min"] <= 75, tr
    assert 0.7 <= tr["refocus_every_c"] <= 1.3, tr
    assert tr["temp_start"] > tr["temp_end"]
    assert "refocus about every" in tr["advice"] and "°C" in tr["advice"] and "cooled" in tr["advice"]


def test_steady_night_needs_one_focus():
    tr = focus.analyse(_rows(px_per_c=0.0), "g")
    assert tr["steady"] and "refocus_every_min" not in tr
    assert "one focus was enough" in tr["advice"]


def test_slow_growth_lasts_the_night():
    # 0.03 px an hour over 4 h = 0.12 px, under the 0.3 px allowance
    tr = focus.analyse(_rows(px_per_hour=0.03, noise=0.002), "g")
    assert tr["steady"] and "lasted the night" in tr["advice"], tr["advice"]


def test_no_temperature_and_outliers():
    rows = _rows(px_per_hour=0.6, temp=False, bumps={10, 50, 90})
    tr = focus.analyse(rows, "g")
    assert tr["left_out"] == 3 and not tr["temperature"]
    assert 20 <= tr["refocus_every_min"] <= 40, tr
    assert "refocus_every_c" not in tr and "no temperature" in tr["advice"]


def _stepped(at=0.8, up=1.25, n=60, every=45, px_per_hour=0.0, noise=0.03, seed=5):
    """A night whose stars grow by `up` at once after the part `at` of it."""
    rows = _rows(n=n, every=every, px_per_hour=px_per_hour, noise=noise, temp=False, seed=seed)
    for r in rows[int(at * n):]:
        r["fwhm"] *= up
    return rows


def test_a_jump_is_not_a_drift():
    for seed in range(5):
        rows = _stepped(seed=seed)
        tr = focus.analyse(rows, "g")
        assert tr["steady"] and "refocus_every_min" not in tr, tr["advice"]
        assert abs(tr["step"]["t"] - rows[48]["t"]) <= 90
        assert "at once from 3.0 to 3.7" in tr["advice"] or "at once from 3.0 to 3.8" in tr["advice"], tr["advice"]
        assert "36 minutes into" in tr["advice"] or "35 minutes into" in tr["advice"]


def test_a_drift_with_a_jump_keeps_its_rate():
    # 0.6 px an hour all night, and refocused (-1.2 px) half way
    rows = _rows(n=120, every=120, px_per_hour=0.6, temp=False)
    for r in rows[60:]:
        r["fwhm"] -= 1.2
    tr = focus.analyse(rows, "g")
    assert 0.5 < tr["px_per_hour"] < 0.7 and 20 <= tr["refocus_every_min"] <= 40
    assert "besides that, the stars shrank at once" in tr["advice"]


def test_a_drift_or_noise_has_no_jump():
    for seed in range(10):
        assert "step" not in focus.analyse(_rows(px_per_hour=0.6, seed=seed), "g")
        assert "step" not in focus.analyse(_rows(px_per_hour=0.0, noise=0.05, seed=seed), "g")


def _scattered(n, seed, scatter, px_per_hour=0.0, jump=0.0):
    """n frames at random times in an hour, their stars 8 px with scatter; half way they may jump."""
    rng = np.random.default_rng(seed)
    t = np.sort(rng.uniform(0, 3600, n))
    fw = 8 * np.exp(rng.normal(0, scatter, n)) + px_per_hour * t / 3600
    fw[n // 2:] += jump
    return focus.analyse([{"t": float(a), "fwhm": float(b), "temp": float("nan")} for a, b in zip(t, fw, strict=True)])


def test_scatter_in_a_short_group_is_neither_a_jump_nor_a_drift():
    """#969: ten star sizes that only scatter always fit some jump, and some slope beside it."""
    for n in (8, 10, 12, 15, 20, 30):
        found = [tr for tr in (_scattered(n, seed, 0.2) for seed in range(300)) if tr]
        assert len(found) > 200                           # the others span less than half an hour
        assert sum("refocus_every_min" in tr for tr in found) <= 0.02 * len(found), n
        assert sum("step" in tr for tr in found) <= 0.02 * len(found), n


def test_a_clear_change_shows_in_a_short_group():
    """What is well above the scatter is still found: a drift of 3 px an hour, and a jump of 4 px, in 5 %."""
    for n, least in ((10, 0.7), (15, 0.9), (30, 0.99)):
        drift = [_scattered(n, seed, 0.05, px_per_hour=3.0) for seed in range(100)]
        assert np.mean([bool(tr) and "refocus_every_min" in tr for tr in drift]) >= least, n
        jump = [_scattered(n, seed, 0.05, jump=4.0) for seed in range(100)]
        assert np.mean([bool(tr) and "step" in tr for tr in jump]) >= least, n
        assert np.mean([bool(tr) and "step" in tr and "refocus_every_min" in tr for tr in jump]) <= 0.03, n


def test_frames_through_haze_do_not_count():
    rows = _rows(n=80, every=60, px_per_hour=0.0, temp=False)
    for i, r in enumerate(rows[50:]):                    # haze: the stars swell more and more
        r["fwhm"] *= 1.0 + 0.012 * i
        r["cloud"] = True
    tr = focus.analyse(rows, "g")
    assert tr["steady"] and "step" not in tr and tr["left_out"] == 30 and "one focus was enough" in tr["advice"]
    for r in rows:
        r.pop("cloud", None)
    assert not focus.analyse(rows, "g")["steady"]         # without the marks it looks like a drift


def test_health_marks_the_haze(tmp_path):
    """The night report leaves the frames of its own cloud finding out of the focus trend."""
    rows = _rows(n=80, every=60, px_per_hour=0.0, temp=False)
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for i, r in enumerate(rows):
            k = max(0, i - 49)
            w.writerow({"path": f"C:/n/IMG_{i:04d}.CR2", "timestamp": (T0 + dt.timedelta(seconds=r["t"])).isoformat(),
                        "cls": "light", "group": "g", "stars": str(400 - (230 if k else 0)),
                        "fwhm_px": f"{r['fwhm'] * (1 + 0.012 * k):.3f}", "elong": "1.15",
                        "sky": "0.04" if k else "0.02", "exposure_s": "50"})
    rep = health.night_report(tmp_path, "deepskyproc", "inventory")
    assert any(f["kind"] == "cloud" for f in rep["findings"])
    assert rep["focus"][0]["steady"] and rep["focus"][0]["left_out"] >= 25, rep["focus"][0]["advice"]


def test_too_short_or_too_few():
    assert focus.analyse(_rows(n=5), "g") is None
    assert focus.analyse(_rows(n=20, every=60), "g") is None          # 19 minutes


def test_report_section_and_chart(tmp_path):
    rows = _rows(px_per_c=0.3)
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for i, r in enumerate(rows):
            w.writerow({"path": f"C:/n/IMG_{i:04d}.CR2", "timestamp": (T0 + dt.timedelta(seconds=r["t"])).isoformat(),
                        "cls": "light", "group": "300mm_ISO800_120s", "stars": "400", "fwhm_px": f"{r['fwhm']:.3f}",
                        "elong": "1.15", "sky": "0.02", "exposure_s": "120", "temperature_c": r["temp"]})
    rep = health.night_report(tmp_path, "deepskyproc", "inventory", "M42")
    assert rep["focus"] and rep["focus"][0]["refocus_every_min"]
    out = health.write(tmp_path, rep)
    png = tmp_path / "details" / focus.FILE_CHART
    assert out["session_health_focus_chart"] == str(png) and png.is_file()
    from PIL import Image
    with Image.open(png) as im:
        assert im.size[0] == 1000 and im.size[1] >= 300
    md = (tmp_path / "details" / health.FILE_MD).read_text(encoding="utf-8")
    assert "## Focus and temperature" in md and f"]({focus.FILE_CHART})" in md and "refocus about every" in md
    logged = []
    health.log(rep, SimpleNamespace(info=logged.append))
    assert any(line.strip().startswith("focus:") for line in logged)


def test_old_manifest_without_temperature(tmp_path):
    # a manifest from before the column: the trend against time still comes
    rows = _rows(px_per_hour=0.6, temp=False)
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS[:-1])
        w.writeheader()
        for i, r in enumerate(rows):
            w.writerow({"path": f"C:/n/IMG_{i:04d}.CR2", "timestamp": (T0 + dt.timedelta(seconds=r["t"])).isoformat(),
                        "cls": "light", "group": "g", "stars": "400", "fwhm_px": f"{r['fwhm']:.3f}",
                        "elong": "1.15", "sky": "0.02", "exposure_s": "120"})
    rep = health.night_report(tmp_path, "deepskyproc", "inventory")
    assert rep["focus"][0]["temperature"] is False and rep["focus"][0]["refocus_every_min"]


class _Tag:
    def __init__(self, printable, values):
        self.printable, self.values = printable, values


def test_temperature_from_tags():
    assert temperature_from_tags({"MakerNote CameraTemperature": _Tag("23 C", [151])}) == 23.0
    assert temperature_from_tags({"MakerNote CameraTemperature": _Tag("-4 C", [124])}) == -4.0
    ratio = SimpleNamespace(num=-35, den=10)
    assert temperature_from_tags({"EXIF AmbientTemperature": _Tag("-7/2", [ratio])}) == -3.5
    assert temperature_from_tags({"MakerNote CameraTemperature": _Tag("-128 C", [0])}) is None   # not recorded
    assert temperature_from_tags({}) is None
    assert "temperature_c" in Frame.__dataclass_fields__


def test_fits_temperature(tmp_path):
    from astrocore import readers
    hdr = {"EXPTIME": 60.0, "AMB-TEMP": 4.5, "CCD-TEMP": -10.0}
    old = readers.read_header
    readers.read_header = lambda p: hdr
    try:
        assert readers._fits_exif(tmp_path / "x.fits")["temperature_c"] == 4.5
        hdr.pop("AMB-TEMP")
        assert readers._fits_exif(tmp_path / "x.fits")["temperature_c"] == -10.0
        hdr["CCD-TEMP"] = 200
        assert "temperature_c" not in readers._fits_exif(tmp_path / "x.fits")
    finally:
        readers.read_header = old

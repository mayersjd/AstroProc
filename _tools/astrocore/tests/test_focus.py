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
    png = tmp_path / focus.FILE_CHART
    assert out["session_health_focus_chart"] == str(png) and png.is_file()
    from PIL import Image
    with Image.open(png) as im:
        assert im.size[0] == 1000 and im.size[1] >= 300
    md = (tmp_path / health.FILE_MD).read_text(encoding="utf-8")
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

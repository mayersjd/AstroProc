"""Session health report (astrocore.health): synthetic nights, captures and eclipses with known events."""
from __future__ import annotations

import csv
import datetime as dt
import json
from types import SimpleNamespace

import numpy as np

from astrocore import health

T0 = dt.datetime(2026, 11, 20, 21, 0, 0)
FIELDS = ["path", "timestamp", "cls", "group", "stars", "fwhm_px", "elong", "sky", "exposure_s"]


def _night(n=120, every=120, rng=None, **events):
    """A night of n lights every `every` seconds: steady stars, star size and sky, plus events."""
    rng = rng or np.random.default_rng(1)
    rows = []
    for i in range(n):
        stars = 400 * (1 + 0.03 * rng.standard_normal())
        fwhm = 3.0 * (1 + 0.02 * rng.standard_normal())
        elong = 1.15 + 0.01 * rng.standard_normal()
        sky = 0.02 * (1 + 0.02 * rng.standard_normal())
        if "cloud" in events and events["cloud"][0] <= i <= events["cloud"][1]:
            stars *= 0.4
            sky *= 1.9
        if "trail" in events and events["trail"][0] <= i <= events["trail"][1]:
            elong = 2.0
        if "cooling" in events and i < events["cooling"]:
            fwhm *= 1 + 0.5 * (1 - i / events["cooling"])
        if "dawn" in events and i >= events["dawn"]:
            sky *= 1 + 0.15 * (i - events["dawn"])
        cls = "reject" if (elong > 1.6 or stars < 200) else "light"
        rows.append({"path": f"C:/n/IMG_{i:04d}.CR2", "timestamp": (T0 + dt.timedelta(seconds=i * every)).isoformat(),
                     "cls": cls, "group": "300mm_ISO800_120s", "stars": f"{stars:.0f}", "fwhm_px": f"{fwhm:.3f}",
                     "elong": f"{elong:.3f}", "sky": f"{sky:.5f}", "exposure_s": "120"})
    return rows


def _write(tmp_path, rows, frames=None):
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    if frames is not None:
        (tmp_path / "stacks" / "g").mkdir(parents=True)
        (tmp_path / "stacks" / "g" / "report.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")


def _kinds(rep):
    return [f["kind"] for f in rep["findings"]]


def test_steady_night_has_nothing(tmp_path):
    _write(tmp_path, _night())
    rep = health.night_report(tmp_path, "deepskyproc", "inventory", "M42")
    assert rep["findings"] == [], rep["findings"]
    assert rep["summary"].startswith("A steady night")
    assert rep["session"]["lights"] == 120


def test_cloud_trailing_cooling_dawn_found_in_order(tmp_path):
    _write(tmp_path, _night(cloud=(40, 52), trail=(70, 78), cooling=25, dawn=110))
    rep = health.night_report(tmp_path, "deepskyproc", "inventory", "M42")
    k = _kinds(rep)
    assert k == ["cooling", "cloud", "trailing", "sky"], rep["findings"]
    cloud = rep["findings"][1]
    assert cloud["start"] == "22:20" and cloud["end"] == "22:44", cloud      # frames 40..52
    assert "cloud or haze" in cloud["message"] and "sky rose" in cloud["message"]
    assert "dawn" in rep["findings"][3]["message"]
    assert "cooling" in rep["findings"][0]["message"]


def test_gap_found(tmp_path):
    rows = _night(60)
    for r in rows[30:]:
        r["timestamp"] = (dt.datetime.fromisoformat(r["timestamp"]) + dt.timedelta(minutes=40)).isoformat()
    _write(tmp_path, rows)
    rep = health.night_report(tmp_path, "cometproc", "inventory")
    assert _kinds(rep) == ["gap"], rep["findings"]
    assert "42 min" in rep["findings"][0]["message"]


def test_drift_without_dither_and_with_dither(tmp_path):
    rows = _night(80)
    frames = [{"path": r["path"], "m": [[1, 0, -0.8 * i], [0, 1, -0.3 * i]], "k": 1.0} for i, r in enumerate(rows)]
    _write(tmp_path, rows, frames)
    rep = health.night_report(tmp_path, "deepskyproc", "stack")
    d = [f for f in rep["findings"] if f["kind"] == "drift"]
    assert d and "never dithered" in d[0]["message"] and "the right" in d[0]["message"], rep["findings"]
    assert 60 < d[0]["drift_px"] < 75
    rng = np.random.default_rng(3)
    for f in frames:
        f["m"][0][2] += 15 * rng.standard_normal()
        f["m"][1][2] += 15 * rng.standard_normal()
    (tmp_path / "stacks" / "g" / "report.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
    rep = health.night_report(tmp_path, "deepskyproc", "stack")
    assert "dithered" in _kinds(rep) and "drift" not in _kinds(rep), rep["findings"]
    assert rep["summary"].startswith("A steady night")       # dithering is good news, not a finding to fix


def test_meridian_flip_and_haze_from_registration(tmp_path):
    rows = _night(80)
    frames = []
    for i, r in enumerate(rows):
        flip = i >= 40
        m = [[-1, 0, 3000 - 0.5 * i], [0, -1, 2000]] if flip else [[1, 0, -0.5 * i], [0, 1, 0]]
        frames.append({"path": r["path"], "m": m, "k": 2.0 if 60 <= i <= 66 else 1.0})
    _write(tmp_path, rows, frames)
    rep = health.night_report(tmp_path, "deepskyproc", "stack")
    k = _kinds(rep)
    assert "jump" in k and "meridian flip" in rep["findings"][k.index("jump")]["message"], rep["findings"]
    assert "haze" in k, rep["findings"]


def test_write_and_markdown(tmp_path):
    _write(tmp_path, _night(cloud=(40, 52)))
    rep = health.night(tmp_path, "deepskyproc", "inventory", None, "M42 2026-11-20")
    assert (tmp_path / "details" / health.FILE_JSON).is_file() and (tmp_path / "details" / health.FILE_MD).is_file()
    md = (tmp_path / "details" / health.FILE_MD).read_text(encoding="utf-8")
    assert "## Timeline" in md and "cloud or haze" in md and "| 300mm_ISO800_120s |" in md
    assert rep["outputs"]["session_health"].endswith(health.FILE_MD)
    js = json.loads((tmp_path / "details" / health.FILE_JSON).read_text(encoding="utf-8"))
    assert js["findings"][0]["kind"] == "cloud" and js["format"] == health.FORMAT


def test_night_never_fails(tmp_path):
    assert health.night(tmp_path / "missing", "deepskyproc", "inventory") == {}


def _capture(n=600, cloud=None, lost=None, drift=0.0, seeing_fall=0.0):
    rng = np.random.default_rng(5)
    q = 1 + 0.1 * rng.standard_normal(n)
    q *= 1 - seeing_fall * np.arange(n) / n
    lv = np.full(n, 1000.0) * (1 + 0.01 * rng.standard_normal(n))
    ok = np.ones(n, bool)
    if cloud:
        lv[cloud[0]:cloud[1]] *= 0.4
        q[cloud[0]:cloud[1]] *= 0.5
    if lost:
        ok[lost[0]:lost[1]] = False
    x0 = (200 + drift * np.arange(n)).astype(int)
    y0 = np.full(n, 150)
    return SimpleNamespace(n=n, times=np.arange(n) / 30.0 + 1.7e9, ok=ok, quality=q, level=lv, x0=x0, y0=y0,
                           frame_shape=(720, 1280), surface=False)


def _moved(n=1500, real=(), false=(), shaken=None, diam=False):
    """A capture whose target is mis-found in the `false` frames (another place and size) and re-centred
    for good at the `real` frames; `shaken` (start, end) moves it to and fro every 20 frames."""
    fs = _capture(n)
    x, y = fs.x0.astype(float), fs.y0.astype(float)
    d = np.full(n, 40.0)
    for i in real:
        x[i:] += 150
    for i in false:
        x[i], y[i], d[i] = x[i] + 180, y[i] + 90, 12.0
    if shaken:
        for k, i in enumerate(range(*shaken, 20)):
            x[i:] += 120 if k % 2 == 0 else -120
    fs.x0, fs.y0 = x, y
    if diam:
        fs.diam_frames = d
    return fs


def test_capture_jumps():
    """#1009: false detections are no jumps (with or without their size to tell them); a real
    re-centring is one; a shaken mount is one line that counts them."""
    false = list(range(100, 1400, 17)) + [700, 701, 702]
    for diam in (True, False):
        rep = health.capture_report(_moved(false=false, diam=diam), "planetproc")
        assert "jump" not in _kinds(rep), rep["findings"]
    rep = health.capture_report(_moved(real=(800,), false=false, diam=True), "planetproc")
    jumps = [f for f in rep["findings"] if f["kind"] == "jump"]
    assert len(jumps) == 1 and "re-centred" in jumps[0]["message"], jumps
    rep = health.capture_report(_moved(shaken=(300, 540), diam=True), "planetproc")
    jumps = [f for f in rep["findings"] if f["kind"] == "jump"]
    assert len(jumps) == 1 and "loose mount" in jumps[0]["message"] and jumps[0]["jumps"] == 12, jumps


def test_steady_capture():
    rep = health.capture_report(_capture(), "planetproc", "Jupiter 0300")
    assert rep["findings"] == [], rep["findings"]
    assert rep["session"]["frames"] == 600


def test_capture_cloud_lost_drift_seeing():
    rep = health.capture_report(_capture(cloud=(200, 260), lost=(400, 430), drift=0.2), "planetproc")
    k = _kinds(rep)
    assert "cloud" in k and "lost" in k and "drift" in k and "seeing" not in k, rep["findings"]
    c = rep["findings"][k.index("cloud")]
    assert c["start"].startswith("0:0") and "cloud passing" in c["message"]
    rep = health.capture_report(_capture(seeing_fall=0.5), "planetproc")
    assert "seeing_trend" in _kinds(rep), rep["findings"]


def test_eclipse_cloud(tmp_path):
    rows = []
    x = 1000.0
    for i in range(60):
        if i in (20, 40):
            x = 1000.0                                        # re-centred
        x += 12.0
        level = 0.4 if 30 <= i <= 34 else 1.0
        rows.append({"path": f"IMG_{i}.CR2", "timestamp": (T0 + dt.timedelta(seconds=60 * i)).isoformat(),
                     "cls": "partial", "exposure_s": "0.001", "iso": "100", "black": "2048",
                     "p99_9": f"{2048 + 10000 * level:.0f}", "sat_frac": "0", "blob_cx": f"{x:.1f}",
                     "blob_cy": "1500", "width": "5184", "height": "3456"})
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    rep = health.eclipse_report(tmp_path, "eclipseproc", "2024-04-08")
    k = _kinds(rep)
    assert k == ["cloud"], rep["findings"]                    # the crescent's centre moving is no drift
    assert rep["findings"][0]["start"] == "21:30" and "60%" in rep["findings"][0]["message"]


def test_eclipse_cloud_in_totality(tmp_path):
    """#1075: steady partial phases, and an exposure run of totality that a thin cloud dimmed by 30 %."""
    def row(i, cls, s):
        return {"path": f"IMG_{i}.CR2", "timestamp": (T0 + dt.timedelta(seconds=s)).isoformat(), "cls": cls,
                "exposure_s": "0.001", "iso": "100", "black": "2048", "p99_9": "12048", "sat_frac": "0"}
    rows = [row(i, "partial", 60 * i) for i in range(30)] + [row(100 + i, "totality", 1800 + 5 * i) for i in range(30)]
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    before = health.eclipse_report(tmp_path, "eclipseproc", "2024-04-08")
    assert before["findings"] == [] and "totality is added after the HDR stage" in before["basis"]
    runs = [{"start": rows[a]["timestamp"], "end": rows[b]["timestamp"], "frames": 10, "level": lv}
            for a, b, lv in ((30, 39, 1.0), (40, 49, 0.7), (50, 59, 0.98))]
    rep = health.eclipse_report(tmp_path, "eclipseproc", "2024-04-08", runs)
    assert _kinds(rep) == ["cloud"], rep["findings"]
    f = rep["findings"][0]
    assert "30%" in f["message"] and "totality" in f["message"] and f["frames"] == 10, f
    assert f["start"] == (T0 + dt.timedelta(seconds=1850)).strftime("%H:%M:%S"), f
    assert "corona's brightness" in rep["basis"] and "totality from" in health.markdown(rep)
    assert health.eclipse_report(tmp_path, "eclipseproc", "x", [dict(r, level=1.0) for r in runs])["findings"] == []
    # the camera's clock 10 min 41 s fast (#1197): every time is corrected, and the report says so
    assert "Times are the camera's own." in health.markdown(rep) and "camera_clock_ahead_s" not in rep["session"]
    right = health.eclipse_report(tmp_path, "eclipseproc", "2024-04-08", runs, 641.0)
    f2, late = right["findings"][0], dt.timedelta(seconds=641)
    assert f2["start"] == (T0 + dt.timedelta(seconds=1850) - late).strftime("%H:%M:%S") and f2["start"] in f2["message"], f2
    assert f2["t_start"] == f["t_start"] and right["session"]["start"] == (T0 - late).isoformat(), right["session"]
    assert right["session"]["camera_clock_ahead_s"] == 641.0
    assert "corrected for the camera's clock, which was 10 min 41 s fast." in health.markdown(right)


def test_eclipse_clock_note():
    note = health._clock_note
    assert note({"camera_clock_ahead_s": -65.0}).endswith("which was 1 min 5 s slow.")
    assert note({"camera_clock_ahead_s": -120.0}).endswith("which was 2 min slow.")
    assert note({"camera_clock_ahead_s": 0.4}) == "Times are local; the camera's clock was right."


def test_helpers():
    assert health.runs([0, 1, 1, 1, 0, 1, 1, 0, 1, 1, 1, 1]) == [(1, 3), (8, 11)]
    assert health.direction(10, 0) == "the right" and health.direction(-5, 5) == "the bottom-left"
    assert health.duration(40) == "40 s" and health.duration(600) == "10 min" and health.duration(7200) == "2.0 h"
    assert health.Clock(None).label(65) == "1:05"

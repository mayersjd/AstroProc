"""lunarproc's finish, report, settings and interface (quick; the end-to-end run is synthetic_check.py)."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import disks  # noqa: E402
from astrocore.lucky import synthetic  # noqa: E402
from lunarproc import finish as F  # noqa: E402
from lunarproc.config import DEFAULTS, describe_settings, load_config  # noqa: E402

sys.path.insert(0, str(HERE.parents[1] / "sample_data"))
from run_samples import python_for  # noqa: E402
from astrocore import layout  # noqa: E402


def _fc(**kw):
    fc = copy.deepcopy(DEFAULTS["finish"])
    fc.update(kw)
    return fc


def _stack(phase=70.0, colour=None, seed=0):
    t = synthetic.moon(280, 300, 150, 140, 110, phase_deg=phase, colour=colour, seed=seed)
    return cv2.GaussianBlur(t, (0, 0), 1.5)


def _lit_spread(img, lit):
    v = img[lit]
    return float(np.percentile(v, 10) / max(np.percentile(v, 99), 1e-9))


def test_terminator_lift_brings_up_the_dim_ground():
    s = _stack()
    geo = F.measure(s, 110)
    plain, _r, _g = F.finish_stack(s, None, _fc(terminator_lift=0, contrast=0, sharpen="none", orientation="as-shot",
                                                margin=0.0), r_hint=110, geo=geo)
    lifted, rep, _g = F.finish_stack(s, None, _fc(terminator_lift=0.8, contrast=0, sharpen="none", margin=0.0),
                                     r_hint=110, geo=geo)
    lit = cv2.resize(geo["lit"].astype(np.uint8), plain.shape[::-1]) > 0 if plain.shape != s.shape else geo["lit"]
    assert rep["terminator_lift"]["largest_gain"] > 2
    assert _lit_spread(lifted, lit) > 1.3 * _lit_spread(plain, lit)
    # the night side stays dark
    f = geo["fit"]
    yy, xx = np.mgrid[0:s.shape[0], 0:s.shape[1]]
    night = disks.circle_mask(s.shape, f["cx"], f["cy"], 0.9 * f["r"]) & ~cv2.dilate(
        geo["lit"].astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
    if night.sum() > 100 and lifted.shape == s.shape:
        assert np.median(lifted[night]) < 0.05


def test_blur_measured_on_the_lit_limb():
    s = _stack(phase=100.0)
    _f, rep, _g = F.finish_stack(s, None, _fc(), r_hint=110)
    assert rep["blur"] == "measured at the limb" and 1.0 < rep["psf_sigma_px"] < 2.3, rep["psf_sigma_px"]


def test_crop_rotation_and_colour_modes():
    s = _stack()
    a, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=110)
    assert a.ndim == 2 and abs(a.shape[0] - 242) <= 2 and rep["crop"]["size"] == a.shape[0]
    b, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=110, rotation_deg=30)
    assert abs(b.shape[0] - a.shape[0]) <= 2 and rep["rotation_deg"] == 30
    col = _stack(phase=30.0, colour=1.0, seed=2)
    outs = {}
    for name in ("neutral", "natural", "mineral", "as-shot"):
        outs[name], r, _ = F.finish_stack(col, None, _fc(colour=name, saturation=4.0), r_hint=110)
        assert r["colour"] == name
    assert outs["neutral"].ndim == 2 and all(outs[n].ndim == 3 for n in ("natural", "mineral", "as-shot"))

    def chroma(x):
        lum = x.mean(axis=2)
        m = lum > 0.3 * lum.max()
        return float(np.mean(np.abs(x - lum[..., None])[m]))
    assert chroma(outs["mineral"]) > 2.5 * chroma(outs["natural"])
    mono, r, _ = F.finish_stack(s, None, _fc(colour="mineral"), r_hint=110)
    assert mono.ndim == 2 and r["colour"] == "mono"


def test_close_up_measures_its_blur_from_its_detail():
    t = synthetic.moon(600, 600, 300, 300, 700, phase_deg=40, seed=3)[150:350, 150:350]
    f, rep, _ = F.finish_stack(t, None, _fc())
    assert rep["blur"].startswith("measured from the detail") and f.shape == t.shape


def test_moon_report_and_phase_names():
    from lunarproc import pipeline as P
    t = dt.datetime(2026, 5, 26, 2, 0, tzinfo=dt.timezone.utc)
    r = P.moon_report(t, {"lat": 51.48, "lon": 0.0, "h": 0.0})
    assert r["phase"] == "waxing gibbous" and 0.7 < r["illuminated"] < 0.8 and 1700 < r["diameter_arcsec"] < 2100
    assert all(k in r for k in ("libration_lon_deg", "libration_lat_deg", "colongitude_deg", "P_deg",
                                "bright_limb_pa_deg", "distance_km"))
    assert P.moon_report(None, None) is None
    assert [P.phase_name(i, w) for i, w in ((0.01, True), (0.2, True), (0.5, True), (0.8, False), (0.5, False),
                                             (0.99, True))] == \
        ["new", "waxing crescent", "first quarter", "waning gibbous", "last quarter", "full"]


def test_settings_and_their_checks():
    cfg = load_config()
    assert cfg["general"]["eclipse_frames"] == "handoff" and cfg["finish"]["orientation"] == "lunar"
    for bad in ({"finish": {"colour": "pink"}}, {"finish": {"terminator_lift": 2}}, {"general": {"site_lat": 40.0}},
                {"finish": {"nope": 1}}, {"colour_sets": {"lum_weight": 1.5}}, {"finish": {"colour_smooth_px": -1}}):
        with pytest.raises(ValueError):
            load_config(overrides=bad)
    d = {s["key"]: s for s in describe_settings()}
    assert all("help" in s for s in d.values()), [k for k, s in d.items() if "help" not in s]
    assert d["finish.colour"]["choices"] == ["neutral", "natural", "mineral", "as-shot"]
    assert "Moon" in cfg["general"]["targets"] and "Lunar" in cfg["general"]["targets"]


def test_the_sections_shared_with_the_other_disc_tool_are_astrocores():
    from astrocore.lucky import discconfig as dc
    for sec in ("burst", "calibration", "stack", "mosaic"):
        assert DEFAULTS[sec] == dc.SHARED[sec] and DEFAULTS[sec] is not dc.SHARED[sec]
    d = {s["key"]: s for s in describe_settings()}
    assert d["stack.drizzle"]["choices"] == ["auto", 1.0, 1.5, 2.0]
    assert "alignment point" in d["stack.keep_fraction"]["help"]


def test_info_without_heavy_imports():
    code = ("import sys, json; sys.argv=['lunarproc','info']; from lunarproc.cli import main; main(); "
            "bad=[m for m in ('numpy','cv2','scipy') if m in sys.modules]; sys.stderr.write(json.dumps(bad))")
    r = subprocess.run([sys.executable, "-c", code], cwd=HERE.parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert json.loads(r.stderr.strip().splitlines()[-1]) == []
    assert info["category"] == "lunar" and info["stages"] == ["scan", "process"] and info["review_points"] == ["scan"]
    assert {"info", "init-config", "run", "list"} <= set(info["commands"])


def test_help_marks_for_astrogui():
    r = subprocess.run([sys.executable, "-m", "lunarproc", "run", "--help"], cwd=HERE.parent, capture_output=True,
                       text=True)
    assert r.returncode == 0
    assert "(repeatable" in r.stdout and "DIR" in r.stdout and "{scan,process}" in r.stdout
    assert "--terminator-lift" in r.stdout and "mineral" in r.stdout


def test_site_from_the_shared_site_file(tmp_path, monkeypatch):
    """No site in the settings: the shared site file gives it; the settings' own site still wins."""
    from astrocore import site as S
    from lunarproc.config import site_of
    p = S.save({"latitude": 51.48, "longitude": 0.0, "elevation_m": 45}, tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert site_of(load_config(None)) == {"lat": 51.48, "lon": 0.0, "h": 45.0}
    own = load_config(None, {"general": {"site_lat": 32.78, "site_lon": -96.8}})
    assert site_of(own) == {"lat": 32.78, "lon": -96.8, "h": 0.0}
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "none.json"))
    assert site_of(load_config(None)) is None


def test_list_on_an_empty_library_says_what_it_looks_for(tmp_path):
    """`list` warns, as `scan` does, instead of printing only its first line (#121)."""
    r = subprocess.run([sys.executable, "-m", "lunarproc", "list", "--root", str(tmp_path), "--json"], cwd=HERE.parent,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1
    ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    warn = [e["message"] for e in ev if e["event"] == "message" and e.get("level") == "warning"]
    assert warn and "no Moon captures found" in warn[0], ev
    assert next(e for e in ev if e["event"] == "items")["items"] == []


@pytest.fixture(scope="module")
def sample_ser(tmp_path_factory) -> Path:
    """The sample library's capture, made for these tests: the library isn't kept in the repository (#336)."""
    lib = tmp_path_factory.mktemp("sample") / "library"
    subprocess.run([python_for("deepskyproc"), str(HERE.parents[1] / "sample_data" / "make_sample_data.py"),
                    "--out", str(lib), "--only", "moon"], check=True, capture_output=True)
    return lib / "Moon/2026-05-26/moon_0200.ser"


def _cut_short(ser: Path, dst: Path, keep: int) -> Path:
    """A copy of a SER that ends after `keep` frames, its header still giving the full count (#109)."""
    import struct
    data = ser.read_bytes()
    head = data[:178]
    _lu, color, _le, w, h, depth, _n = struct.unpack("<7i", head[14:42])
    frame = w * h * (3 if color in (100, 101) else 1) * (2 if depth > 8 else 1)
    dst.write_bytes(data[:178 + keep * frame])
    return dst


def test_a_capture_cut_short_is_stacked_with_a_warning(tmp_path, sample_ser):
    """A SER that ends before its header's frame count, as after a crash or a full disk (#109): the
    frames that are there are stacked, and the report and the log say the capture was cut short."""
    short = _cut_short(sample_ser, tmp_path / "cut.ser", 12)
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "lunarproc", "file", str(short), "--out", str(out), "--overwrite"],
                       capture_output=True, text=True, env=env, cwd=str(HERE.parent))
    assert r.returncode == 0, r.stderr[-2000:]
    want = "capture cut short: 12 of 30 frames"
    report = json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))
    assert any(w.startswith(want) for w in report["warnings"]), report["warnings"]
    assert want in r.stdout + r.stderr


def test_captures_side_by_side_give_the_same_results(tmp_path, sample_ser):
    """Two captures at a time (--workers 2, #948), each in a process of its own: the same pictures and log lines as
    one after the other, and both captures in the run's outputs, in the library's order."""
    import shutil
    lib = tmp_path / "library"
    day = lib / "Moon" / sample_ser.parent.name
    day.mkdir(parents=True)
    for name in ("a_1400.ser", "b_1410.ser"):
        shutil.copy(sample_ser, day / name)
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1")
    made, said = {}, {}
    for n in (1, 2):
        out = tmp_path / f"out{n}"
        r = subprocess.run([sys.executable, "-m", "lunarproc", "run", "--root", str(lib), "--output-dir", str(out),
                            "--workers", str(n), "--json"], capture_output=True, text=True, env=env, cwd=str(HERE.parent))
        assert r.returncode == 0, r.stderr[-2000:]
        ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
        folders = [Path(e["outputs"]["folder"]) for e in ev if e["event"] == "stage_done" and "folder" in e["outputs"]
                   and e["stage"] == "process" and "session" in e]
        made[n] = {p.name.split("_processed-")[0]: p for p in folders if p.name.startswith(("a_", "b_"))}
        assert sorted(made[n]) == ["a_1400", "b_1410"], folders
        said[n] = sorted(e["message"].split(" ->")[0] for e in ev if e["event"] == "message"
                         and not e["message"].startswith(("Processing", "done in")))
        last = [e for e in ev if e["event"] == "stage_done" and "captures" in e["outputs"]]
        assert not last or [Path(k).name for k in last[0]["outputs"]["captures"]][:2] == ["a_1400", "b_1410"]
    assert said[1] == said[2]
    for cap in made[1]:
        for name in ("finished/final.png", "linear/stack_linear.tif", "details/noise_linear.tif"):
            assert (made[1][cap] / name).read_bytes() == (made[2][cap] / name).read_bytes(), (cap, name)


def test_a_library_given_as_a_relative_path_keeps_its_results(tmp_path, sample_ser):
    """#1452: `--root library` from the folder above it, whose results went into library/library/_processed."""
    import shutil
    day = tmp_path / "library" / "Moon" / "2026-05-26"
    day.mkdir(parents=True)
    shutil.copy(sample_ser, day / sample_ser.name)
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1", PYTHONPATH=str(HERE.parent))
    lib = tmp_path / "library"
    for root, cwd in (("library", tmp_path), ("Moon", lib)):                 # the library, and a folder in it
        r = subprocess.run([sys.executable, "-m", "lunarproc", "run", "--root", root, "--review"],
                           capture_output=True, text=True, env=env, cwd=str(cwd))
        assert r.returncode == 3, r.stdout[-2000:] + r.stderr[-2000:]         # paused after the scan
        assert layout.at(lib / "_processed" / "Moon", "catalog.csv").is_file()
        assert sorted(p.name for p in lib.iterdir()) == ["Moon", "_processed"]
        assert not (lib / "Moon" / "_processed").exists()

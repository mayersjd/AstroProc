"""solarproc's finish, settings and interface (quick; the end-to-end run is synthetic_check.py)."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import synthetic  # noqa: E402
from solarproc import finish as F  # noqa: E402
from solarproc.config import DEFAULTS, describe_settings, load_config  # noqa: E402

sys.path.insert(0, str(HERE.parents[1] / "sample_data"))
from run_samples import python_for  # noqa: E402
from astrocore import layout  # noqa: E402


def _fc(**kw):
    fc = copy.deepcopy(DEFAULTS["finish"])
    fc.update(kw)
    return fc


def _stack(seed=0):
    import cv2
    t = synthetic.sun(260, 260, 130, 130, 100, seed=seed)
    return cv2.GaussianBlur(t, (0, 0), 1.5)


def _rings(img, cx, cy, r):
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    rho = np.hypot(xx - cx, yy - cy) / r
    return np.array([np.median(img[(rho > a) & (rho < a + 0.1)]) for a in np.arange(0, 0.95, 0.1)])


def test_limb_darkening_kept_or_flattened():
    s = _stack()
    keep, rep, geo = F.finish_stack(s, None, _fc(orientation="as-shot", contrast=0, sharpen="none"), r_hint=100)
    assert abs(rep["limb_darkening"]["a"] - 0.6) < 0.08
    c = keep.shape[0] / 2
    rk = _rings(keep, c, c, 100)
    assert rk[-1] / rk[0] < 0.75                          # darker towards the limb, as it looks
    flat, rep2, _ = F.finish_stack(s, None, _fc(flatten_limb=1.0, contrast=0, sharpen="none"), r_hint=100)
    rf = _rings(flat, flat.shape[0] / 2, flat.shape[0] / 2, 100)
    assert rf[-1] / rf[0] > 0.93 and rep2["limb_flattened"] == 1.0


def test_blur_measured_without_the_limb_darkening():
    s = _stack()
    _f, rep, _g = F.finish_stack(s, None, _fc(), r_hint=100)
    assert rep["blur"] == "measured at the limb" and 1.0 < rep["psf_sigma_px"] < 2.2, rep["psf_sigma_px"]


def test_crop_rotation_and_colour():
    s = _stack()
    a, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=100)
    assert a.ndim == 2 and abs(a.shape[0] - 220) <= 2 and rep["crop"]["size"] == a.shape[0]
    b, rep, _ = F.finish_stack(s, None, _fc(margin=0.1), r_hint=100, rotation_deg=30)
    assert abs(b.shape[0] - a.shape[0]) <= 2 and rep["rotation_deg"] == 30
    col = np.dstack([s * 0.9, s, s * 1.1])
    n, _r, _ = F.finish_stack(col, None, _fc(colour="neutral"), r_hint=100)
    y, _r, _ = F.finish_stack(col, None, _fc(colour="solar"), r_hint=100)
    k, _r, _ = F.finish_stack(col, None, _fc(colour="as-shot"), r_hint=100)
    assert n.ndim == 2 and y.ndim == 3 and k.ndim == 3
    assert y[..., 2].mean() > y[..., 0].mean() * 2
    assert k[..., 2].mean() > k[..., 0].mean()          # as shot: the red (1.1) stays above the blue (0.9)


def test_close_up_measures_its_blur_from_its_detail():
    t = synthetic.sun(500, 500, 250, 250, 600, seed=3)[100:300, 100:300]
    f, rep, _ = F.finish_stack(t, None, _fc())
    assert rep["blur"].startswith("measured from the detail") and f.shape == t.shape
    # too noisy for that: assumed
    g = np.random.default_rng(1)
    n = 0.4 * float(t.mean())
    f, rep, _ = F.finish_stack(t + n * g.normal(size=t.shape).astype(np.float32), n * g.normal(size=t.shape).astype(np.float32), _fc())
    assert rep["blur"].startswith("assumed") and rep["psf_sigma_px"] == 1.5


def test_settings_and_their_checks():
    assert load_config()["general"]["eclipse_frames"] == "handoff"
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"colour": "pink"}})
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"flatten_limb": 2}})
    with pytest.raises(ValueError):
        load_config(overrides={"general": {"site_lat": 40.0}})
    with pytest.raises(ValueError):
        load_config(overrides={"finish": {"nope": 1}})
    d = {s["key"]: s for s in describe_settings()}
    assert all("help" in s for s in d.values()), [k for k, s in d.items() if "help" not in s]
    assert d["general.eclipse_frames"]["choices"] == ["handoff", "process"]


def test_the_sections_shared_with_the_other_disc_tool_are_astrocores():
    from astrocore.lucky import discconfig as dc
    for sec in ("burst", "calibration", "stack", "mosaic"):
        assert DEFAULTS[sec] == dc.SHARED[sec] and DEFAULTS[sec] is not dc.SHARED[sec]
    d = {s["key"]: s for s in describe_settings()}
    assert d["stack.drizzle"]["choices"] == ["auto", 1.0, 1.5, 2.0]
    assert "alignment point" in d["stack.keep_fraction"]["help"]


def test_info_without_heavy_imports():
    code = ("import sys, json; sys.argv=['solarproc','info']; from solarproc.cli import main; main(); "
            "bad=[m for m in ('numpy','cv2','scipy') if m in sys.modules]; sys.stderr.write(json.dumps(bad))")
    r = subprocess.run([sys.executable, "-c", code], cwd=HERE.parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert json.loads(r.stderr.strip().splitlines()[-1]) == []
    assert info["category"] == "solar" and info["stages"] == ["scan", "process"] and info["review_points"] == ["scan"]
    assert {"info", "init-config", "run", "list"} <= set(info["commands"])


def test_help_marks_for_astrogui():
    r = subprocess.run([sys.executable, "-m", "solarproc", "run", "--help"], cwd=HERE.parent, capture_output=True,
                       text=True)
    assert r.returncode == 0
    assert "(repeatable" in r.stdout and "DIR" in r.stdout and "{scan,process}" in r.stdout


def test_site_from_the_shared_site_file(tmp_path, monkeypatch):
    """No site in the settings: the shared site file gives it; the settings' own site still wins."""
    from astrocore import site as S
    from solarproc.config import site_of
    p = S.save({"latitude": 51.48, "longitude": 0.0, "elevation_m": 45}, tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert site_of(load_config(None)) == {"lat": 51.48, "lon": 0.0, "h": 45.0}
    own = load_config(None, {"general": {"site_lat": 32.78, "site_lon": -96.8}})
    assert site_of(own) == {"lat": 32.78, "lon": -96.8, "h": 0.0}
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "none.json"))
    assert site_of(load_config(None)) is None


def test_a_site_picked_for_the_run(tmp_path, monkeypatch):
    """--site-name: a saved site picked for the run wins over the lock; an unknown name says what there is."""
    import pytest
    from astrocore import site as S
    from solarproc.config import site_of
    p = S.save_all([{"name": "Home", "latitude": 51.48, "longitude": 0.0},
                    {"name": "Dark", "latitude": 54.2, "longitude": -2.1, "elevation_m": 300}], "Home",
                   tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert site_of(load_config(None))["lat"] == 51.48
    s = load_config(None, {"general": {"site_name": "dark"}})
    assert site_of(s) == {"lat": 54.2, "lon": -2.1, "h": 300.0}
    with pytest.raises(ValueError, match="no saved site named 'Nowhere'"):
        load_config(None, {"general": {"site_name": "Nowhere"}})


def test_list_on_an_empty_library_says_what_it_looks_for(tmp_path):
    """`list` warns, as `scan` does, instead of printing only its first line (#121)."""
    r = subprocess.run([sys.executable, "-m", "solarproc", "list", "--root", str(tmp_path), "--json"], cwd=HERE.parent,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1
    ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    warn = [e["message"] for e in ev if e["event"] == "message" and e.get("level") == "warning"]
    assert warn and "no Sun captures found" in warn[0], ev
    assert next(e for e in ev if e["event"] == "items")["items"] == []


@pytest.fixture(scope="module")
def sample_ser(tmp_path_factory) -> Path:
    """The sample library's capture, made for these tests: the library isn't kept in the repository (#336)."""
    lib = tmp_path_factory.mktemp("sample") / "library"
    subprocess.run([python_for("deepskyproc"), str(HERE.parents[1] / "sample_data" / "make_sample_data.py"),
                    "--out", str(lib), "--only", "sun"], check=True, capture_output=True)
    return lib / "Sun/2026-05-01/sun_1400.ser"


def _cut_short(ser: Path, dst: Path, keep: int) -> Path:
    """A copy of a SER that ends after `keep` frames, its header still giving the full count (#109)."""
    import struct
    data = ser.read_bytes()
    head = data[:178]
    _lu, color, _le, w, h, depth, _n = struct.unpack("<7i", head[14:42])
    frame = w * h * (3 if color in (100, 101) else 1) * (2 if depth > 8 else 1)
    dst.write_bytes(data[:178 + keep * frame])
    return dst


NO_TIME = "no capture time in the file or its name"


def test_a_capture_cut_short_is_stacked_with_a_warning(tmp_path, sample_ser):
    """A SER that ends before its header's frame count, as after a crash or a full disk (#109): the
    frames that are there are stacked, and the report and the log say the capture was cut short."""
    short = _cut_short(sample_ser, tmp_path / "cut.ser", 12)
    data = bytearray(short.read_bytes())
    data[162:178] = bytes(16)                                       # ... and a header without a date, as some programs leave it
    short.write_bytes(data)
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "solarproc", "file", str(short), "--out", str(out), "--overwrite"],
                       capture_output=True, text=True, env=env, cwd=str(HERE.parent))
    assert r.returncode == 0, r.stderr[-2000:]
    want = "capture cut short: 12 of 30 frames"
    report = json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))
    assert any(w.startswith(want) for w in report["warnings"]), report["warnings"]
    assert want in r.stdout + r.stderr
    assert any(w.startswith(NO_TIME) for w in report["warnings"]), report["warnings"]


def test_best_frames_written_as_a_ser(tmp_path, sample_ser):
    """stack.best_frames (#210): the best frames, cropped and centred, beside the results as
    best_frames.ser, which astrocore's reader opens with each frame's time."""
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "solarproc", "file", str(sample_ser), "--out", str(out), "--overwrite",
                        "--set", "stack.best_frames=10"], capture_output=True, text=True, env=env, cwd=str(HERE.parent))
    assert r.returncode == 0, r.stderr[-2000:]
    report = json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))
    assert report["best_frames"]["frames"] == 10 and report["best_frames"]["file"] == "best_frames.ser", report
    assert not any(w.startswith(NO_TIME) for w in report["warnings"]), report["warnings"]
    from astrocore.lucky import sources
    src = sources.open_source(out / "linear" / "best_frames.ser")
    t = src.timestamps()
    assert src.n_frames == 10 and t is not None and list(t) == sorted(t)
    assert src.width == src.height                                  # the square crop that follows the disc


def test_captures_side_by_side_give_the_same_results(tmp_path, sample_ser):
    """Two captures at a time (--workers 2, #948), each in a process of its own: the same pictures and log lines as
    one after the other, and both captures in the run's outputs, in the library's order."""
    import shutil
    lib = tmp_path / "library"
    day = lib / "Sun" / sample_ser.parent.name
    day.mkdir(parents=True)
    for name in ("a_1400.ser", "b_1410.ser"):
        shutil.copy(sample_ser, day / name)
    env = dict(os.environ, ASTRO_GEAR=str(HERE.parents[1] / "sample_data" / "sample_gear.json"),
               ASTRO_SITE=str(HERE.parents[1] / "sample_data" / "sample_site.json"), PYTHONUTF8="1")
    made, said = {}, {}
    for n in (1, 2):
        out = tmp_path / f"out{n}"
        r = subprocess.run([sys.executable, "-m", "solarproc", "run", "--root", str(lib), "--output-dir", str(out),
                            "--workers", str(n), "--json"], capture_output=True, text=True, env=env, cwd=str(HERE.parent))
        assert r.returncode == 0, r.stderr[-2000:]
        ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
        folders = [Path(e["outputs"]["folder"]) for e in ev if e["event"] == "stage_done" and "folder" in e["outputs"]
                   and e["stage"] == "process" and "session" in e]
        made[n] = {p.name.split("_processed-")[0]: p for p in folders if p.name.startswith(("a_", "b_"))}
        assert sorted(made[n]) == ["a_1400", "b_1410"], folders
        for folder in made[n].values():
            _started_where_it_ran(folder)
        said[n] = sorted(e["message"].split(" ->")[0] for e in ev if e["event"] == "message"
                         and not e["message"].startswith(("Processing", "done in")))
        last = [e for e in ev if e["event"] == "stage_done" and "captures" in e["outputs"]]
        assert not last or [Path(k).name for k in last[0]["outputs"]["captures"]][:2] == ["a_1400", "b_1410"]
    assert said[1] == said[2]
    for cap in made[1]:
        for name in ("finished/final.png", "linear/stack_linear.tif", "details/noise_linear.tif"):
            assert (made[1][cap] / name).read_bytes() == (made[2][cap] / name).read_bytes(), (cap, name)


def _started_where_it_ran(folder):
    """#1051: stage_times.json's start of the capture's processing is when its own process began it, not
    when its result came back: before its first file, and its time ending by its last one (to the second)."""
    import datetime as _dt
    rec = json.loads(layout.at(Path(folder), "stage_times.json").read_text(encoding="utf-8"))
    st = [s for s in rec["stages"] if s["stage"] == "process"][0]
    t0 = _dt.datetime.fromisoformat(st["started"]).timestamp()
    times = [p.stat().st_mtime for p in Path(folder).iterdir() if p.is_file() and p.name != "stage_times.json"]
    assert t0 <= min(times) + 1 and t0 + st["seconds"] <= max(times) + 2, (st, min(times) - t0, max(times) - t0)

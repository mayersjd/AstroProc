"""planetproc on the sample library's Jupiter: the finished picture shows the
belts as horizontal bands, its whole limb, and no bright rim with a dark ring inside it there (the
old sample had almost no fine detail, so the fit sharpened it hard and the limb rang into circles).

`python -m pytest tests/test_sample_jupiter.py`. Most of its time goes into whole runs of planetproc, so the checks
that can share one do (`processed`).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from scipy.signal import find_peaks

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
SAMPLES = TOOL.parent / "sample_data"
sys.path.insert(0, str(SAMPLES))
from run_samples import python_for  # noqa: E402
sys.path.insert(0, str(TOOL.parent / "astrocore"))
from astrocore import layout  # noqa: E402

SER = SAMPLES / "synthetic-sample" / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_.ser"     # made below


@pytest.fixture(scope="module", autouse=True)
def _sample_jupiter(tmp_path_factory):
    """The sample library's Jupiter, made for these tests: the library isn't kept in the repository (#336)."""
    global SER
    lib = tmp_path_factory.mktemp("sample") / "library"
    subprocess.run([python_for("deepskyproc"), str(SAMPLES / "make_sample_data.py"), "--out", str(lib), "--only",
                    "jupiter"], check=True, capture_output=True)
    SER = lib / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_.ser"


@pytest.fixture(scope="module")
def processed(tmp_path_factory) -> Path:
    """The sample capture processed once, with the sample's gear and site: the main result as without the two extras
    asked for, stacks at two more shares (#208) and the best quarter of the frames as a video (#210)."""
    out = tmp_path_factory.mktemp("processed") / "out"
    _run(out, "stack.keep_set=[25, 50]", 'stack.best_frames="25%"')
    return out


def _luminance(path: Path) -> np.ndarray:
    """A picture's luminance as a share of its brightest value."""
    lum = _tones(path)
    return lum / lum.max()


def _tones(path: Path) -> np.ndarray:
    """A picture's luminance as a share of full scale."""
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    x = img.astype(np.float64) / np.iinfo(img.dtype).max
    return x.mean(axis=2) if x.ndim == 3 else x


def _measure(lum: np.ndarray) -> dict:
    """{"belts": dark belts across the middle of the disc, "horizontal": how much more the brightness
    changes down the disc than across it, "rim": the brightest ring in the outer 25 % of the radius
    against the disc's middle (limb darkening keeps a clean limb below 1)}."""
    ys, xs = np.nonzero(lum > 0.15)
    cy, cx = ys.mean(), xs.mean()
    r = 0.5 * max(np.ptp(xs), np.ptp(ys))
    h = int(0.45 * r)
    box = lum[int(cy - h):int(cy + h), int(cx - h):int(cx + h)]
    rows = box.mean(axis=1)
    belts, _ = find_peaks(-rows / rows.mean(), prominence=0.15)
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    rr = np.hypot(yy - cy, xx - cx) / r
    prof = [lum[(rr >= a) & (rr < a + 0.05)].mean() for a in np.arange(0, 1.0, 0.05)]
    middle = float(np.median(prof[4:12]))
    return {"belts": len(belts), "horizontal": rows.std() / box.mean(axis=0).std(),
            "rim": max(prof[15:]) / middle, "limb": prof[18] / middle}


def test_sample_jupiter_has_horizontal_belts_and_no_limb_rings(processed):
    m = _measure(_luminance(layout.at(processed, "final.tif")))
    tones = _tones(layout.at(processed, "final.tif"))
    assert m["belts"] >= 2, m                 # the two equatorial belts at least
    assert m["horizontal"] > 4, m             # with the belts as dark as Jupiter's; 7 with the near-black ones before #1281
    assert m["rim"] < 1.15, m                 # the old sample: 1.54
    # #1281: a disc bright enough to look at, seen to its edge (before: 0.30, and 0.25 at the limb)
    middle = float(np.median(tones[tones > 0.1]))
    assert 0.42 <= middle <= 0.55, middle
    assert m["limb"] > 0.4, m


def _cut_short(ser: Path, dst: Path, keep: int) -> Path:
    """A copy of a SER that ends after `keep` frames, its header still giving the full count (#109)."""
    import struct
    data = ser.read_bytes()
    head = data[:178]
    _lu, color, _le, w, h, depth, _n = struct.unpack("<7i", head[14:42])
    frame = w * h * (3 if color in (100, 101) else 1) * (2 if depth > 8 else 1)
    dst.write_bytes(data[:178 + keep * frame])
    return dst


def test_a_capture_cut_short_is_stacked_with_a_warning(tmp_path):
    """A SER that ends before its header's frame count, as after a crash or a full disk (#109): the
    frames that are there are stacked, and the report and the log say the capture was cut short."""
    short = _cut_short(SER, tmp_path / "cut.ser", 14)
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(SAMPLES / "sample_gear.json"),
               ASTRO_SITE=str(SAMPLES / "sample_site.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(TOOL / "planetproc_main.py"), "file", str(short), "--out", str(out), "--overwrite"],
                       capture_output=True, text=True, env=env, cwd=str(TOOL))
    assert r.returncode == 0, r.stderr[-2000:]
    want = "capture cut short: 14 of 80 frames"
    report = json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))
    assert any(w.startswith(want) for w in report["warnings"]), report["warnings"]
    assert want in r.stdout + r.stderr


def _run(out: Path, *sets: str) -> dict:
    env = dict(os.environ, ASTRO_GEAR=str(SAMPLES / "sample_gear.json"),
               ASTRO_SITE=str(SAMPLES / "sample_site.json"), PYTHONUTF8="1")
    cmd = [sys.executable, str(TOOL / "planetproc_main.py"), "file", str(SER), "--out", str(out), "--overwrite"]
    for s in sets:
        cmd += ["--set", s]
    subprocess.run(cmd, check=True, capture_output=True, env=env, cwd=str(TOOL))
    return json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))


def _report(out: Path) -> dict:
    return json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))


def test_keep_set_stacks_each_share_with_a_comparison_sheet(processed):
    """stack.keep_set (#208): one stack and finish per share in keep/<share>pct/, keep_compare.jpg with
    them side by side, and the main result as it was."""
    rep = _report(processed)
    rows = rep["keep_set"]
    assert [r["share"] for r in rows] == [0.25, 0.5] and all(r["status"] == "ok" for r in rows), rows
    for r in rows:
        for f in ("finished/final.png", "finished/final.tif", "linear/stack_linear.tif", "details/preview.jpg"):
            assert (processed / r["folder"] / f).is_file(), (r, f)
    assert rows[1]["frames_contributing"] >= rows[0]["frames_contributing"]
    sheet = cv2.imread(str(processed / "details" / "keep_compare.jpg"))
    assert sheet is not None and sheet.shape[1] > 1.8 * sheet.shape[0]       # two pictures side by side
    assert str(processed / "details" / "keep_compare.jpg") in rep["images"]
    assert layout.at(processed, "final.png").is_file()


def test_one_keep_share_is_the_usual_single_stack(tmp_path, processed):
    """stack.keep_set with one share gives a single stack at that share, the same as the one at that share beside others."""
    one = _run(tmp_path / "one", "stack.keep_set=[25]")
    assert "keep_set" not in one and not (tmp_path / "one" / "keep").exists()
    assert not (tmp_path / "one" / "details" / "keep_compare.jpg").exists()
    assert one["stack"]["keep_fraction"] == 0.25 != _report(processed)["stack"]["keep_fraction"]
    beside = _report(processed)["keep_set"][0]
    assert one["stack"]["frames_contributing"] == beside["frames_contributing"]
    a = cv2.imread(str(layout.at(tmp_path / "one", "final.tif")), cv2.IMREAD_UNCHANGED)
    b = cv2.imread(str(layout.at(processed / beside["folder"], "final.tif")), cv2.IMREAD_UNCHANGED)
    assert a.shape == b.shape and np.abs(a.astype(int) - b.astype(int)).max() <= 1


@pytest.mark.parametrize("value, want", [([], []), ([10, "25%", 0.5, 10], [0.1, 0.25, 0.5]), ("50, 10", [0.1, 0.5])])
def test_keep_set_values(value, want):
    sys.path.insert(0, str(TOOL))
    from planetproc.config import keep_set
    assert keep_set(value) == want


@pytest.mark.parametrize("value", [[0], [150], ["lots"], {"a": 1}])
def test_bad_keep_set_is_named(value):
    sys.path.insert(0, str(TOOL))
    from planetproc.config import load_config
    with pytest.raises(ValueError, match="keep_set"):
        load_config(None, {"stack": {"keep_set": value}})


def test_best_frames_written_as_a_ser(processed):
    """stack.best_frames (#210): the best 25 % of the frames, cropped and centred on the planet, in time
    order beside the results as best_frames.ser; the sample has no frame times, so they are spread over
    the capture as for its other reports."""
    rep = _report(processed)
    assert rep["best_frames"] == {"file": "best_frames.ser", "frames": 20, "of": 80, "timestamps": True}, rep
    sys.path.insert(0, str(TOOL.parent / "astrocore"))
    from astrocore.lucky import sources
    src = sources.open_source(processed / "linear" / "best_frames.ser")
    t = src.timestamps()
    assert src.n_frames == 20 and src.width == src.height and src.bayer == "RGGB"
    assert t is not None and list(t) == sorted(t)
    fr = next(iter(src.iter_frames([0])))[1].astype(float)
    ys, xs = np.nonzero(fr > 0.3 * fr.max())
    assert abs(xs.mean() - src.width / 2) < 0.1 * src.width and abs(ys.mean() - src.height / 2) < 0.1 * src.height


@pytest.mark.thorough         # each push: astrocore/tests/test_sidebyside.py, and a run in test_derotate.py
def test_captures_side_by_side_give_the_same_results(tmp_path):
    """Two captures at a time (--workers 2, #948), each in a process of its own: the same pictures and log lines as
    one after the other, and both captures in the run's outputs, in the library's order."""
    import shutil
    day = tmp_path / "library" / "Jupiter" / "2026-01-10"
    day.mkdir(parents=True)
    names = ["2026-01-10-0300_0_", "2026-01-10-0900_0_"]                 # hours apart: not combined
    for name in names:
        shutil.copy(SER, day / f"{name}.ser")
    env = dict(os.environ, ASTRO_GEAR=str(SAMPLES / "sample_gear.json"), ASTRO_SITE=str(SAMPLES / "sample_site.json"),
               PYTHONUTF8="1")
    made, said = {}, {}
    for n in (1, 2):
        r = subprocess.run([sys.executable, str(TOOL / "planetproc_main.py"), "run", "--root", str(tmp_path / "library"),
                            "--output-dir", str(tmp_path / f"out{n}"), "--workers", str(n), "--json",
                            "--set", "general.use_horizons=false"], capture_output=True, text=True, env=env, cwd=str(TOOL))
        assert r.returncode == 0, r.stderr[-2000:]
        ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
        done = {e["capture"].split("/")[-1]: Path(e["output"]) for e in ev if e["event"] == "capture_done"}
        made[n] = {name: done[name] for name in names}
        for name in names:
            _started_where_it_ran(done[name])
        said[n] = sorted(e["message"].split(" ->")[0] for e in ev if e["event"] == "message"
                         and not e["message"].startswith(("Processing", "done in", "Gallery")))
        captures = [e["outputs"]["captures"] for e in ev if e["event"] == "run_done" and "captures" in e["outputs"]]
        assert not captures or [k.split("/")[-1] for k in captures[0]][:2] == names
    assert said[1] == said[2]
    for name in names:
        for pic in ("finished/final.png", "linear/stack_linear.tif", "details/noise_linear.tif"):
            assert (made[1][name] / pic).read_bytes() == (made[2][name] / pic).read_bytes(), (name, pic)


def test_a_library_given_as_a_relative_path_keeps_its_results(tmp_path):
    """#1452: `--root library` from the folder above it, whose results went into library/library/_processed."""
    import shutil
    day = tmp_path / "library" / "Jupiter" / "2026-01-10"
    day.mkdir(parents=True)
    shutil.copy(SER, day / SER.name)
    env = dict(os.environ, ASTRO_GEAR=str(SAMPLES / "sample_gear.json"), ASTRO_SITE=str(SAMPLES / "sample_site.json"),
               PYTHONUTF8="1")
    lib = tmp_path / "library"
    for root, cwd in (("library", tmp_path), ("Jupiter", lib)):                 # the library, and a folder in it
        r = subprocess.run([sys.executable, str(TOOL / "planetproc_main.py"), "run", "--root", root, "--review"],
                           capture_output=True, text=True, env=env, cwd=str(cwd))
        assert r.returncode == 3, r.stdout[-2000:] + r.stderr[-2000:]         # paused after the scan
        assert layout.at(lib / "_processed", "catalog.csv").is_file()
        assert sorted(p.name for p in lib.iterdir()) == ["Jupiter", "_processed"]
        assert not (lib / "Jupiter" / "_processed").exists()


def _started_where_it_ran(folder):
    """#1051: stage_times.json's start of the capture's processing is when its own process began it, not
    when its result came back: before its first file, and its time ending by its last one (to the second)."""
    import datetime as _dt
    rec = json.loads(layout.at(Path(folder), "stage_times.json").read_text(encoding="utf-8"))
    st = [s for s in rec["stages"] if s["stage"] == "process"][0]
    t0 = _dt.datetime.fromisoformat(st["started"]).timestamp()
    times = [p.stat().st_mtime for p in Path(folder).iterdir() if p.is_file() and p.name != "stage_times.json"]
    assert t0 <= min(times) + 1 and t0 + st["seconds"] <= max(times) + 2, (st, min(times) - t0, max(times) - t0)

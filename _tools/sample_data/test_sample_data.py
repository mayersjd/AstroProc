"""The sample library still builds, with the files the guide describes (several seconds) and without
the internet, and its DSLR raws read as the tools read them."""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "astrocore"))

EXPECTED = [
    "Jupiter/2026-01-10/2026-01-10-0300_0_.ser",
    "Moon/2026-05-26/moon_0200.ser",
    "Moon/2026-05-26/darks/dark_4ms.ser",
    "Moon/2026-05-26/flats/flat.ser",
    "Sun/2026-05-01/sun_1400.ser",
    "Sun/2026-05-01/darks/dark_4ms.ser",
    "Sun/2026-05-01/flats/flat.ser",
    "NGC 9999 - Sample Nebula/2026-01-15/Light_007.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Darks/Dark_002.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Flats/Flat_002.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Bias/Bias_002.fits",
    "Total Eclipse/2026-08-12/IMG_0001.DNG",
    "Total Eclipse/2026-08-12/IMG_0016.DNG",
    "Total Eclipse/2026-08-12/flats/IMG_0046.DNG",
    "Total Eclipse/2026-08-12/darks/IMG_0049.DNG",
    "Total Eclipse/2026-08-12/bias/IMG_0052.DNG",
    "C2020 F3 NEOWISE/2020-07-18/IMG_0001.DNG",
    "C2020 F3 NEOWISE/2020-07-18/IMG_0023.DNG",
    "C2020 F3 NEOWISE/2020-07-18/Darks/IMG_0024.DNG",
    "C2020 F3 NEOWISE/2020-07-18/Bias/IMG_0027.DNG",
    "C2020 F3 NEOWISE/2020-07-18/Flats/IMG_0030.DNG",
]


def test_sample_library_builds(tmp_path):
    lib = tmp_path / "library"
    subprocess.run([sys.executable, str(HERE / "make_sample_data.py"), "--out", str(lib)], check=True,
                   capture_output=True)
    for rel in EXPECTED:
        assert (lib / rel).is_file(), rel
    assert (tmp_path / "sample_gear.json").is_file() and (tmp_path / "sample_site.json").is_file()
    assert "not real photos" in (lib / "README.txt").read_text(encoding="utf-8")            # the folder says what it is (#1282)
    assert sum(f.stat().st_size for f in lib.rglob("*") if f.is_file()) < 120e6    # made on first use, not stored: a few tens of MB
    gear = json.loads((tmp_path / "sample_gear.json").read_text(encoding="utf-8"))
    assert {"Sample eclipse", "Sample 200 mm lens"} <= {s["name"] for s in gear["setups"]}
    site = json.loads((tmp_path / "sample_site.json").read_text(encoding="utf-8"))
    assert site["sites"][0]["name"].startswith("Royal Observatory") and "Reykjavik" in site["sites"][-1]["name"]


# Jupiter's reflectivity (I/F) along its central meridian in the R, V and B bands, the mean over each band of
# latitudes: Mendikoa et al. (2017), A&A 607, A72, table A1
MEASURED = {"EZ": ((-6, 6), (0.829, 0.880, 0.753)), "NEB": ((8, 16), (0.701, 0.692, 0.542)),
            "SEB": ((-18, -9), (0.670, 0.676, 0.538))}


def test_jupiters_belts_are_as_dark_as_measured():
    """#1281: the belts beside the Equatorial Zone, in each colour, against published reflectivities."""
    import cv2
    import make_sample_data as M
    r, n = 150.0, 400
    sky = M.jupiter_truth(M.JUP_T0, n, n, r)                      # B, G, R; the axis turned by its position angle
    look = M.jupiter_look(M.JUP_T0)
    turn = cv2.getRotationMatrix2D(((n - 1) / 2, (n - 1) / 2), -look.pole_pa, 1.0)
    upright = cv2.warpAffine(sky, turn, (n, n), flags=cv2.INTER_LINEAR)[..., ::-1]
    y = (n - 1) / 2 - np.arange(n)
    lat = np.degrees(np.arcsin(np.clip(y / (r * 0.935), -1, 1))) + look.tilt
    strip = upright[:, n // 2 - 25:n // 2 + 25].mean(axis=1)

    def band(name):
        lo, hi = MEASURED[name][0]
        return strip[(lat > lo) & (lat < hi)].mean(axis=0)
    for belt in ("NEB", "SEB"):
        got = band(belt) / band("EZ")
        want = np.array(MEASURED[belt][1]) / np.array(MEASURED["EZ"][1])
        assert np.all(np.abs(got - want) < 0.25), (belt, got, want)      # the map as a picture has it; 0.5 off with a power of 2.2
        assert got[0] > got[2] and want[0] > want[2], (belt, got)        # brown: darkest in blue


def test_dng_reads_as_a_camera_raw(tmp_path):
    """dng.py's files read through astrocore's raw readers (rawpy, exifread) exactly as written."""
    from dng import write_dng

    from astrocore import frames
    rng = np.random.default_rng(1)
    mosaic = np.clip(2048 + rng.normal(0, 7, (64, 96)), 0, 65535)
    mosaic[10:20, 30:40] = 15000
    when = dt.datetime(2026, 8, 12, 17, 49, 30, 250000)
    for compress in (True, False):
        p = tmp_path / f"IMG_{int(compress)}.DNG"
        write_dng(p, mosaic, when=when, exposure_s=1 / 250, iso=200, focal_mm=200, gps=(64.1417, -21.9266, 75.0),
                  compress=compress)
        img, meta = frames.read_mosaic(p)
        assert np.array_equal(img, np.rint(mosaic)) and meta["cfa"] == [[0, 1], [3, 2]]
        assert meta["black"] == [2048.0] * 4 and meta["white"] == 15000.0
        ex = frames.read_exif(p, gps=True)
        assert ex["timestamp"] == "2026-08-12T17:49:30.250" and ex["exposure_s"] == 0.004 and ex["iso"] == 200
        assert ex["camera"] == "Canon EOS Sample" and ex["focal_mm"] == 200
        assert abs(ex["gps"]["lat"] - 64.1417) < 1e-4 and abs(ex["gps"]["lon"] + 21.9266) < 1e-4


def test_a_sample_run_on_a_copy_uses_the_sample_gear_and_site():
    """run_samples.py --library <a copy elsewhere> still gives the tools sample_gear.json and sample_site.json
    from sample_data: beside the copy there are none, and astroplan stopped with "no gear setups yet"."""
    import run_samples
    env = run_samples.sample_env()
    here = Path(run_samples.__file__).resolve().parent
    assert Path(env["ASTRO_GEAR"]) == here / "sample_gear.json" and Path(env["ASTRO_GEAR"]).is_file()
    assert Path(env["ASTRO_SITE"]) == here / "sample_site.json" and Path(env["ASTRO_SITE"]).is_file()


def test_made_on_first_use_only_what_a_tool_uses(tmp_path):
    """The library isn't kept in the repository (#336): a tool's sample run makes only its own target, once, and
    a library made with an older recipe is made again, keeping the results of runs on it."""
    import make_sample_data as M
    lib = tmp_path / "library"

    def make(*args):
        return subprocess.run([sys.executable, str(HERE / "make_sample_data.py"), "--out", str(lib), *args],
                              check=True, capture_output=True, text=True).stdout

    make("--for", "lunarproc", "--if-missing")
    assert (lib / "Moon/2026-05-26/moon_0200.ser").is_file() and not (lib / "Sun").exists()
    assert M.made(lib) == {"moon"} and not (tmp_path / "sample_gear.json").exists()   # the gear file needs them all
    first = (lib / "Moon/2026-05-26/moon_0200.ser").stat().st_mtime_ns
    assert "already made" in make("--for", "lunarproc", "--if-missing")
    assert (lib / "Moon/2026-05-26/moon_0200.ser").stat().st_mtime_ns == first
    make("--only", "sun", "--if-missing")
    assert M.made(lib) == {"moon", "sun"} and (lib / "Moon").is_dir()
    (lib / "_processed" / "Moon").mkdir(parents=True)
    (lib / M.STAMP).write_text(json.dumps({"recipe": M.RECIPE - 1, "parts": ["moon", "sun"]}))
    make("--for", "lunarproc", "--if-missing")
    assert M.made(lib) == {"moon"} and not (lib / "Sun").exists() and (lib / "_processed" / "Moon").is_dir()


def test_the_sample_made_before_its_new_name_is_kept(tmp_path, monkeypatch):
    """#1282: `library` becomes `synthetic-sample`, results and all, so --compare still finds the runs before it."""
    import run_samples
    monkeypatch.setattr(run_samples, "HERE", tmp_path)
    old = tmp_path / "library"
    (old / "_processed").mkdir(parents=True)
    assert run_samples.library_folder() == tmp_path / "synthetic-sample" and old.is_dir()     # not known as ours: left alone
    (old / ".sample.json").write_text("{}")
    assert (run_samples.library_folder() / "_processed").is_dir() and not old.exists()
    old.mkdir()
    (old / ".sample.json").write_text("{}")
    assert run_samples.library_folder().is_dir() and old.is_dir()                             # never over the new one

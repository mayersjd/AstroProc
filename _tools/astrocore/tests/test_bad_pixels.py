"""Bad-pixel map (#205): hot and cold pixels and dead rows and columns from the darks (and the flat),
kept per camera, and used on a night with no darks."""
import copy
import csv
import json
from pathlib import Path

import numpy as np
import pytest

from astrocore import calibrate as C
from astrocore import readers as R
from astrocore.defaults import DEFAULTS
from astrocore import layout

CFA = [[0, 1], [3, 2]]
H, W = 96, 128
DEAD_COL, DEAD_ROW = 41, 70
COLD = [(10, 12), (33, 90), (80, 21)]
HOT = [(20, 30), (55, 101)]


def cs(**kw):
    return {**DEFAULTS["calibrate"], **kw}


def thermal(seed=1):
    """A master dark's signal (bias off): small dark current and noise, hot pixels, cold pixels
    and one dead column that reads far below the rest."""
    rng = np.random.default_rng(seed)
    d = rng.normal(5.0, 1.0, (H, W)).astype(np.float32)
    for y, x in HOT:
        d[y, x] = 400.0
    for y, x in COLD:
        d[y, x] = -60.0
    d[:, DEAD_COL] = -80.0
    return d


def flat(seed=2):
    """A master flat: vignetting, a dust shadow (wide, 20 % deep) and three cold pixels."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:H, :W]
    f = 1.0 - 0.3 * (((yy - H / 2) / H) ** 2 + ((xx - W / 2) / W) ** 2)
    f *= 1 - 0.2 * np.exp(-(((yy - 50) ** 2 + (xx - 60) ** 2) / (2 * 6.0 ** 2)))
    f = (f + rng.normal(0, 0.005, f.shape)).astype(np.float32)
    for y, x in COLD:
        f[y, x] *= 0.2
    return f


def test_dark_finds_hot_cold_and_the_dead_column():
    bp = C.bad_pixel_map(CFA, cs(), thermal=thermal())
    m = bp["map"]
    assert bp["cols"] == [DEAD_COL] and bp["rows"] == []
    assert all(m[y, x] for y, x in HOT + COLD)
    assert m[:, DEAD_COL].all()
    assert bp["hot"] == len(HOT)
    assert bp["cold"] == len(COLD) + H                   # the dead column's pixels are cold too
    others = m.copy()
    others[:, DEAD_COL] = False
    for y, x in HOT + COLD:
        others[y, x] = False
    assert not others.any(), "nothing else is marked"


def test_dead_row_is_found():
    d = thermal()
    d[DEAD_ROW, :] = -70.0
    bp = C.bad_pixel_map(CFA, cs(), thermal=d)
    assert bp["rows"] == [DEAD_ROW] and bp["cols"] == [DEAD_COL]
    assert bp["map"][DEAD_ROW].all()


def test_flat_finds_cold_pixels_not_the_dust_shadow():
    cold = C.cold_from_flat(flat(), CFA, 0.5)
    assert sorted(zip(*np.nonzero(cold), strict=True)) == sorted(COLD)
    bp = C.bad_pixel_map(CFA, cs(cold_flat_level=0), flat=flat())
    assert not bp["map"].any(), "cold_flat_level 0 switches the flat test off"


def test_dead_column_repaired_from_its_neighbours():
    rng = np.random.default_rng(5)
    img = (1000 + rng.normal(0, 5, (H, W))).astype(np.float32)
    img[:, DEAD_COL] = 0.0
    for y, x in COLD:
        img[y, x] = 0.0
    bad = C.bad_pixel_map(CFA, cs(), thermal=thermal())["map"]
    C.fix_hot(img, bad, CFA)
    assert abs(float(img[:, DEAD_COL].mean()) - 1000) < 5
    assert all(abs(float(img[y, x]) - 1000) < 25 for y, x in COLD)


def test_stored_map_newest_darks_win(tmp_path):
    a = C.bad_pixel_map(CFA, cs(), thermal=thermal())
    assert C.store_bad_map(tmp_path, "Test camera", a, "2026-11-02", "darks A") is not None
    b = {**a, "map": np.zeros_like(a["map"]), "hot": 0, "cold": 0, "rows": [], "cols": []}
    assert C.store_bad_map(tmp_path, "Test camera", b, "2026-10-01", "darks B") is None, "older darks don't replace"
    m, info = C.load_bad_map(tmp_path, "Test camera", (H, W))
    assert m[:, DEAD_COL].all() and info["date"] == "2026-11-02" and info["cols"] == [DEAD_COL]
    assert C.load_bad_map(tmp_path, "Test camera", (H + 2, W)) is None, "another sensor size has no map"
    assert C.load_bad_map(tmp_path, "Other camera", (H, W)) is None
    assert C.store_bad_map(tmp_path, "Test camera", b, "2026-12-01", "darks C") is not None
    assert not C.load_bad_map(tmp_path, "Test camera", (H, W))[0].any()


def test_describe():
    assert C.describe_bad({"hot": 2, "cold": 3, "rows": [], "cols": [41]}) == "2 hot, 3 cold, dead column 41"


# ---------------------------------------------------------------- the calibrate stage, two nights

class Rep:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(msg)

    warning = info

    def progress(self, *a, **k):
        pass


def _write(path, img, kind):
    R.write_fits(path, img, {"EXPTIME": 60.0, "DATE-OBS": "2026-11-02T22:00:00", "BAYERPAT": "RGGB",
                             "IMAGETYP": kind, "INSTRUME": "Test camera"})


def _night(root: Path, name: str, with_dark: bool, rng) -> Path:
    out = root / name
    out.mkdir(parents=True)
    raw = root / f"{name}_raw"
    raw.mkdir()
    sets, row = [], {"group": "g1", "frames": "3", "camera": "Test camera", "bias": "none", "dark": "none",
                     "dark_scale": "", "flat": "none", "flat_dark": "none", "flat_bias": "none"}
    if with_dark:
        files = []
        for i in range(5):
            img = 500 + thermal(10 + i) + rng.normal(0, 1, (H, W))
            img[:, DEAD_COL] = 0
            p = raw / f"dark_{i}.fits"
            _write(p, img, "Dark Frame")
            files.append(str(p))
        sets.append({"id": "night/dark", "files": files, "source": "night", "camera": "Test camera",
                     "date": "2026-11-02"})
        row["dark"] = "night/dark"
    lights = []
    for i in range(3):
        img = (1500 + rng.normal(0, 10, (H, W))).clip(0, 65535)
        img[:, DEAD_COL] = 0
        p = raw / f"light_{i}.fits"
        _write(p, img, "Light Frame")
        lights.append(str(p))
    with open(out / "calibration_plan.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        w.writeheader()
        w.writerow(row)
    (out / "calibration_sets.json").write_text(json.dumps({"sets": sets}), encoding="utf-8")
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "group", "cls"])
        w.writeheader()
        for p in lights:
            w.writerow({"path": p, "group": "g1", "cls": "light"})
    return out


def test_a_night_without_darks_uses_the_cameras_stored_map(tmp_path):
    R.install()
    rng = np.random.default_rng(9)
    lib = tmp_path / "lib"
    settings = copy.deepcopy(DEFAULTS)
    settings["calibrate"]["workers"] = 1
    settings["calibrate"]["hot_from_lights"] = False

    n1 = _night(tmp_path, "night1", True, rng)
    s1 = C.run_calibrate(n1, lib, settings, reporter=Rep())
    g1 = json.loads(layout.at(n1, "calibration/calibration.json").read_text())["groups"]["g1"]
    assert g1["bad_pixels"]["from"] == "this night's dark"
    assert g1["bad_pixels"]["cols"] == [DEAD_COL]
    assert s1["groups"]["g1"]["bad_pixels"] == "this night's dark"
    maps = Path(s1["outputs"]["bad_pixel_maps"])
    assert (maps / f"Test_camera_{H}x{W}.npy").exists()

    n2 = _night(tmp_path, "night2", False, rng)
    rep = Rep()
    s2 = C.run_calibrate(n2, lib, settings, reporter=rep)
    g2 = json.loads(layout.at(n2, "calibration/calibration.json").read_text())["groups"]["g1"]
    assert g2["bad_pixels"]["from"] == "stored map for Test camera (darks of 2026-11-02)"
    assert g2["bad_pixels"]["cols"] == [DEAD_COL]
    assert any("stored map for Test camera" in n for n in g2["notes"])
    assert any("stored map for Test camera" in line for line in rep.lines), "the report says which map"
    assert s2["groups"]["g1"]["bad_pixels"].startswith("stored map")

    calib = C.Calibrator(layout.at(n2, "calibration"))
    from astrocore import frames as F
    m, meta = F.read_mosaic(tmp_path / "night2_raw" / "light_0.fits")
    img, _ = calib.apply(m, "g1", meta)
    assert abs(float(img[:, DEAD_COL].mean()) - float(np.median(img))) < 10, "the dead column is filled"


def test_no_stored_map_when_switched_off(tmp_path):
    R.install()
    rng = np.random.default_rng(4)
    settings = copy.deepcopy(DEFAULTS)
    settings["calibrate"].update(workers=1, hot_from_lights=False, keep_bad_pixel_maps=False)
    n1 = _night(tmp_path, "night1", True, rng)
    s1 = C.run_calibrate(n1, tmp_path / "lib", settings, reporter=Rep())
    assert not Path(s1["outputs"]["bad_pixel_maps"]).exists()
    g1 = json.loads(layout.at(n1, "calibration/calibration.json").read_text())["groups"]["g1"]
    assert g1["bad_pixels"]["map"] is None and g1["bad_pixels"]["cols"] == [DEAD_COL]


# ---------------------------------------------------------------- hot pixels that the dark doesn't have (#1594)

def star_night(cfa, fwhm, shift=0.0, sensitivity=(1.0, 1.0, 1.0, 1.0), frames=9, stars=60, hot=40):
    """Lights of one field: stars from faint to full, hot pixels that stay put, and how far the frames were moved apart.
    (the frames, where the hot pixels are, where a star's light is)"""
    h, w = 400, 600
    rng, s = np.random.default_rng(1), fwhm / 2.355
    yy, xx = np.mgrid[:h, :w]
    sx, sy, flux = rng.uniform(8, w - 8, stars), rng.uniform(8, h - 8, stars), 10 ** rng.uniform(2.2, 4.3, stars)
    hy, hx, hv = rng.integers(6, h - 6, hot), rng.integers(6, w - 6, hot), rng.uniform(1500, 60000, hot)
    sens = np.asarray(sensitivity)[np.tile(np.asarray(cfa), (h // 2, w // 2))]
    out = []
    for _ in range(frames):
        dx, dy = rng.uniform(-shift, shift, 2) + rng.normal(0, 0.15, 2)
        img = np.zeros((h, w))
        for x, y, f in zip(sx + dx, sy + dy, flux, strict=True):
            box = slice(max(0, int(y) - 15), int(y) + 16), slice(max(0, int(x) - 15), int(x) + 16)
            img[box] += f * np.exp(-0.5 * ((yy[box] - y) ** 2 + (xx[box] - x) ** 2) / s ** 2)
        img = img * sens + 300 + rng.normal(0, 20, img.shape)
        img[hy, hx] += hv
        out.append(img.clip(0, 65535).astype(np.float32))
    mark, near = np.zeros((h, w), bool), np.zeros((h, w), bool)
    mark[hy, hx] = True
    for x, y in zip(sx, sy, strict=True):
        near |= np.hypot(xx - x, yy - y) < 3 * fwhm
    return out, mark, near


MONO = [[1, 1], [1, 1]]


@pytest.mark.parametrize("cfa, sensitivity", [(MONO, (1, 1, 1, 1)), (CFA, (0.6, 1, 0.7, 1)), (CFA, (0.3, 1, 0.35, 1)), (CFA, (1, 0.03, 0.02, 0.03))],
                         ids=["mono", "colour", "colour, mostly green", "colour with an H-alpha filter"])
@pytest.mark.parametrize("fwhm", [1.2, 2.0, 3.0, 4.5])
@pytest.mark.parametrize("shift", [0.0, 4.0])
def test_lone_pixels_are_hot_and_stars_are_not(cfa, sensitivity, fwhm, shift):
    lights, hot, near = star_night(cfa, fwhm, shift, sensitivity)
    known = np.zeros(hot.shape, bool)
    med, low = np.median(lights, axis=0), np.sort(lights, axis=0)[1]
    lone = C.lone_pixels(med, low, cfa, known, 8.0)
    assert not (lone & ~hot).any(), "no star is taken for a hot pixel"
    if shift == 0 and sensitivity[1] == 1:                          # not dithered, and the stars show their width
        assert lone[hot & ~near].mean() > 0.9
        known[hot] = True
        assert not C.lone_pixels(med, low, cfa, known, 8.0).any(), "what the dark has isn't found again"


@pytest.mark.parametrize("cfa, sensitivity", [(MONO, (1, 1, 1, 1)), (CFA, (0.6, 1, 0.7, 1)), (CFA, (0.3, 1, 0.35, 1))], ids=["mono", "colour", "colour, mostly green"])
@pytest.mark.parametrize("fwhm", [1.2, 1.6, 2.5, 3.5, 5.0])
@pytest.mark.parametrize("shift", [0.0, 0.7, 4.0])
def test_with_no_dark_the_centres_of_stars_stay(tmp_path, monkeypatch, cfa, sensitivity, fwhm, shift):
    """Any pixel above its neighbours of the same colour was hot, as a star's centre is when the stars don't move (#1617)."""
    lights, hot, near = star_night(cfa, fwhm, shift, sensitivity)
    monkeypatch.setattr(C._frames, "read_mosaic", lambda p: (lights[int(p.name)], {}))
    found = C.hot_from_lights([str(tmp_path / str(i)) for i in range(len(lights))], lambda m, meta: m, cfa, 8.0)
    assert not (found & ~hot).any(), "no star loses a pixel"
    assert found[hot & ~near].mean() > 0.9


def test_a_night_gets_the_hot_pixels_its_dark_lacks(tmp_path):
    """The dark is older than some of the camera's hot pixels: at the same place in every photo of a night that wasn't
    dithered, they aren't outliers to the stacking either."""
    R.install()
    out = _night(tmp_path, "night", True, np.random.default_rng(3))
    lights, hot, near = star_night(CFA, 2.5)
    paths = [r["path"] for r in csv.DictReader(open(layout.at(out, "manifest.csv"), encoding="utf-8"))]
    raw = Path(paths[0]).parent
    dark = [raw / f"dark_{i}.fits" for i in range(5)]
    rng = np.random.default_rng(4)
    for p in dark:
        _write(p, 200 + rng.normal(0, 5, hot.shape).astype(np.float32), "Dark Frame")
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "group", "cls"])
        w.writeheader()
        for i, img in enumerate(lights):
            _write(raw / f"light_{i}.fits", img, "Light Frame")
            w.writerow({"path": str(raw / f"light_{i}.fits"), "group": "g1", "cls": "light"})
    found = {}
    for on in (True, False):
        s = copy.deepcopy(DEFAULTS)
        s["calibrate"].update(workers=1, hot_from_lights=on)
        rep = Rep()
        C.run_calibrate(out, tmp_path / f"lib{on}", s, reporter=rep)
        g = json.loads(layout.at(out, "calibration/calibration.json").read_text())["groups"]["g1"]
        found[on] = np.load(g["hot"]).astype(bool)
        assert ("from_lights" in g["bad_pixels"]) is on and any("that the dark doesn't have" in n for n in g["notes"]) is on
    assert not found[False].any()
    assert found[True][hot & ~near].mean() > 0.9 and not (found[True] & ~hot).any()

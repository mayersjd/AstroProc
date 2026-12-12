"""Bad-pixel map (#205): hot and cold pixels and dead rows and columns from the darks (and the flat),
kept per camera, and used on a night with no darks."""
import copy
import csv
import json
from pathlib import Path

import numpy as np

from astrocore import calibrate as C
from astrocore import readers as R
from astrocore.defaults import DEFAULTS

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
    g1 = json.loads((n1 / "calibration" / "calibration.json").read_text())["groups"]["g1"]
    assert g1["bad_pixels"]["from"] == "this night's dark"
    assert g1["bad_pixels"]["cols"] == [DEAD_COL]
    assert s1["groups"]["g1"]["bad_pixels"] == "this night's dark"
    maps = Path(s1["outputs"]["bad_pixel_maps"])
    assert (maps / f"Test_camera_{H}x{W}.npy").exists()

    n2 = _night(tmp_path, "night2", False, rng)
    rep = Rep()
    s2 = C.run_calibrate(n2, lib, settings, reporter=rep)
    g2 = json.loads((n2 / "calibration" / "calibration.json").read_text())["groups"]["g1"]
    assert g2["bad_pixels"]["from"] == "stored map for Test camera (darks of 2026-11-02)"
    assert g2["bad_pixels"]["cols"] == [DEAD_COL]
    assert any("stored map for Test camera" in n for n in g2["notes"])
    assert any("stored map for Test camera" in line for line in rep.lines), "the report says which map"
    assert s2["groups"]["g1"]["bad_pixels"].startswith("stored map")

    calib = C.Calibrator(n2 / "calibration")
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
    g1 = json.loads((n1 / "calibration" / "calibration.json").read_text())["groups"]["g1"]
    assert g1["bad_pixels"]["map"] is None and g1["bad_pixels"]["cols"] == [DEAD_COL]

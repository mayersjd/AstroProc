"""Synthetic flat (#330, astrocore.synthflat, calibrate.synthetic_flat): the vignetting fitted to the lights'
own sky, its gradient left out, refused when there is nothing to correct or the sky is too uneven, and the
calibrate stage marking it approximate."""
from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import numpy as np

from astrocore import calibrate as C
from astrocore import readers as R
from astrocore import synthflat as S
from astrocore.defaults import DEFAULTS
from astrocore import layout

CFA = [[0, 1], [3, 2]]
H, W = 400, 600


def _vignetting(h=H, w=W, k=0.25, cx=0.05, cy=-0.03):
    """A smooth fall-off toward the corners, its centre a little off the middle (about 45 % at the corners)."""
    yy, xx = np.mgrid[0:h, 0:w]
    u, v = (xx + 0.5 - w / 2) / (w / 2), (yy + 0.5 - h / 2) / (w / 2)
    vig = (1 / (1 + k * ((u - cx) ** 2 + (v - cy) ** 2))) ** 2
    return vig / vig.max(), u, v


def _frames(n=8, k=0.25, gradient=0.1, blob=0.0, seed=0):
    """n frames of sky (with a gradient) under the vignetting, with stars at random places (dithering)
    and, with `blob`, a bright nebula covering much of the field."""
    vig, u, v = _vignetting(k=k)
    out = {}
    for i in range(n):
        rng = np.random.default_rng(seed + i)
        sky = 1000 * (1 + gradient * u + 0.05 * v)
        if blob:
            sky = sky * (1 + blob * np.exp(-((u - 0.3) ** 2 + v ** 2) / 0.15))
        img = sky * vig + rng.normal(0, 8, (H, W))
        for _ in range(150):
            x, y = rng.integers(5, W - 5), rng.integers(5, H - 5)
            img[y - 2:y + 3, x - 2:x + 3] += rng.uniform(500, 5000)
        out[f"f{i}"] = img.astype(np.float32)
    return out


def _build(store):
    return S.build(list(store), lambda m, meta: m, lambda p: (store[p.name], {"cfa": CFA}))


def test_the_vignetting_is_recovered_and_the_gradient_left_out():
    flat, info = _build(_frames())
    true, _, _ = _vignetting()
    assert info["used"] and info["frames"] == 8
    assert flat.shape == (H, W) and flat.dtype == np.float32
    assert float(np.abs(flat / true - 1).max()) < 0.03, "within 3 % everywhere, though the sky has a 10 % gradient"
    assert 0.35 < info["corner_fall"] < 0.6
    for c in ("0", "1", "2"):
        assert abs(info["fits"][c]["centre"][0] - 0.05) <= 0.05


def test_nothing_to_correct():
    flat, info = _build(_frames(k=0.002))
    assert flat is None and not info["used"]
    assert "almost no vignetting" in info["why"]


def test_too_uneven_a_sky_is_not_trusted():
    flat, info = _build(_frames(blob=4.0))
    assert flat is None and not info["used"]
    assert "too uneven" in info["why"] or "too strong" in info["why"]


def test_too_few_lights():
    store = _frames(n=2)
    flat, info = _build(store)
    assert flat is None and "only 2 lights" in info["why"]


# ---------------------------------------------------------------- the calibrate stage

class Rep:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(msg)

    warning = info

    def progress(self, *a, **k):
        pass


def _night(root: Path, store: dict) -> Path:
    out, raw = root / "night", root / "raw"
    out.mkdir()
    raw.mkdir()
    lights = []
    for name, img in store.items():
        p = raw / f"{name}.fits"
        R.write_fits(p, (img + 500).clip(0, 65535), {"EXPTIME": 60.0, "DATE-OBS": "2026-11-02T22:00:00",
                                                       "BAYERPAT": "RGGB", "IMAGETYP": "Light Frame",
                                                       "INSTRUME": "Test camera"})
        lights.append(str(p))
    row = {"group": "g1", "frames": str(len(lights)), "camera": "Test camera", "bias": "none", "dark": "none",
           "dark_scale": "", "flat": "none", "flat_dark": "none", "flat_bias": "none"}
    with open(out / "calibration_plan.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        w.writeheader()
        w.writerow(row)
    (out / "calibration_sets.json").write_text(json.dumps({"sets": []}), encoding="utf-8")
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "group", "cls"])
        w.writeheader()
        for p in lights:
            w.writerow({"path": p, "group": "g1", "cls": "light"})
    return out


def _settings(on: bool) -> dict:
    s = copy.deepcopy(DEFAULTS)
    s["calibrate"].update(workers=1, hot_from_lights=False, keep_bad_pixel_maps=False, synthetic_flat=on)
    return s


def test_calibrate_uses_it_and_says_it_is_approximate(tmp_path):
    R.install()
    out = _night(tmp_path, _frames(n=6))
    rep = Rep()
    s = C.run_calibrate(out, tmp_path / "lib", _settings(True), reporter=rep)
    g = json.loads(layout.at(out, "calibration/calibration.json").read_text())["groups"]["g1"]
    assert g["flat"] and g["flat"].endswith("flat_synthetic_g1.npy")
    assert g["synthetic_flat"]["used"]
    assert any(n.startswith("synthetic flat (approximate)") for n in g["notes"])
    assert any("flat synthetic (approximate)" in line for line in rep.lines)
    assert s["groups"]["g1"]["synthetic_flat"] and s["groups"]["g1"]["flat"]
    assert layout.at(out, "calibration/previews/flat_synthetic_g1.png").exists()

    from astrocore import frames as F
    from astrocore import stack as ST
    m, meta = F.read_mosaic(tmp_path / "raw" / "f0.fits")
    img, mask = C.Calibrator(layout.at(out, "calibration")).apply(m, "g1", meta)
    assert mask is not None and mask.all()
    centre = float(np.median(img[H // 2 - 20:H // 2 + 20, W // 2 - 20:W // 2 + 20]))
    corner = float(np.median(img[:40, :40]))
    assert corner > 0.8 * centre, "the corners brought up to the middle's level (the gradient stays)"
    assert ST.flat_kind(layout.at(out, "calibration"), "g1") == "synthetic"


def test_off_by_default(tmp_path):
    R.install()
    assert DEFAULTS["calibrate"]["synthetic_flat"] is False
    out = _night(tmp_path, _frames(n=4))
    C.run_calibrate(out, tmp_path / "lib", _settings(False), reporter=Rep())
    g = json.loads(layout.at(out, "calibration/calibration.json").read_text())["groups"]["g1"]
    assert g["flat"] is None and "no flat" in g["notes"] and "synthetic_flat" not in g
    from astrocore import stack as ST
    assert ST.flat_kind(layout.at(out, "calibration"), "g1") == "none"

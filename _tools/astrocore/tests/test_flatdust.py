"""Dust that a flat from another session has and the lights don't (astrocore.flatdust, calibrate.flat_dust)."""
import copy
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import calibrate as C  # noqa: E402
from astrocore import flatdust as D  # noqa: E402
from astrocore import readers as R  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402
from astrocore import layout  # noqa: E402

H, W, SKY = 800, 1200, 400.0
YY, XX = np.mgrid[:H, :W].astype(np.float32)
# x, y, radius, depth: three shadows in the flat; the lights have only the second, and one of their own
DUST = [(300, 200, 26, 0.05), (850, 300, 30, 0.04), (620, 610, 24, 0.03)]
NEW = (950, 640, 26, 0.04)


def shadow(spots):
    out = np.ones((H, W), np.float32)
    for x, y, r, depth in spots:
        out *= 1 - depth / (1 + np.exp(np.minimum((np.hypot(XX - x, YY - y) - r) / 2.5, 60)))
    return out


def vignetting():
    r2 = ((XX - W / 2) ** 2 + (YY - H / 2) ** 2) / ((W / 2) ** 2 + (H / 2) ** 2)
    return (1 - 0.45 * r2).astype(np.float32)


def grain():
    """The pixels' own differences, 1 %: a real flat has them and they must stay."""
    return 1 + 0.01 * np.random.default_rng(7).standard_normal((H, W)).astype(np.float32)


def lights(n=8, dust=(DUST[1], NEW), drift=9, seed=1, nebula=0.0):
    """Lights without a flat: vignetting, dust, stars that drift, a gradient, a nebula, noise."""
    rng = np.random.default_rng(seed)
    sx, sy, f = rng.uniform(20, W - 20, 150), rng.uniform(20, H - 20, 150), 300 * (rng.pareto(1.5, 150) + 1)
    out = []
    for i in range(n):
        img = SKY * (1 + 0.1 * XX / W)
        img = img + nebula * SKY * np.exp(-((XX - 250 - drift * i) ** 2 + (YY - 260) ** 2) / (2 * 120 ** 2))
        for x, y, p in zip(sx + drift * i, sy + 0.4 * drift * i, f, strict=True):
            if 12 < x < W - 12 and 12 < y < H - 12:
                a, b = int(x), int(y)
                sl = np.s_[b - 10:b + 11, a - 10:a + 11]
                img[sl] += p * np.exp(-((XX[sl] - x) ** 2 + (YY[sl] - y) ** 2) / (2 * 2.0 ** 2))
        img = img * vignetting() * shadow(dust) * grain()
        out.append((img + rng.normal(0, 12, img.shape)).astype(np.float32))
    return out


def repair(flat, frames):
    return D.repair(flat, [str(i) for i in range(len(frames))], lambda m, meta: m, lambda p: (frames[int(str(p))], {}))


def test_only_the_dust_that_is_gone_is_filled():
    flat = vignetting() * shadow(DUST) * grain()
    new, got = repair(flat, lights())
    assert (got["spots"], got["filled"], got["kept"], got["unsure"]) == (3, 2, 1, 0), got
    want = vignetting() * shadow([DUST[1]]) * grain()                   # one shadow, the vignetting, the pixels
    err = np.abs(new / want - 1)
    assert np.percentile(err, 99.9) < 0.006 and err.max() < 0.02
    far = np.min([np.hypot(XX - x, YY - y) / r for x, y, r, _ in (DUST[0], DUST[2])], axis=0) > 4
    assert np.array_equal(new[far], flat[far])                         # nothing else is touched
    by = {r["where"]: r for r in got["list"]}
    assert by["top-left"]["share"] < 0.25 and by["middle-right"]["share"] > 0.8


def test_a_nebula_over_the_spot_leaves_it_undecided():
    """A nebula over the first shadow hides whether the lights have it: that one stays as it is."""
    flat = vignetting() * shadow(DUST) * grain()
    _new, got = repair(flat, lights(nebula=0.6))
    by = {(r["x"] < 0.4, r["y"] > 0.6): r for r in got["list"]}
    assert not by[(True, False)]["filled"] and by[(False, True)]["filled"] and got["unsure"] == 1, got


def test_dust_still_there_and_unsure_cases_change_nothing():
    flat = vignetting() * shadow(DUST) * grain()
    new, got = repair(flat, lights(dust=DUST))
    assert new is None and got["kept"] == 3 and got["why"] == "the lights have the flat's dust"
    new, got = repair(flat, lights(n=2))
    assert new is None and got["unsure"] == 3 and "fewer than 3" in got["why"]
    noisy = [f + np.random.default_rng(i).normal(0, 1500, f.shape).astype(np.float32) for i, f in enumerate(lights(n=3))]
    new, got = repair(flat, noisy)
    assert new is None and got["unsure"] >= 2 and got["filled"] == 0
    new, got = repair(vignetting() * grain(), lights())
    assert new is None and got["spots"] == 0


def test_dust_at_the_edge_of_the_field():
    edge = (1130, 420, 26, 0.05)
    flat = vignetting() * shadow([edge]) * grain()
    new, got = repair(flat, lights(dust=()))
    assert got["filled"] == 1, got
    assert np.abs(new / (vignetting() * grain()) - 1)[:, :1180].max() < 0.02


# ---- in the calibrate stage

class Rep:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(msg)

    warning = info

    def progress(self, *a, **k):
        pass


def _night(root, source, date="2023-03-01", bias=True, groups=("g1",)):
    """A run folder after the inventory: six lights, and a flat set from this session or from the library. The
    lights are in every one of `groups`."""
    R.install()
    out, raw = root / "night", root / "raw"
    out.mkdir()
    raw.mkdir()
    rng = np.random.default_rng(11)

    def fits(name, img, kind, exposure):
        p = raw / name
        R.write_fits(p, (img + 500).clip(0, 65535), {"EXPTIME": exposure, "DATE-OBS": "2026-11-02T22:00:00",
                                                       "BAYERPAT": "RGGB", "IMAGETYP": kind, "INSTRUME": "Test camera"})
        return str(p)
    paths = [fits(f"l{i}.fits", f, "Light Frame", 60.0) for i, f in enumerate(lights(n=6))]
    base = 30000 * vignetting() * shadow(DUST) * grain()
    flats = [fits(f"f{i}.fits", base + rng.normal(0, 60, base.shape), "Flat Field", 0.01) for i in range(4)]
    biases = [fits(f"b{i}.fits", rng.normal(0, 3, base.shape), "Bias Frame", 0.0001) for i in range(4)]
    b = "B" if bias else "none"
    row = {"group": "g1", "frames": "6", "camera": "Test camera", "bias": b, "dark": "none", "dark_scale": "",
           "flat": "F", "flat_dark": "none", "flat_bias": b}
    with open(out / "calibration_plan.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        w.writeheader()
        w.writerows({**row, "group": g} for g in groups)
    (out / "calibration_sets.json").write_text(json.dumps({"sets": [
        {"id": "F", "kind": "flat", "camera": "Test camera", "iso": 0, "exposure_s": 0.01, "files": flats, "date": date,
         "source": source},
        {"id": "B", "kind": "bias", "camera": "Test camera", "iso": 0, "exposure_s": 0.0001, "files": biases,
         "date": date, "source": "session"}]}), encoding="utf-8")
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "group", "cls"])
        w.writeheader()
        w.writerows({"path": p, "group": g, "cls": "light"} for g in groups for p in paths)
    return out


def _run(tmp_path, source="library", bias=True, groups=("g1",), **calibrate):
    s = copy.deepcopy(DEFAULTS)
    s["calibrate"].update(workers=1, hot_from_lights=False, keep_bad_pixel_maps=False, cold_flat_level=0, **calibrate)
    rep = Rep()
    out = _night(tmp_path, source, bias=bias, groups=groups)
    C.run_calibrate(out, tmp_path / "library", s, rep)
    return json.loads(layout.at(out, "calibration/calibration.json").read_text(encoding="utf-8")), rep, out


def test_a_library_flat_is_repaired_for_the_group(tmp_path):
    index, rep, out = _run(tmp_path)
    g = index["groups"]["g1"]
    assert g["flat_dust"]["filled"] == 2 and g["flat"].endswith("flat_dust_g1.npy")
    master = index["masters"]["F"]["file"]
    assert g["flat_master"] == master and not np.array_equal(np.load(master), np.load(g["flat"]))
    assert any("2 of its 3 dust shadows are not in the lights: filled in" in line for line in rep.lines)
    assert any("filled in" in n for n in g["notes"])
    # the calibrated light is even where the flat's dust was, and still darker at its own new dust
    from astrocore import frames as F
    light = next((tmp_path / "raw").glob("l3.fits"))
    m, meta = F.read_mosaic(light)
    img, _ = C.Calibrator(layout.at(out, "calibration")).apply(m, "g1", meta)

    def dip(x, y, r, _depth):
        d = np.hypot(XX - x, YY - y)
        return float(np.median(img[d < 0.7 * r]) / np.median(img[(d > 1.8 * r) & (d < 2.6 * r)]) - 1)
    assert abs(dip(*DUST[0])) < 0.012 and abs(dip(*DUST[2])) < 0.012 and dip(*NEW) < -0.02


def test_without_a_black_level_nothing_is_judged(tmp_path):
    """With the camera's offset still in them, the lights' shadows look shallower than they are."""
    index, rep, _out = _run(tmp_path, bias=False)
    g = index["groups"]["g1"]
    assert g["flat_dust"]["filled"] == 0 and "black level" in g["flat_dust"]["why"] and "flat_master" not in g


@pytest.mark.parametrize("source,setting", [("session", True), ("library", False)])
def test_this_sessions_flats_and_the_setting(tmp_path, source, setting):
    index, _rep, _out = _run(tmp_path, source, flat_dust=setting)
    g = index["groups"]["g1"]
    assert "flat_dust" not in g and "flat_master" not in g and g["flat"] == index["masters"]["F"]["file"]


def test_groups_with_the_same_flat_look_for_its_dust_once(tmp_path, monkeypatch):
    looked = []
    find = D.flat_shadows
    monkeypatch.setattr(D, "flat_shadows", lambda flat: looked.append(1) or find(flat))
    index, _rep, _out = _run(tmp_path, groups=("g1", "g2"))
    g1, g2 = index["groups"]["g1"], index["groups"]["g2"]
    assert len(looked) == 1 and g1["flat_dust"] == g2["flat_dust"] and g1["flat_dust"]["filled"] == 2
    np.testing.assert_array_equal(np.load(g1["flat"]), np.load(g2["flat"]))

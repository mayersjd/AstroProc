"""Flats checker (#231): each flat set's level against a target, with a suggested exposure."""
import numpy as np

from astrocore import calcheck as K
from astrocore import calib_library as CL
from astrocore import inventory as I
from astrocore import readers as R
from astrocore.defaults import DEFAULTS

BLACK, CLIP = 2048.0, 16383.0
META = {"black": [BLACK] * 4, "white": CLIP, "clip": CLIP, "cfa": [[0, 1], [3, 2]]}


def raw_flat(level, h=120, w=160, seed=0, green_boost=1.0):
    """A raw Bayer flat: vignetted, its middle at `level` of the range in red and blue, greens
    `green_boost` times that (the colour that clips first)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:h, :w]
    vig = 1 - 0.4 * (((yy - h / 2) / h) ** 2 + ((xx - w / 2) / w) ** 2)
    sig = level * (CLIP - BLACK) * vig
    sig[0::2, 1::2] *= green_boost
    sig[1::2, 0::2] *= green_boost
    img = BLACK + sig + rng.normal(0, 20, (h, w))
    return np.clip(img, 0, CLIP).astype(np.float32)


def test_level_is_the_brightest_colour_in_the_middle():
    m = K.flat_level(raw_flat(0.30, green_boost=1.5), META)
    assert abs(m["level"] - 0.45) < 0.02
    assert m["clipped"] == 0


def test_well_exposed_is_info():
    f = K.flat_exposure([K.flat_level(raw_flat(0.45), META)], 1.0, flat_name="Flats/A", groups=["g1"])
    assert f["level"] == "info" and f["kind"] == "flat_exposure" and f["suggested_exposure_s"] is None
    assert "45 %" in f["message"]


def test_under_exposed_gets_a_longer_exposure():
    ms = [K.flat_level(raw_flat(0.10, seed=s), META) for s in range(3)]
    f = K.flat_exposure(ms, 0.5, flat_name="Flats/B", groups=["g1", "g2"])
    assert f["level"] == "warning" and "under-exposed" in f["message"]
    assert abs(f["suggested_exposure_s"] - 2.3) < 0.15                     # 0.5 s x 0.45 / 0.10, rounded
    assert "for g1, g2" in f["message"] and f"about {f['suggested_exposure_s']:g} s" in f["message"]
    assert f["frames_measured"] == 3


def test_clipped_flat_is_over_exposed_and_shortened():
    m = K.flat_level(raw_flat(1.1), META)
    assert m["clipped"] > 0.01
    f = K.flat_exposure([m], 2.0, flat_name="Flats/C")
    assert f["level"] == "warning" and "clip" in f["message"]
    assert f["suggested_exposure_s"] <= 1.0                                 # at most half: the clip hides how bright


def test_bright_but_unclipped_is_over_exposed():
    f = K.flat_exposure([{"level": 0.85, "clipped": 0.0}], 1.0, flat_name="Flats/D")
    assert f["level"] == "warning" and "over-exposed" in f["message"]
    assert abs(f["suggested_exposure_s"] - 0.53) < 0.01


def test_nothing_measured_gives_nothing():
    assert K.flat_exposure([], 1.0) is None
    assert K.flat_exposure([{"level": float("nan"), "clipped": 0}], 1.0) is None


def test_inventory_checks_each_flat_set_once(tmp_path):
    R.install()
    files = {"under": [], "good": []}
    for name, level in (("under", 0.08), ("good", 0.5)):
        for i in range(4):
            p = tmp_path / f"{name}_{i}.fits"
            img = raw_flat(level, seed=i) - BLACK
            R.write_fits(p, img, {"EXPTIME": 1.0, "BAYERPAT": "RGGB", "IMAGETYP": "Flat Frame",
                                  "DATAMAX": CLIP - BLACK, "INSTRUME": "Test camera"})
            files[name].append(str(p))
    sets = [CL.CalSet(id="Flats/under", kind="flat", camera="Test camera", iso=0, exposure_s=1.0,
                      files=files["under"]),
            CL.CalSet(id="Flats/good", kind="flat", camera="Test camera", iso=0, exposure_s=1.0,
                      files=files["good"])]
    plan = [{"group": "g1", "flat": "Flats/under", "flat_score": "", "flat_alternatives": ""},
            {"group": "g2", "flat": "Flats/under", "flat_score": "", "flat_alternatives": ""},
            {"group": "g3", "flat": "Flats/good", "flat_score": "", "flat_alternatives": ""}]
    found, warns = I.calibration_check(plan, sets, "2026-12-01", DEFAULTS["inventory"])
    fe = {f["flat"]: f for f in found if f["kind"] == "flat_exposure"}
    assert set(fe) == {"Flats/under", "Flats/good"}
    assert fe["Flats/under"]["group"] == "g1, g2" and fe["Flats/under"]["level"] == "warning"
    assert fe["Flats/under"]["frames_measured"] == 3
    assert 5.0 <= fe["Flats/under"]["suggested_exposure_s"] <= 6.5
    assert fe["Flats/good"]["level"] == "info"
    assert any("Flats/under" in w and "under-exposed" in w for w in warns)
    assert not any("Flats/good" in w for w in warns)

    off = {**DEFAULTS["inventory"], "flat_exposure_check": False}
    found, _ = I.calibration_check(plan, sets, "2026-12-01", off)
    assert not [f for f in found if f["kind"] == "flat_exposure"]

"""A mono camera's frames kept apart by their filter, calibrated with that filter's flats and stacked at the sensor's
own resolution (#1307)."""
import copy

import numpy as np
import pytest

from astrocore import calib_library as CL
from astrocore import drizzle, monofilter, stack
from astrocore import frames as F
from astrocore import readers as R
from astrocore.defaults import DEFAULTS
from astrocore.exifcache import ExifCache

H, W = 48, 64
R.install()
MONO = "ZWO ASI1600MM Pro"
FLAT = np.full((H, W), 30000.0)


@pytest.mark.parametrize("text, name", [
    ("L", "L"), ("Lum", "L"), ("Luminance", "L"), ("Red", "R"), ("green", "G"), ("B", "B"), ("Ha", "Ha"), ("H-alpha 7nm", "Ha"),
    ("H_alpha", "Ha"), ("Halpha", "Ha"), ("Ha7nm", "Ha"), ("OIII", "OIII"), ("O III 3nm", "OIII"), ("O3", "OIII"), ("SII", "SII"),
    ("S2", "SII"), ("Baader OIII 6.5nm", "OIII"), ("H-beta", "Hb"), ("", ""), ("None", ""), ("no filter", ""),
    ("L-Pro", "L-Pro"), ("L-eXtreme", "L-eXtreme"), ("Ha OIII", "Ha-OIII"), ("UV/IR cut", "UV-IR-cut")])
def test_the_ways_a_filter_is_written(text, name):
    assert monofilter.canonical(text) == name


def _frame(path, data=FLAT, **hdr):
    path.parent.mkdir(parents=True, exist_ok=True)
    R.write_fits(path, data, {"INSTRUME": MONO, "GAIN": 100, "EXPTIME": 2.0, "FOCALLEN": 550.0, "IMAGETYP": "Flat",
                              "DATE-OBS": "2099-01-02T03:00:00", **hdr})
    return path


def _filter(path):
    return R._fits_exif(path).get("filter", "")


def test_the_header_names_the_filter_or_else_the_folder(tmp_path):
    assert _filter(_frame(tmp_path / "Lights" / "a.fits", FILTER="Luminance")) == "L"
    assert _filter(_frame(tmp_path / "Ha 7nm" / "Lights" / "b.fits")) == "Ha"
    assert _filter(_frame(tmp_path / "SII" / "c.fits", FILTER="OIII")) == "OIII"
    assert _filter(_frame(tmp_path / "Lights" / "d.fits")) == ""


def test_a_colour_camera_behind_a_filter_is_not_sorted_by_it(tmp_path):
    assert _filter(_frame(tmp_path / "a.fits", INSTRUME="ZWO ASI2600MC Pro", BAYERPAT="RGGB", FILTER="Ha")) == ""
    assert _filter(_frame(tmp_path / "b.fits", INSTRUME="ZWO ASI2600MC Pro", FILTER="Ha")) == ""       # a known colour camera
    assert _filter(_frame(tmp_path / "c.fits", INSTRUME="Some camera", BAYERPAT="GBRG", FILTER="L-eXtreme")) == ""


def test_the_filter_is_part_of_what_frames_are_grouped_by():
    assert F.optics_label(550.0, "telescope", "Ha") == "550mm+Ha"
    assert F.optics_label(0.0, "telescope", "Ha") == "telescope+Ha"
    assert F.optics_label(550.0) == "550mm"                                # a colour camera's label is as before
    assert F.split_optics("550mm+Ha") == ("550mm", "Ha") and F.split_optics("200mm") == ("200mm", "")


def _flats(tmp_path, *filters, ready_made=False):
    for f in filters:
        for i in range(1 if ready_made else 4):
            extra = {"IMAGETYP": "Master Flat"} if ready_made else {}
            if f:
                extra["FILTER"] = f
            _frame(tmp_path / "Cameras" / "Mono" / "Flats" / f"{f or 'plain'}_{i}.fits", **extra)
            if ready_made:                                     # as PixInsight writes them: no focal length, no gain
                R.write_fits(tmp_path / "Cameras" / "Mono" / "Flats" / f"{f}_{i}.fits", FLAT,
                             {"INSTRUME": MONO, "EXPTIME": 2.0, "DATE-OBS": "2099-01-02T03:00:00", **extra})
    sets, _ = CL.scan_library(tmp_path, copy.deepcopy(DEFAULTS)["general"], ExifCache(None))
    return sets


def _flat_for(sets, optics):
    got = CL.candidates(sets, "flat", MONO, 100, 2.0, "2099-01-02", optics)
    return [F.split_optics(s.optics)[1] for s in got]


@pytest.mark.parametrize("ready_made", [False, True])
def test_each_filter_takes_its_own_flats_only(tmp_path, ready_made):
    sets = _flats(tmp_path, "Lum", "Ha", "Red", ready_made=ready_made)
    assert len(sets) == 3
    assert _flat_for(sets, "550mm+Ha") == ["Ha"] and _flat_for(sets, "550mm+L") == ["L"]
    assert _flat_for(sets, "550mm+OIII") == []
    why = {CL.why_not(s, "flat", MONO, 100, 2.0, "550mm+OIII", 0.15) for s in sets}
    assert why == {"through L, not OIII", "through Ha, not OIII", "through R, not OIII"}


def test_a_flat_that_names_no_filter_is_the_last_choice_and_says_so(tmp_path):
    sets = _flats(tmp_path, "", "Ha")
    assert _flat_for(sets, "550mm+Ha") == ["Ha", ""] and _flat_for(sets, "550mm+OIII") == [""]
    plain = next(s for s in sets if F.split_optics(s.optics)[1] == "")
    assert CL.guessed_filter(plain, "550mm+OIII") and not CL.guessed_filter(plain, "550mm")


def test_a_mono_frame_keeps_every_pixel(tmp_path):
    """One lit pixel stays one pixel, and every colour has it; a colour camera's frame is interpolated as before."""
    data = np.full((H, W), 1000.0)
    data[20, 31] = 9000.0
    img, meta = F.read_mosaic(_frame(tmp_path / "a.fits", data, FILTER="Ha", IMAGETYP="Light"))
    assert F.is_mono(meta["cfa"])
    rgb = stack.demosaic(img, meta["cfa"])
    assert rgb.shape == (H, W, 3) and all(np.array_equal(rgb[..., k], np.asarray(img, np.float32)) for k in range(3))
    assert all(m.all() for m in stack.channel_masks((H, W), meta["cfa"]))
    assert (drizzle.channel_index((H, W), meta["cfa"]) == 1).all()
    _, colour = F.read_mosaic(_frame(tmp_path / "b.fits", data, INSTRUME="ZWO ASI2600MC Pro", BAYERPAT="RGGB", IMAGETYP="Light"))
    assert not F.is_mono(colour["cfa"])

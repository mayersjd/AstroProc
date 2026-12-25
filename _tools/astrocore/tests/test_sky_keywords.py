"""#1226: a plate solution's sky coordinates added to a FITS or XISF file after it was written, its pixel data
kept byte for byte, an older solution replaced; and kept in a report."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import chart, render, xisf  # noqa: E402
from astrocore.platesolve import WCS, wcs_from_keys  # noqa: E402


def _wcs(ra=83.8, dec=-5.4, s=1.5):
    return WCS(ra, dec, 41.0, 31.0, [[-s / 3600, 0.0], [0.0, -s / 3600]])


@pytest.mark.parametrize("ext", [".fits", ".xisf"])
def test_coordinates_added_and_the_pixels_kept(tmp_path, ext):
    img = np.random.default_rng(1).random((60, 80, 3)).astype(np.float32)
    path = tmp_path / f"stack{ext}"
    (render.write_fits if ext == ".fits" else render.write_xisf)(path, img, {"OBJECT": "M42", "EXPTIME": 600.0})
    if ext == ".fits":
        before = path.read_bytes()[render._fits_header(path.read_bytes())[1]:]
    else:
        before = xisf.read(path)[0]
    chart.add_sky([path, tmp_path / "missing.fits"], _wcs(ra=10.0))
    assert chart.add_sky([path], _wcs()) == [str(path)]                      # a second solve replaces the first
    if ext == ".fits":
        raw = path.read_bytes()
        hdr, start = render._fits_header(raw)
        assert raw[start:] == before and len(raw) % 2880 == 0
        assert raw[:start].decode("ascii").count("CRVAL1  =") == 1
        assert np.array_equal(render.read_fits(path), img)
    else:
        data, hdr, _info = xisf.read(path)
        assert np.array_equal(data, before)
    w = wcs_from_keys(hdr)
    assert w is not None and str(hdr["OBJECT"]).strip() == "M42"
    assert w.pix2world([[40.0, 30.0]])[0] == pytest.approx([83.8, -5.4])
    assert w.scale_arcsec == pytest.approx(1.5)


def test_the_report_keeps_the_solution():
    rec = chart.sky_record(_wcs(), (61, 81), "test")
    assert rec["centre_ra_deg"] == pytest.approx(83.8) and rec["centre_dec_deg"] == pytest.approx(-5.4)
    assert rec["scale_arcsec_px"] == pytest.approx(1.5) and rec["from"] == "test" and not rec["mirrored"]
    w = rec["wcs"]
    assert WCS(w["crval"][0], w["crval"][1], w["crpix"][0], w["crpix"][1], w["cd"]).as_dict() == w

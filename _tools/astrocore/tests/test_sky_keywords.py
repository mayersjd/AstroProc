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


def test_names_with_accents_in_a_header(tmp_path):
    """A FITS header holds plain ASCII. A target folder called "M45 - Pléiades" stopped the stack (#1705)."""
    from astrocore import readers, render
    names = {"OBJECT": "M45 - Pléiades (Größe)", "TELESCOP": "Søren's 星", "FILTER": "Hα" * 60}
    pic = np.arange(24, dtype=np.float32).reshape(2, 4, 3)
    f = tmp_path / "Ünï.fits"
    render.write_fits(f, pic, names)
    readers.write_fits(tmp_path / "m.fits", pic[..., 0], names)
    for path in (f, tmp_path / "m.fits"):
        hdr, start = readers.read_fits_header(path)
        assert hdr["OBJECT"] == "M45 - Pleiades (Grosse)" and hdr["TELESCOP"] == "Soren's ?" and hdr["FILTER"].startswith("H?H?")
        assert start % 2880 == 0 and path.read_bytes()[:start].isascii()
    assert np.array_equal(render.read_fits(f), pic)


def test_keywords_added_to_a_header_that_isnt_ascii(tmp_path):
    """Another program's header with such a letter in it keeps its bytes, and the keywords still go in (#1705)."""
    from astrocore import readers, render
    f = tmp_path / "a.fits"
    render.write_fits(f, np.ones((3, 4, 3), np.float32), {"OBSERVER": "Andre"})
    raw = f.read_bytes()
    f.write_bytes(raw.replace(b"Andre", b"Andr\xe9"))
    render.add_fits_keywords(f, {"OBJECT": "Pléiades"})
    now = f.read_bytes()
    assert b"Andr\xe9" in now and readers.read_fits_header(f)[0]["OBJECT"] == "Pleiades" and now[-2880:] == raw[-2880:]

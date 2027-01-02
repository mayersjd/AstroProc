"""Photometric colour calibration and the annotated chart, through the whole finish step.

A synthetic star field around M42 (2"/px), its stars coloured as Gaia says (BP-RP), then seen
through a camera that makes red 0.7x and blue 1.3x too strong/weak. ASTAP and VizieR are
stood in for (the plate solve returns the true WCS; the catalogue is the true star list). The
finish must find gains that undo the cast, draw a chart with M 42 on it, and write the WCS
into the FITS file."""
import copy
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import defaults, finish, gaia, photocolour, platesolve, render, skycat  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore.platesolve import WCS  # noqa: E402
from astrocore import layout  # noqa: E402

H, W, S = 700, 1050, 2.0 / 3600            # pixels, degrees per pixel
CAST = np.array([0.7, 1.0, 1.3])           # camera's error: red too weak, blue too strong


def make_field(seed=3, n=320):
    rng = np.random.default_rng(seed)
    m42 = skycat.find("M42")
    wcs = WCS(m42.ra, m42.dec, W / 2 + 0.5, H / 2 + 0.5, [[-S, 0.0], [0.0, -S]])
    xs, ys = rng.uniform(15, W - 15, n), rng.uniform(15, H - 15, n)
    g = rng.uniform(8.5, 13.5, n)
    bprp = rng.uniform(0.1, 2.2, n)
    rd = wcs.pix2world(np.column_stack([xs, ys]))
    cat = [{"ra": float(r), "dec": float(d), "g": float(gg), "bprp": float(c), "v": float("nan")}
           for (r, d), gg, c in zip(rd, g, bprp, strict=True)]
    true = photocolour.expected_ratios(bprp, 5800.0)            # R/G, B/G as they should look
    img = np.full((H, W, 3), 0.02, np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    sig = 1.6
    for x, y, gg, (rg, bg) in zip(xs, ys, g, true, strict=True):
        amp = 0.6 * 10 ** (-0.4 * (gg - 8.5))
        x0, x1, y0, y1 = int(x) - 8, int(x) + 9, int(y) - 8, int(y) + 9
        psf = np.exp(-((xx[y0:y1, x0:x1] - x) ** 2 + (yy[y0:y1, x0:x1] - y) ** 2) / (2 * sig * sig))
        for k, c in enumerate((rg, 1.0, bg)):
            img[y0:y1, x0:x1, k] += amp * c * CAST[k] * psf
    img += rng.normal(0, 0.0008, img.shape).astype(np.float32)
    return img, wcs, cat


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("finish")
    img, wcs, cat = make_field()
    src = tmp / "combined_float32.tif"
    render.write_float(src, img)
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"]["looks"] = ["natural"]
    settings["finish"]["denoise"] = 0.5
    settings["finish"]["crop"] = "none"          # the stand-in solve knows the uncropped picture
    calls = {}

    def fake_solve(lum, settings_, library, workdir, scale, ra, dec, reporter=None, name=""):
        calls["hint"] = (scale, ra, dec)
        return wcs, "solved"

    def fake_fetch(ra, dec, radius, mag_limit, cache_dir, timeout_s=60):
        calls["fetch"] = (ra, dec, radius, mag_limit)
        return {"ok": True, "stars": cat, "source": "synthetic"}
    old = platesolve.solve_picture, gaia.fetch_catalog
    platesolve.solve_picture, gaia.fetch_catalog = fake_solve, fake_fetch
    try:
        out = tmp / "finished"
        res = finish.finish_one(src, out, settings, Reporter("test"), None, object_name="M42 - Great Orion Nebula",
                                scale_hint=2.0)
    finally:
        platesolve.solve_picture, gaia.fetch_catalog = old
    return out, res, calls


def test_gains_undo_the_cast(finished):
    out, res, calls = finished
    rep = json.loads(layout.at(out, "finish/report.json").read_text())
    bal = rep["colour"]["balance"]
    assert bal["source"] == "photometric"
    g = rep["colour"]["star_gains"]
    assert g[0] == pytest.approx(1 / CAST[0], rel=0.04)
    assert g[2] == pytest.approx(1 / CAST[2], rel=0.04)
    assert bal["stars"] >= 50
    assert bal["colour_slope"] == pytest.approx(1.0, abs=0.15)
    assert layout.at(out, "finish/colour_calibration.jpg").exists()


def test_solve_hints_from_folder_name_and_stacks(finished):
    _, _, calls = finished
    scale, ra, dec = calls["hint"]
    assert scale == 2.0
    assert ra == pytest.approx(83.82, abs=0.05) and dec == pytest.approx(-5.39, abs=0.05)
    assert calls["fetch"][3] == 16.0                 # a 0.23 deg^2 field: Gaia stars to G 16
    assert calls["fetch"][2] == pytest.approx(math.hypot(W, H) / 2 * S, rel=0.05)


def test_chart_and_wcs(finished):
    out, res, _ = finished
    rep = json.loads(layout.at(out, "finish/report.json").read_text())
    assert layout.at(out, "finish/chart.jpg").exists()
    names = [o["name"] for o in rep["chart"]["objects"]]
    assert "M 42" in names
    assert rep["plate_solve"]["scale_arcsec_px"] == pytest.approx(2.0, rel=1e-3)
    assert rep["plate_solve"]["mirrored"] is False
    from astrocore.readers import read_fits_header
    hdr, _ = read_fits_header(layout.at(out, "linear_calibrated.fits"))
    assert hdr["CTYPE1"] == "RA---TAN" and hdr["CD1_1"] == pytest.approx(-S)


def test_falls_back_without_a_solve(tmp_path):
    img, wcs, cat = make_field(seed=4, n=200)
    src = tmp_path / "combined_float32.tif"
    render.write_float(src, img)
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"]["looks"] = ["natural"]
    settings["platesolve"]["enabled"] = False
    finish.finish_one(src, tmp_path / "f", settings, Reporter("test"), None, object_name="M42")
    rep = json.loads(layout.at(tmp_path / "f", "finish/report.json").read_text())
    assert rep["colour"]["balance"]["source"] in ("image", "equipment")
    assert rep["plate_solve"]["status"] == "not solved"
    assert not layout.at(tmp_path / "f", "finish/chart.jpg").exists()


def test_teff_and_expected_colours():
    assert gaia.teff_from_bprp(0.82) == pytest.approx(5690, abs=60)
    assert gaia.teff_from_bprp(0.0) == pytest.approx(10220, abs=150)
    e = photocolour.expected_ratios(np.array([0.0, 0.82, 2.0]), 5800.0)
    assert e[0, 1] > 1 > e[2, 1]                      # hot star bluer than white, cool star redder
    assert e[1] == pytest.approx([1.0, 1.0], abs=0.05)  # a Sun-like star is about white


# ---- a white star comes out white, whichever stars are in the field (#1038)
def _seen_through_a_filter(bprp, seed=5, gain=(1.5, 0.8), slope=(0.5, 0.2), scatter=0.08):
    """Stars as a camera behind a light-pollution filter sees them: a white star needs exactly `gain` (red, blue);
    what bluer and redder ones need changes with their colour. One star in ten is a blend with a wrong colour."""
    rng = np.random.default_rng(seed)
    exp = np.log(photocolour.expected_ratios(np.asarray(bprp), 5800.0))
    colour = exp[:, 1] - exp[:, 0]
    want = np.log(gain) + colour[:, None] * np.array(slope) + rng.normal(0, scatter, (len(bprp), 2))
    want[::10] += rng.normal(0, 1.0, want[::10].shape)
    ratio = np.exp(exp - want)
    return [{"bprp": float(c), "flux": [1000 * r, 1000.0, 1000 * b], "x": 0.0, "y": 0.0, "g": 10.0}
            for c, (r, b) in zip(bprp, ratio, strict=True)]


@pytest.mark.parametrize("low, high", [(0.0, 1.2), (0.6, 1.9)], ids=["blue field", "red field"])
def test_the_balance_does_not_depend_on_the_fields_stars(low, high):
    """The median gain was 1.61 in red for the blue field, 1.21 for the red one: a white star needs 1.5 in both."""
    bprp = np.random.default_rng(1).uniform(low, high, 120)
    got = photocolour.gains_from(_seen_through_a_filter(bprp), 5800.0)
    assert got["ok"] and got["gains"][0] == pytest.approx(1.5, rel=0.03)
    assert got["gains"][2] == pytest.approx(0.8, rel=0.03)


def test_the_balance_is_not_guessed_beyond_the_stars_colours():
    """Only red stars: the line stops at the bluest of them. Stars all of one colour: the median."""
    red = photocolour.gains_from(_seen_through_a_filter(np.random.default_rng(1).uniform(1.6, 2.4, 60)), 5800.0)
    exp = np.log(photocolour.expected_ratios(np.array([1.6]), 5800.0))[0]
    assert red["gains"][0] == pytest.approx(1.5 * np.exp(0.5 * (exp[1] - exp[0])), rel=0.08)
    same = _seen_through_a_filter(np.full(60, 0.82), slope=(0.0, 0.0))
    assert photocolour.gains_from(same, 5800.0)["gains"][0] == pytest.approx(1.5, rel=0.03)

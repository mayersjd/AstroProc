"""The lens's distortion in a plate solve (skyfit, platesolve.WCS.sip), on made-up star fields with a known lens."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parents[2] / "dev"))

import borrowed  # noqa: E402
from astrocore import skyfit  # noqa: E402
from astrocore.platesolve import WCS, wcs_from_keys  # noqa: E402

SHAPE = (2000, 3000)
S = 3.0 / 3600


def _flat(rot=17.0, mirror=False):
    th = math.radians(rot)
    r = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    return WCS(84.0, 34.0, 1500.5, 1000.5, np.array([[S if mirror else -S, 0], [0, -S]]) @ r)


def _bent(p, corner_px, middle=(1499.5, 999.5)):
    """Where a lens that moves the corner out by corner_px draws a place of the flat picture."""
    d = np.asarray(p, float) - middle
    r = np.hypot(*d.T) / math.hypot(1500, 1000)
    return p + d / math.hypot(1500, 1000) * (corner_px * r ** 2)[:, None]


def _field(corner_px, n=500, seed=3, noise=0.1, mirror=False, box=(0, 0, 3000, 2000), off=(0.0, 0.0)):
    """(the flat solution as ASTAP would give it, stars in the picture, their sky places, the true flat places)"""
    rng = np.random.default_rng(seed)
    true = _flat(mirror=mirror)
    flat = np.column_stack([rng.uniform(box[0] - 20, box[2] + 20, n), rng.uniform(box[1] - 20, box[3] + 20, n)])
    seen = _bent(flat, corner_px) + rng.normal(0, noise, (n, 2))
    inside = (seen[:, 0] > 0) & (seen[:, 1] > 0) & (seen[:, 0] < SHAPE[1]) & (seen[:, 1] < SHAPE[0])
    found = inside & (rng.random(n) < 0.85)                              # some stars are missed ...
    junk = np.column_stack([rng.uniform(0, 3000, 30), rng.uniform(0, 2000, 30)])     # ... and some aren't stars
    d = true.as_dict()
    solved = WCS(*d["crval"], d["crpix"][0] + off[0], d["crpix"][1] + off[1], d["cd"])
    return solved, np.vstack([seen[found], junk]), true.pix2world(flat), true


def _errors(w, true, corner_px):
    """How far w is from the truth (px) over the whole picture, the corners included."""
    gx, gy = np.meshgrid(np.linspace(0, 2999, 13), np.linspace(0, 1999, 9))
    p = np.column_stack([gx.ravel(), gy.ravel()])
    return np.hypot(*(w.world2pix(true.pix2world(p)) - _bent(p, corner_px)).T)


@pytest.mark.parametrize("corner_px,mirror", [(3, False), (10, False), (10, True), (-6, False)])
def test_a_known_lens_is_found_to_a_third_of_a_pixel(corner_px, mirror):
    solved, xy, sky, true = _field(corner_px, mirror=mirror, off=(1.2, -0.8))
    w, info = skyfit.refine(solved, xy, sky, SHAPE)
    assert info["used"] and info["rms_px"] < 0.25 and info["flat_rms_px"] > info["rms_px"]
    assert _errors(w, true, corner_px).max() < 0.33
    assert _errors(solved, true, corner_px).max() > 0.8 * abs(corner_px)
    assert w.mirrored == mirror


def test_without_a_lens_the_solution_stays_the_same_object():
    solved, xy, sky, _true = _field(0.0)
    w, info = skyfit.refine(solved, xy, sky, SHAPE)
    assert w is solved and not info["used"] and "flat" in info["why"]


def test_close_pairs_of_stars_are_no_lens():
    """One light in twenty is two stars in one, off its place by a pixel or two: the rest say that the field is flat."""
    solved, xy, sky, _true = _field(0.0)
    rng = np.random.default_rng(2)
    off = rng.random(len(xy)) < 0.05
    xy = xy + off[:, None] * rng.uniform(-2, 2, xy.shape)
    w, info = skyfit.refine(solved, xy, sky, SHAPE)
    assert w is solved and not info["used"] and "flat" in info["why"], info


def test_too_few_stars_or_stars_in_one_part_keep_the_flat_solution():
    solved, xy, sky, _true = _field(10, n=15)
    w, info = skyfit.refine(solved, xy[:12], sky, SHAPE)
    assert w is solved and info["why"] == "too few stars"
    solved, xy, sky, _true = _field(10, n=200, box=(0, 0, 900, 900))     # one corner: the others would be a guess
    w, info = skyfit.refine(solved, xy, sky, SHAPE)
    assert w is solved and not info["used"]
    assert skyfit.refine(solved, xy, np.zeros((0, 2)), SHAPE)[0] is solved


def test_there_and_back_scaled_and_kept():
    solved, xy, sky, _true = _field(10)
    w, _info = skyfit.refine(solved, xy, sky, SHAPE)
    p = np.array([[0, 0], [2999, 1999], [2999, 0], [1500, 1000], [10.5, 1500.25]], float)
    assert np.abs(w.world2pix(w.pix2world(p)) - p).max() < 1e-5
    same = WCS.from_dict(w.as_dict())
    assert np.abs(same.pix2world(p) - w.pix2world(p)).max() < 1e-12
    half = w.scaled(0.5, -0.25)
    assert np.abs(half.pix2world(0.5 * p - 0.25) - w.pix2world(p)).max() < 1e-10
    away = w.world2pix(w.pix2world([[1500, 1000]]) + [0, 60])           # far off the picture: a number, not a crash
    assert np.isfinite(away).all()


def test_the_header_is_read_by_astropy_and_by_us(tmp_path, monkeypatch):
    from astrocore.chart import add_sky, wcs_header
    from astrocore.readers import read_fits_header
    from astrocore.render import write_fits
    solved, xy, sky, _true = _field(10)
    w, _info = skyfit.refine(solved, xy, sky, SHAPE)
    f = tmp_path / "a.fits"
    write_fits(f, np.zeros((*SHAPE, 3), np.float32)[:20, :20], {"OBJECT": "x"})
    add_sky([f], w)
    hdr = read_fits_header(f)[0]
    assert hdr["CTYPE1"] == "RA---TAN-SIP"
    p = np.array([[0, 0], [2999, 1999], [100, 1900]], float)
    assert np.abs(wcs_from_keys(hdr).pix2world(p) - w.pix2world(p)).max() < 1e-7
    add_sky([f], solved)                                                  # solved again without: nothing is left over
    assert not [k for k in read_fits_header(f)[0] if k.startswith(("A_", "B_"))]
    wcs = borrowed.need("astropy.wcs", monkeypatch)
    a = wcs.WCS(wcs_header(w))
    assert np.abs(np.column_stack(a.all_pix2world(p[:, 0], p[:, 1], 0)) - w.pix2world(p)).max() < 1e-8


def _picture(corner_px, seed=5):
    """A drawn star field (its light), the solution without the lens, and a stand-in for the Gaia catalogue."""
    solved, xy, sky, true = _field(corner_px, seed=seed)
    img = np.random.default_rng(1).normal(100, 1, SHAPE).astype(np.float32)
    yy, xx = np.mgrid[-6:7, -6:7]
    for x, y in xy[:-30]:
        ix, iy = int(round(x)), int(round(y))
        if 8 < ix < SHAPE[1] - 8 and 8 < iy < SHAPE[0] - 8:
            img[iy - 6:iy + 7, ix - 6:ix + 7] += 200 * np.exp(-((xx + ix - x) ** 2 + (yy + iy - y) ** 2) / (2 * 1.6 ** 2))

    def fetch(ra, dec, radius, mag, cache_dir):
        return {"ok": True, "stars": [{"ra": r, "dec": d, "g": 10.0} for r, d in sky]}
    return img, solved, true, fetch


def test_a_solved_picture_follows_the_lens_and_says_so():
    from astrocore.events import Reporter
    img, solved, true, fetch = _picture(8.0)
    rep = Reporter("test")
    w, info = skyfit.follow_lens(solved, img, {}, None, rep, np.ones(SHAPE, bool), fetch, name="stack")
    assert info["used"] and _errors(w, true, 8.0).max() < 0.4
    # the same from a picture at half the resolution, in its own pixels
    half = img.reshape(SHAPE[0] // 2, 2, SHAPE[1] // 2, 2).mean(axis=(1, 3))
    w2, info2 = skyfit.follow_lens(solved.scaled(0.5, -0.25), half, {}, None, fetch=fetch, halved=True)
    assert info2["used"] and _errors(w2.scaled(2.0, 0.5), true, 8.0).max() < 0.4


def test_the_flat_solution_stays_when_turned_off_or_without_a_catalogue():
    img, solved, _true, fetch = _picture(8.0)
    w, info = skyfit.follow_lens(solved, img, {"platesolve": {"distortion": "off"}}, None, fetch=fetch)
    assert w is solved and "turned off" in info["why"]
    w, info = skyfit.follow_lens(solved, img, {}, None, fetch=lambda *a: {"ok": False, "error": "offline"})
    assert w is solved and "offline" in info["why"]

    def broken(*_a):
        raise RuntimeError("no such thing")
    w, info = skyfit.follow_lens(solved, img, {}, None, fetch=broken)
    assert w is solved and "RuntimeError" in info["why"]


def test_the_finish_uses_it_and_reports_it(tmp_path, monkeypatch):
    from astrocore import finish, gaia, platesolve
    from astrocore.events import Reporter
    img, solved, true, fetch = _picture(8.0)
    monkeypatch.setattr(platesolve, "solve_picture", lambda *a, **k: (solved, "solved"))
    monkeypatch.setattr(gaia, "fetch_catalog", fetch)
    settings = {"platesolve": {"distortion": "auto"}, "general": {"output_dirname": "_processed"}}
    w, info = finish._solve(np.repeat(img[..., None], 3, axis=2), np.ones(SHAPE, bool), settings, None, tmp_path / "finished",
                            "M 36", None, Reporter("test"))
    assert info["distortion"]["used"] and w.sip and _errors(w, true, 8.0).max() < 0.4

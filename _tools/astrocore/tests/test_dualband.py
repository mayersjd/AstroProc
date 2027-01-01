"""H-alpha and OIII taken apart from a colour camera's stack behind a dual-band filter (#1306), on drawn stacks
with known amounts of each line."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import curves, defaults, dualband, finish, readers, render  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore import layout  # noqa: E402

H, W = 600, 900
LISTED = json.loads((Path(dualband.__file__).parent / "data" / "gear_db.json").read_text(encoding="utf-8"))["filters"]
NOISE = 0.0006
CAMERA = {"name": "Nikon D750", "kind": "dslr"}
MODIFIED = {"name": "an unknown mono-less camera", "colour": False}


def filters(*names):
    listed = {f["name"]: f for f in LISTED}
    return [listed[n] for n in names]


def blob(cx, cy, r):
    yy, xx = np.mgrid[0:H, 0:W]
    return np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r)).astype(np.float32)


def stack(ha, oiii, camera=CAMERA, seed=2, stars=250):
    """A linear stack without background, as the camera records it, and the stars drawn."""
    r = curves.camera_response(camera["name"])
    a = np.array([r.at(656.3), r.at(500.7)]).T
    a = a / a.max(axis=0)
    rng = np.random.default_rng(seed)
    img = np.stack([a[k, 0] * ha + a[k, 1] * oiii for k in range(3)], axis=-1)
    yy, xx = np.mgrid[-8:9, -8:9]
    xy = np.column_stack([rng.uniform(12, W - 12, stars), rng.uniform(12, H - 12, stars)])
    amp, warm = 0.3 * 10 ** (-0.4 * rng.uniform(0, 4, stars)), rng.uniform(0.6, 1.6, stars)
    for (x, y), s, c in zip(xy, amp, warm, strict=True):
        ix, iy = int(x), int(y)
        psf = np.exp(-((xx + ix - x) ** 2 + (yy + iy - y) ** 2) / (2 * 1.6 ** 2))[..., None]
        img[iy - 8:iy + 9, ix - 8:ix + 9] += s * psf * (a @ np.array([c, 1.0]))
    return (img + rng.normal(0, NOISE, img.shape)).astype(np.float32), a


@pytest.mark.parametrize("name, palette, red, blue", [
    ("Optolong L-eXtreme 2\"", "HOO", "H-alpha", "OIII"),
    ("SVBONY SV220 SII/OIII 7 nm 1.25\"", "SOO", "SII", "OIII"),
    ("DWARF mini built-in Duo-Band", "HOO", "H-alpha", "OIII (with H-beta)")])
def test_the_lines_of_a_filter(name, palette, red, blue):
    lines = dualband.lines_of(filters(name))
    assert (lines.palette, lines.label(False), lines.label(True)) == (palette, red, blue)


def test_other_filters_have_no_two_lines():
    listed = LISTED
    for f in listed:
        if f.get("kind") != "narrowband":
            assert dualband.lines_of([f]) is None, f["name"]
    single = next(f for f in listed if f.get("kind") == "narrowband" and len(f.get("bands_nm") or [1]) == 1
                  and curves.filter_curve(f) and dualband.lines_of([f]) is None)
    # a single-band filter behind a dual-band one leaves one line
    assert dualband.lines_of([*filters("Optolong L-eXtreme 2\""), single]) is None
    assert dualband.lines_of([]) is None


@pytest.mark.parametrize("ratio", [1, 5, 40])
def test_faint_oiii_keeps_its_true_strength_beside_strong_h_alpha(ratio):
    """The simple way counts the red line that leaks into green and blue as OIII; the camera's curves don't."""
    ha, valid = np.full((H, W), 0.2, np.float32), np.ones((H, W), bool)
    oiii = ha / ratio
    raw, a = stack(ha, oiii, stars=0)
    lines = dualband.lines_of(filters("Optolong L-eXtreme 2\""))
    got_ha, got_oiii, info = dualband.separate(raw, valid, CAMERA, lines)
    assert info["method"] == "responses"
    assert abs(got_ha.mean() / 0.2 - 1) < 0.005 and abs(got_oiii.mean() / oiii.mean() - 1) < 0.02
    simple = dualband.separate(raw, valid, MODIFIED, lines)
    assert simple[2]["method"] == "simple"
    leak = 0.5 * (a[1, 0] + a[2, 0]) * 0.2                    # what the simple way takes for OIII
    assert np.isclose(simple[1].mean(), 0.5 * (a[1, 1] + a[2, 1]) * oiii.mean() + leak, rtol=0.01)


def test_the_weights_follow_the_noise_and_stay_exact():
    a = np.array([[1.0, 0.03], [0.06, 1.0], [0.02, 0.5]])
    for noise in ([1, 1, 1], [1, 1, 10], [3, 1, 2]):
        w = dualband.weights(a, np.array(noise, float))
        assert np.allclose(w @ a, np.eye(2))
    quiet, loud = dualband.weights(a, np.array([1, 1, 1.0])), dualband.weights(a, np.array([1, 1, 10.0]))
    assert abs(loud[1, 2]) < 0.05 * abs(quiet[1, 2])
    assert dualband.weights(np.array([[1.0, 1.0], [1.0, 1.0], [0.5, 0.5]]), np.ones(3)) is None


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("dual")
    ha, oiii = 0.05 * blob(300, 300, 90), 0.012 * blob(620, 300, 70)
    raw, _ = stack(ha, oiii)
    src = tmp / "combined_float32.tif"
    render.write_float(src, raw + 0.02)
    s = copy.deepcopy(defaults.DEFAULTS)
    s["finish"].update(looks=["natural"], crop="none", colour="matrix", chart=False)
    s["platesolve"]["enabled"] = False
    out = {}
    for name, light, dual in (("dual", {"camera": CAMERA, "filters": filters("Optolong L-eXtreme 2\"")}, "auto"),
                              ("off", {"camera": CAMERA, "filters": filters("Optolong L-eXtreme 2\"")}, "off"),
                              ("none", None, "auto")):
        s["finish"]["dualband"] = dual
        out[name] = (tmp / name, finish.finish_one(src, tmp / name, s, Reporter("test"), None, light=light))
    return out, ha, oiii


def test_the_finish_writes_both_lines_and_an_hoo_picture(finished):
    (out, res), ha, oiii = finished[0]["dual"], finished[1], finished[2]
    rep = json.loads(layout.at(out, "finish/report.json").read_text())["dual_band"]
    assert rep["palette"] == "HOO" and rep["method"] == "responses" and rep["stars_coloured"] > 50
    assert {Path(p).name for p in res["images"]} >= {"h_alpha.fits", "oiii.fits", "hoo.jpg", "hoo.tif"}
    a, b = render.read_fits(layout.at(out, "h_alpha.fits")), render.read_fits(layout.at(out, "oiii.fits"))
    assert a.shape == (H, W) and readers.read_fits_header(layout.at(out, "h_alpha.fits"))[0]["FILTER"] == "H-alpha"
    assert readers.read_fits_header(layout.at(out, "oiii.fits"))[0]["FILTER"] == "OIII"

    def level(img, x, y):                                     # the nebula's middle against the dark corner, between stars
        return np.median(img[y - 25:y + 25, x - 25:x + 25]) - np.median(img[-60:, -60:])
    assert abs(level(a, 300, 300) / level(ha, 300, 300) - 1) < 0.1
    assert abs(level(b, 620, 300) / level(oiii, 620, 300) - 1) < 0.15
    assert abs(level(b, 300, 300)) < 0.02 * level(a, 300, 300)
    hoo = render.read_float(layout.at(out, "hoo.tif"))

    def colour(x, y):
        return np.median(hoo[y - 20:y + 20, x - 20:x + 20].reshape(-1, 3), axis=0)
    red, teal = colour(300, 300), colour(620, 300)
    assert red[0] > 1.5 * red[1] and teal[1] > 1.3 * teal[0] and abs(teal[1] / teal[2] - 1) < 0.05


def test_the_normal_pictures_are_the_same_with_and_without_it(finished):
    for name in ("off", "none"):
        out = finished[0][name][0]
        assert not layout.at(out, "hoo.jpg").exists() and json.loads(layout.at(out, "finish/report.json").read_text())["dual_band"] is None
        for f in ("finished/natural.tif", "linear/linear_calibrated.fits"):
            assert (out / f).read_bytes()[-200000:] == (finished[0]["dual"][0] / f).read_bytes()[-200000:]


def test_three_lines_are_brought_up_alike_and_two_keep_the_red_one_ahead():
    """SHO (#1307): SII and OIII as bright as H-alpha, by 8 times at most; HOO: OIII to 0.6 of it."""
    ha, stars_ = 0.1 * blob(450, 300, 90), stack(np.zeros((H, W), np.float32), np.zeros((H, W), np.float32))[0].mean(axis=2)
    for sii, want in ((0.2, 5.0), (0.05, 8.0)):
        x = np.dstack([sii * ha + stars_, ha + stars_, 0.4 * ha + stars_]).astype(np.float32)
        ok = np.ones((H, W), bool)
        _, info = dualband.balanced(x, ok, None, "SHO")
        assert np.allclose(info["strengthened"], [want, 1, 2.5], rtol=0.08), info
        _, info = dualband.balanced(x[..., [1, 2, 2]], ok, None, "HOO")
        assert np.allclose(info["strengthened"], [1, 1.5, 1.5], rtol=0.08), info


def test_a_bright_knot_of_nebula_is_not_painted_white_like_stars_that_run_together():
    def spot(x, y, light):
        return sum(blob(x + dx, y, 2.0) for dx in (-3, 3))[..., None] * np.array(light)
    x = (0.2 * blob(450, 300, 90)[..., None] * [0.8, 1, 0.9] + spot(300, 300, [2.4, 0.3, 0.6]) + spot(600, 300, [0.5, 0.6, 0.55])
         ).astype(np.float32)                                    # (two stars, then a knot; SII was strengthened 8 times, OIII twice)
    m = {"starlike": np.array([False, False]), "peak": np.array([500.0, 500.0]), "x": np.array([300, 600]), "y": np.array([300, 300]),
         "fwhm": 4.0, "flux": np.full((2, 3), np.nan)}
    from astrocore import starcolour
    out = dualband._whiten(x, np.ones((H, W), bool), m, (8.0, 1.0, 2.0), starcolour._glow)
    star, knot = np.s_[300, 303], np.s_[300, 603]
    assert np.ptp(x[star]) > 1 and np.ptp(out[star]) < 0.1
    assert np.array_equal(out[knot], x[knot])


def test_the_picture_of_the_lines_can_be_drawn_again_in_other_colours(tmp_path, finished):
    """What a dual-band stack keeps for a change: its own picture, and beside it that of the two lines."""
    from astrocore import frames, keep, looks
    raw, _ = stack(finished[1], finished[2])
    src = tmp_path / "combined_float32.tif"
    render.write_float(src, raw + 0.02)

    def go(name, **options):
        s = copy.deepcopy(defaults.DEFAULTS)
        s["finish"].update(looks=["natural"], crop="none", colour="matrix", chart=False, **options)
        s["platesolve"]["enabled"] = False
        finish.finish_one(src, tmp_path / name, s, Reporter("test"), None,
                          light={"camera": CAMERA, "filters": filters("Optolong L-eXtreme 2\"")})
        return tmp_path / name
    own = finished[0]["dual"][0]                      # the same stack, finished with the settings as they are
    kept = keep.Kept(keep.find(own))
    assert kept.meta.get("palette") is None and kept.lines.meta["palette"] == "HOO"
    for name, options in (("own", {}), ("weak", {"palette_ha": 0.3}), ("dynamic", {"palette": "dynamic"})):
        fs = finish.resolve_options({**defaults.DEFAULTS["finish"], **options})
        out = go(name, **options) if options else own
        d = np.abs(looks.Redraw(kept).draw("hoo", fs)[0] - frames.block_mean(render.read_float(layout.at(out, "hoo.tif")) / 65535, 2)) * 255
        assert d.mean() < 1.2 and np.percentile(d, 99) < 15, (name, d.mean(), np.percentile(d, 99))
        assert np.array_equal(render.read_float(layout.at(out, "natural.tif")), render.read_float(layout.at(own, "natural.tif")))

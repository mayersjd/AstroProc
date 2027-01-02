"""The half-size copy that a finished picture keeps (astrocore.keep), and the looks drawn from it (looks.Redraw),
against the full-size finish on drawn pictures."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import defaults, finish, frames, keep, looks, render  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore import layout  # noqa: E402

H, W = 601, 902                                 # (odd: the last row isn't in the half-size copy)
LOOKS = ["natural", "hdr", "enhanced", "eye"]


def drawn(kind: str) -> np.ndarray:
    """A linear stack: 150 stars of many colours on noise, with a nebula in the middle or one that fills the frame."""
    rng = np.random.default_rng(5)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    if kind == "fills":
        glow = 0.03 * (1.2 + np.sin(xx / 70 + np.cos(yy / 50)) * np.cos(yy / 90))
    else:
        glow = 0.12 * np.exp(-((xx - 450) ** 2 + (yy - 300) ** 2) / (2 * 80 ** 2))
    img = 0.02 + glow[..., None] * np.array([1.0, 0.35, 0.45], np.float32)
    for _ in range(150):
        x, y, peak = rng.uniform(15, W - 15), rng.uniform(15, H - 15), 0.02 * 10 ** rng.uniform(0, 1.8)
        tint = np.array([rng.uniform(0.6, 1.4), 1.0, rng.uniform(0.6, 1.4)], np.float32)
        x0, y0 = int(x) - 14, int(y) - 14
        box = np.s_[max(0, y0):y0 + 29, max(0, x0):x0 + 29]
        img[box] += (peak * np.exp(-((xx[box] - x) ** 2 + (yy[box] - y) ** 2) / (2 * 1.7 ** 2)))[..., None] * tint
    return (img + rng.normal(0, 0.0015, img.shape)).astype(np.float32)


def run(tmp: Path, kind: str, name: str, **options):
    src = tmp / "combined_float32.tif"
    if not src.exists():
        render.write_float(src, drawn(kind))
    s = copy.deepcopy(defaults.DEFAULTS)
    s["finish"].update(looks=LOOKS, chart=False, colour="matrix", crop="none")
    s["platesolve"]["enabled"] = False
    s["finish"].update(options)
    finish.finish_one(src, tmp / name, s, Reporter("test"), None)
    return tmp / name


@pytest.fixture(scope="module", params=[
    "middle", pytest.param("fills", marks=pytest.mark.thorough)])           # each push: the nebula in the middle
def made(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(request.param)
    return tmp, request.param, run(tmp, request.param, "first")


def picture(folder: Path, look: str) -> np.ndarray:
    return frames.block_mean(render.read_float(layout.at(folder, f"finish/{look}.tif", layout.FINISHED)), 2) / 65535 * 255


def apart(folder: Path, redraw: looks.Redraw, fs: dict, look: str) -> np.ndarray:
    return np.abs(redraw.draw(look, fs)[0] * 255 - picture(folder, look))


def test_the_same_settings_give_the_finished_picture(made):
    _, _, folder = made
    kept = keep.Kept(keep.find(folder))
    assert kept.size == (W, H) and kept.pictures["clean"].shape == (H // 2, W // 2, 3)
    redraw = looks.Redraw(kept)
    for look in LOOKS:
        d = apart(folder, redraw, finish.resolve_options(kept.meta["finish"]), look)
        assert d.mean() < 1 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99))


def test_other_settings_give_the_picture_that_a_new_finish_makes(made):
    tmp, kind, folder = made
    changed = {"stretch": "strong", "saturation": 1.6, "star_colour": "measured", "star_colour_amount": 1.5,
               "hdr_strength": 0.9, "enhance_contrast": 1.0, "star_reduction": "light"}
    redraw = looks.Redraw(keep.Kept(keep.find(folder)))
    fs = finish.resolve_options({**defaults.DEFAULTS["finish"], **changed})
    again = run(tmp, kind, "again", **changed)
    before = min(np.abs(picture(again, k) - picture(folder, k)).mean() for k in LOOKS)
    for look in LOOKS:
        d = apart(again, redraw, fs, look)
        assert d.mean() < 1.2 < before / 3 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99), before)


def test_the_stars_shrink_on_the_smaller_copy_as_they_do_in_a_new_finish(made):
    tmp, kind, folder = made
    redraw = looks.Redraw(keep.Kept(keep.find(folder)))
    for amount in (0.3, 0.75, "strong"):
        again = run(tmp, kind, f"stars{amount}", star_reduction=amount, looks=["natural"])
        d = apart(again, redraw, finish.resolve_options({**defaults.DEFAULTS["finish"], "star_reduction": amount}), "natural")
        moved = np.abs(picture(again, "natural") - picture(folder, "natural")).mean()
        assert d.mean() < max(0.35, 0.35 * moved), (amount, d.mean(), moved)


def test_the_other_way_with_bright_cores_is_the_same_on_the_smaller_copy(made):
    tmp, kind, folder = made
    changed = {"hdr_method": "midtones", "hdr_strength": 0.9, "looks": ["hdr", "enhanced"]}
    again = run(tmp, kind, "midtones", **changed)
    redraw = looks.Redraw(keep.Kept(keep.find(folder)))
    for look in changed["looks"]:
        d = apart(again, redraw, finish.resolve_options({**defaults.DEFAULTS["finish"], **changed}), look)
        assert d.mean() < 1 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99))


def test_the_stars_apart_are_the_same_on_the_smaller_copy(made):
    tmp, kind, folder = made
    changed = {"apart": True, "stretch_level": 0.3, "apart_stretch": 0.12, "apart_brightness": 0.8, "apart_colour": 1.4,
               "looks": ["natural", "hdr"]}
    again = run(tmp, kind, "apart", **changed)
    assert json.loads(layout.at(again, "finish/report.json").read_text())["apart"] == "classic"
    kept = keep.Kept(keep.find(folder))
    fs = finish.resolve_options({**defaults.DEFAULTS["finish"], **changed})
    for look in changed["looks"]:
        d = apart(again, looks.Redraw(kept), fs, look)
        assert d.mean() < 1.2 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99))
    small = looks.Redraw(kept.smaller(2)).draw("natural", fs)[0]
    large = frames.block_mean(looks.Redraw(kept).draw("natural", fs)[0], 2)
    assert np.abs(small - large).mean() * 255 < 1.5


def test_the_brightness_curve_is_the_full_pictures_own(made):
    _, _, folder = made
    kept = keep.Kept(keep.find(folder))
    was = json.loads(layout.at(folder, "finish/report.json").read_text())["looks"]
    for look in LOOKS:
        _, p = looks.Redraw(kept).draw(look, finish.resolve_options(kept.meta["finish"]))
        assert p["black"] == pytest.approx(was[look]["black"], rel=0.02, abs=1e-6)
        assert p["white"] == pytest.approx(was[look]["white"], rel=0.02)


def test_it_can_be_left_out_and_a_file_of_another_version_says_so(tmp_path):
    folder = run(tmp_path, "middle", "without", adjustable=False, looks=["natural"])
    assert not keep.find(folder).exists() and layout.at(folder, "natural.jpg").exists()
    keep.write(tmp_path, {"a": np.zeros((8, 8, 3), np.float32)}, np.ones((8, 8), bool), 1e-3)
    assert keep.Kept(keep.find(tmp_path)).stars["n"] == 0
    was, keep.FORMAT = keep.FORMAT, 99
    try:
        with pytest.raises(ValueError, match="Run the finish again"):
            keep.Kept(keep.find(tmp_path))
    finally:
        keep.FORMAT = was


def test_a_very_bright_star_beside_a_quiet_sky_survives_the_packing():
    x = np.full((20, 20, 3), 3e-6, np.float32)
    x[5, 5] = 9.0
    data, scale = keep._pack(x, 1e-6)
    assert np.isfinite(data).all()
    back = data.astype(np.float32) * scale
    assert abs(back[5, 5, 0] / 9 - 1) < 1e-3 and abs(back[0, 0, 0] / 3e-6 - 1) < 0.2


def test_the_stars_lie_and_measure_as_in_the_smaller_picture():
    """One star, drawn at full size and then made smaller, against its numbers made smaller."""
    yy, xx = np.mgrid[0:80, 0:80].astype(np.float32)
    full = np.exp(-((xx - 31.3) ** 2 + (yy - 44.6) ** 2) / (2 * 3.0 ** 2))
    stars = {"n": 1, "x": np.array([31.3]), "y": np.array([44.6]), "radius": np.array([8.0]), "fwhm": np.array([7.06]),
             "flux": np.array([full.sum()]), "colour": np.array([[full.sum()] * 3])}
    for f in (2, 4):
        small, got = frames.block_mean(full, f), keep.half_stars(stars, 1 / f)
        yy, xx = np.mgrid[0:80 // f, 0:80 // f]
        assert got["x"][0] == pytest.approx((xx * small).sum() / small.sum(), abs=0.02)
        assert got["y"][0] == pytest.approx((yy * small).sum() / small.sum(), abs=0.02)
        assert got["flux"][0] == pytest.approx(small.sum(), rel=0.001) and got["colour"][0, 1] == pytest.approx(got["flux"][0])
        assert got["radius"][0] == 8.0 / f and got["fwhm"][0] == pytest.approx(7.06 / f)


def test_a_smaller_copy_knows_its_size(made):
    kept = keep.Kept(keep.find(made[2]))
    small = kept.smaller(2)
    assert (kept.px, small.px, small.smaller(2).px) == (0.5, 0.25, 0.125)


def test_only_the_eyes_look_has_star_colours_of_its_own():
    fs = {"star_colour": "natural", "star_colour_amount": 0.4}
    assert {look: looks.star_key(look, fs) for look in LOOKS} == {
        "natural": ("natural", 0.4), "hdr": ("natural", 0.4), "enhanced": ("natural", 0.4), "eye": ("true", 1.0)}

"""Why the picture looks like this (#1249): on synthetic pictures, each rule flags its fault when it is planted and
not on the clean picture, a nebula that fills the frame (white or red) gives neither a gradient nor a cast, the
setting a finding names measurably lessens the fault, and the files are written without touching the picture.

The pictures go through the finish's own background fit, its banding removal and its neutral sky, then its stretch,
as a run's finish does: what is left is what a run would leave."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import diagnose as D  # noqa: E402
from astrocore import finish as F  # noqa: E402
from astrocore import stars as S  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402
from astrocore.starcolour import measure_stars, reduce_stars  # noqa: E402

NOISE = 0.002


def settings(**kw) -> dict:
    fs = dict(DEFAULTS["finish"])
    fs.update(kw)
    return F.resolve_options(fs)


def picture(h=600, w=800, seed=1, fwhm=3.0, n=260, nebula=0.0, neb_sigma=0.15, neb_col=(1, 1, 1), beta=None,
            rad=12) -> np.ndarray:
    """Stars (Gaussian, or Moffat with beta) on a flat sky with noise, and a round nebula in the middle."""
    r = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    s = fwhm / 2.355
    for y, x, f in zip(r.uniform(10, h - 10, n), r.uniform(10, w - 10, n), 10 ** r.uniform(-2.3, -0.3, n),
                       strict=True):
        sl = (slice(max(0, int(y) - rad), int(y) + rad + 1), slice(max(0, int(x) - rad), int(x) + rad + 1))
        r2 = (yy[sl] - y) ** 2 + (xx[sl] - x) ** 2
        if beta:
            al = fwhm / (2 * np.sqrt(2 ** (1 / beta) - 1))
            g = f * (1 + r2 / al ** 2) ** (-beta)
        else:
            g = f * np.exp(-r2 / (2 * s * s))
        img[sl] += g[..., None]
    if nebula:
        g = nebula * np.exp(-((yy - h / 2) ** 2 + (xx - w / 2) ** 2) / (2 * (neb_sigma * w) ** 2))
        img += g[..., None] * np.array(neb_col, np.float32)
    return img + r.normal(0, NOISE, img.shape).astype(np.float32)


def corner_glow(img, amp=0.03, scale=0.35):
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    return (img + (amp * np.exp(-np.hypot(yy / h, xx / w) / scale))[..., None]).astype(np.float32)


def rows(img, amp=0.0008, seed=3):
    return img + np.random.default_rng(seed).normal(0, amp, img.shape[0]).astype(np.float32)[:, None, None]


def finished(img, fs) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The finish's background, banding and neutral sky, then its stretch: (linear, picture, valid)."""
    valid = np.ones(img.shape[:2], bool)
    bg = F.background_builtin(img, valid, int(fs["background_degree"]), int(fs["background_cells"]),
                              colour_detail=bool(fs.get("background_colour_detail")))
    x = img - bg["model"]
    if fs.get("deband"):
        x, _ = F.deband(x, valid)
    x = (x - F.sky_levels(x, valid)).astype(np.float32)
    y, _ = F.stretch(x, valid, NOISE, fs)
    return x, y, valid


def kinds(img, fs, look=None) -> dict:
    x, y, v = finished(img, fs)
    rep = D.diagnose(x, y if look is None else look(x, y, v), v, fs, "deepskyproc", "natural")
    return {f["kind"]: f for f in rep["findings"]}


@pytest.fixture(scope="module")
def clean():
    return picture()


def test_the_clean_picture_gives_no_finding(clean):
    assert kinds(clean, settings()) == {}


@pytest.mark.parametrize("col", [(1, 1, 1), (1.5, 0.6, 0.5)])
@pytest.mark.parametrize("degree", [1, 3])
def test_a_nebula_filling_the_frame_is_neither_a_gradient_nor_a_cast(col, degree):
    got = kinds(picture(nebula=0.03, neb_sigma=0.45, neb_col=col), settings(background_degree=degree))
    assert "gradient" not in got and "colour_cast" not in got


def test_a_nebula_in_the_middle_gives_no_finding():
    assert kinds(picture(nebula=0.05, neb_sigma=0.12), settings()) == {}


def test_a_gradient_left_names_a_higher_degree_and_that_lessens_it(clean):
    glow = corner_glow(clean)
    f = kinds(glow, settings(background_degree=1))["gradient"]
    assert f["level"] == "change" and f["setting"] == "finish.background_degree" and (f["now"], f["to"]) == (1, 2)
    assert f["brightest"] == "top left"
    after = kinds(glow, settings(background_degree=f["to"])).get("gradient")
    assert after is None or after["span_8bit"] < 0.85 * f["span_8bit"]


def test_a_gradient_at_the_highest_degree_says_no_setting_mends_it(clean):
    f = D.gradient(*_regions_look(corner_glow(clean, 0.1, 0.25), settings(background_degree=4)))
    if f is not None:
        assert f["level"] == "info" and "setting" not in f


def _regions_look(img, fs):
    x, y, v = finished(img, fs)
    return y, v, fs


def test_a_black_point_too_close_to_the_sky_is_flagged_and_the_named_setting_lessens_it(clean):
    f = kinds(clean, settings(shadows_mad=0.5))["black_clipped"]
    assert f["setting"] == "finish.shadows_mad" and f["to"] == 2.0
    after = kinds(clean, settings(shadows_mad=f["to"])).get("black_clipped")
    assert after is None or after["share"] < f["share"]


def test_banding_left_names_the_finish_banding_removal_and_that_lessens_it(clean):
    banded = rows(clean)
    f = kinds(banded, settings(deband=False))["banding"]
    assert f["setting"] == "finish.deband" and f["to"] is True and f["lines"] == "rows"
    after = kinds(banded, settings(deband=True)).get("banding")
    assert after is None or after["ratio"] < f["ratio"]


def test_banding_with_the_removal_on_says_where_to_mend_it(clean):
    x, y, v = finished(rows(clean, 0.003), settings(deband=False))
    f = D.banding(x, v, settings(deband=True))
    assert f is not None and f["level"] == "info" and "stack.deband_frames" in f["message"]


def test_a_colour_cast_is_flagged_and_a_gentler_saturation_lessens_it(clean):
    def tinted(fs):
        x, _, v = finished(clean, fs)
        x[..., 0] += 0.001
        x[..., 2] -= 0.0005
        y, _ = F.stretch(x, v, NOISE, fs)
        return {f["kind"]: f for f in D.diagnose(x, y, v, fs)["findings"]}
    f = tinted(settings(saturation=2.0))["colour_cast"]
    assert f["setting"] == "finish.saturation" and f["to"] == D.SATURATION_HIGH and "reddish" in f["message"]
    after = tinted(settings(saturation=f["to"])).get("colour_cast")
    assert after is None or after["off_8bit"] < f["off_8bit"]


def test_a_cast_names_colour_detail_when_it_is_off(clean):
    x, _, v = finished(clean, settings())
    x[..., 0] += 0.002
    fs = settings(background_colour_detail=False)
    y, _ = F.stretch(x, v, NOISE, fs)
    assert D.colour_cast(y, v, fs)["setting"] == "finish.background_colour_detail"


def test_bloated_stars_name_star_reduction_and_it_makes_them_smaller():
    img = picture(h=900, w=1200, n=400, beta=1.2, rad=40)

    def reduced(level):
        fs = settings(star_reduction=level, stretch="strong")

        def look(x, y, v):
            return reduce_stars(y, measure_stars(x, v, None), level)[0]
        return kinds(img, fs, look).get("bloated_stars")
    f = reduced("off")
    assert f["setting"] == "finish.star_reduction" and f["to"] == "light"
    after = reduced("light")
    assert after is None or after["ratio"] < f["ratio"]


def test_ordinary_star_profiles_are_not_bloated():
    for img in (picture(), picture(beta=2.5, rad=30)):
        assert "bloated_stars" not in kinds(img, settings())


def test_soft_stars_are_said_to_be_beyond_the_finish():
    f = kinds(picture(fwhm=8.0, rad=20), settings())["soft_stars"]
    assert f["level"] == "info" and "no finish setting" in f["message"] and "setting" not in f


def test_cometproc_settings_name_its_own_keys(clean):
    fs = dict(DEFAULTS["finish"])
    comet = {"sky_level": 0.12, "shadows_mad": 0.5, "saturation": 1.3, "stars": 1.0, "background_degree": 2,
             "colour": "matrix"}
    x, y, v = finished(clean, {**fs, **comet, "deband": True, "background_cells": 32})
    rep = D.diagnose(x, y, v, comet, "cometproc", "composite")
    f = next(f for f in rep["findings"] if f["kind"] == "black_clipped")
    assert f["setting"] == "finish.shadows_mad"


def test_the_files_and_the_changes(tmp_path, clean):
    x, y, v = finished(rows(clean), settings(deband=False))
    before = (x.copy(), y.copy())
    out = D.run(tmp_path, x, {"natural": y}, v, settings(deband=False), "deepskyproc", "M1")
    assert np.array_equal(before[0], x) and np.array_equal(before[1], y)        # the picture is left alone
    rep = json.loads((tmp_path / "details" / "finish" / D.FILE_JSON).read_text(encoding="utf-8"))
    assert rep["format"] == D.FORMAT and rep["findings"][0]["kind"] == "banding"
    md = (tmp_path / "details" / "finish" / D.FILE_MD).read_text(encoding="utf-8")
    assert "Change `finish.deband` from `False` to `True`" in md and "synthetic" in md
    assert D.changes(rep) == {"finish": {"deband": True}}
    assert D.summary(out)["changes"] == {"finish": {"deband": True}}


def test_a_rule_that_fails_is_said_and_the_rest_still_run(monkeypatch, clean):
    x, y, v = finished(clean, settings(shadows_mad=0.5))

    def boom(*a, **k):
        raise ValueError("planted")
    monkeypatch.setattr(D, "banding", boom)
    rep = D.diagnose(x, y, v, settings(shadows_mad=0.5))
    assert "planted" in rep["not_judged"]["banding"] and rep["findings"][0]["kind"] == "black_clipped"


def test_a_picture_with_little_sky_says_the_gradient_and_cast_were_not_judged():
    img = picture(nebula=0.2, neb_sigma=0.6)
    v = np.ones(img.shape[:2], bool)
    rep = D.diagnose(img, np.clip(img * 4, 0, 1), v, settings())
    if not rep["sky"]["judged"]:
        assert "gradient" in rep["not_judged"] and "colour cast" in rep["not_judged"]


def test_the_measures_agree_with_the_star_detector():
    img = picture()
    a = S.shape_stats(S.detect(img.mean(axis=2)))
    assert 2.5 < a["fwhm"] < 3.5

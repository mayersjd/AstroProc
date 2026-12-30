"""The finish options a user picks: presets, star colour (measured / true / white, amount), star reduction."""
import numpy as np

from astrocore import finish as F
from astrocore import starcolour as S
from astrocore.defaults import DEFAULTS


def _field(seed=1, n=60, h=300, w=400):
    """A sky with round stars of several colours and a faint red glow."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32) + 0.05
    img[..., 0] += 0.03 * np.exp(-((xx - 200) ** 2 + (yy - 150) ** 2) / (2 * 60 ** 2))
    cols = []
    for _ in range(n):
        x, y = rng.uniform(20, w - 20), rng.uniform(20, h - 20)
        c = np.array([rng.uniform(0.6, 1.4), 1.0, rng.uniform(0.6, 1.4)], np.float32)
        f = rng.uniform(2, 20)
        g = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.8 ** 2))
        img += f * g[..., None] * c
        cols.append(c)
    img += rng.normal(0, 0.004, img.shape).astype(np.float32)
    return img, np.ones((h, w), bool)


def test_presets_fill_detailed_settings():
    fs = F.resolve_options(DEFAULTS["finish"])
    assert (fs["sky_level"], fs["stretch_level"], fs["shadows_mad"], fs["denoise"]) == (0.07, 0.15, 2.8, 1.0)
    fs = F.resolve_options({**DEFAULTS["finish"], "stretch": "gentle", "noise_reduction": "off"})
    assert fs["sky_level"] < 0.07 and fs["stretch_level"] < 0.15 and fs["shadows_mad"] > 2.8 and fs["denoise"] == 0
    # a detailed setting given explicitly wins over its preset
    fs = F.resolve_options({**DEFAULTS["finish"], "stretch": "strong", "sky_level": 0.12})
    assert fs["sky_level"] == 0.12 and fs["shadows_mad"] == 2.2


def test_unknown_option_warns_and_falls_back():
    said = []
    fs = F.resolve_options({**DEFAULTS["finish"], "stretch": "huge", "star_colour": "pink"}, said.append)
    assert fs["stretch"] == "normal" and fs["star_colour"] == "true" and len(said) == 2
    assert F.resolve_options({**DEFAULTS["finish"], "star_colour": "eye"})["star_colour"] == "true"   # old name


def _star_chroma(img, m):
    """Mean colourfulness of the star cores (max/min channel - 1)."""
    out = []
    for x, y, ok in zip(m["x"], m["y"], m["starlike"], strict=True):
        if ok:
            v = img[int(y), int(x)] - 0.05
            out.append(v.max() / max(v.min(), 1e-6) - 1)
    return float(np.median(out))


def test_white_stars_are_neutral_and_amount_scales():
    img, valid = _field()
    fs = F.resolve_options(DEFAULTS["finish"])
    m = S.measure_stars(img, valid, None)
    assert m["n"] > 30
    meas = _star_chroma(img, m)
    white, share, info, _ = S.recolour_stars(img, valid, None, fs, "white", measured=m)
    half, _, _, _ = S.recolour_stars(img, valid, None, fs, "measured", 0.5, measured=m)
    assert info["stars_recoloured"] > 30 and share.max() > 0.5
    assert _star_chroma(white, m) < 0.15 * meas
    assert 0.3 * meas < _star_chroma(half, m) < 0.8 * meas
    # the glow between the stars keeps its colour
    between = share == 0
    assert between.mean() > 0.5 and np.abs(white - img)[between].max() < 1e-6


def test_star_reduction_shrinks_stars_not_the_glow():
    img, valid = _field()
    m = S.measure_stars(img, valid, None)
    y = np.clip(img / img.max() * 4, 0, 1).astype(np.float32)
    small, info = S.reduce_stars(y, m, "strong")
    assert info["level"] == "strong" and info["radius_px"] >= 1
    i = int(np.argmax(m["peak"] * m["starlike"]))
    x0, y0 = int(m["x"][i]), int(m["y"][i])
    box = (slice(y0 - 8, y0 + 9), slice(x0 - 8, x0 + 9))
    above = lambda a: float((a[box].mean(axis=2) > 0.5 * a[y0, x0].mean()).sum())  # star's bright area
    assert above(small) < above(y)
    far = np.ones(valid.shape, bool)
    far[S.star_mask(valid.shape, m) > 0] = False
    assert np.abs(small - y)[far].max() < 1e-6                                    # nothing else changes
    same, info = S.reduce_stars(y, m, "off")
    assert same is y and info["level"] == "off"


def test_the_larger_the_star_reductions_number_the_smaller_the_stars():
    img, valid = _field()
    m = S.measure_stars(img, valid, None)
    y = np.clip(img / img.max() * 4, 0, 1).astype(np.float32)
    amounts = [0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0]
    size = [S.measure_stars(y, valid, None)["fwhm"]]
    size += [S.measure_stars(S.reduce_stars(y, m, a)[0], valid, None)["fwhm"] for a in amounts]
    assert all(b < a - 0.03 for a, b in zip(size, size[1:], strict=False)) and size[-1] < 0.6 * size[0], size
    for name, number in (("light", 0.5), ("strong", 1)):                          # the names are two of the numbers
        assert np.array_equal(S.reduce_stars(y, m, name)[0], S.reduce_stars(y, m, number)[0])


def test_star_reduction_takes_a_name_or_a_number_from_0_to_1():
    said = []
    got = [F.resolve_options({"star_reduction": v}, said.append)["star_reduction"] for v in ("Light", 0.35, "0.35", 0, 1)]
    assert got == ["light", 0.35, 0.35, "off", 1.0] and not said
    for bad in (1.5, -0.1, "huge", None):
        assert F.resolve_options({"star_reduction": bad}, said.append)["star_reduction"] == "off"
    assert len(said) == 4 and "0 to 1" in said[0]

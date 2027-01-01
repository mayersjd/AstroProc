"""A narrowband picture's lines in other colours (finish.palette), on drawn lines whose places are known."""
import copy

import numpy as np
import pytest

from astrocore import defaults, finish, frames, keep, layout, looks, palettes, render
from astrocore.events import Reporter

H, W, NOISE = 401, 602, 3e-4
SPOTS = {"Ha": (150, 200), "OIII": (300, 200), "SII": (450, 200), "both": (300, 330)}     # x, y


def lines() -> dict[str, np.ndarray]:
    """Each line's light: a round nebula of its own, and one where H-alpha and OIII are both bright."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def spot(name):
        x, y = SPOTS[name]
        return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 30 ** 2))
    return {"Ha": 0.02 * (spot("Ha") + spot("both")), "OIII": 0.02 * (spot("OIII") + spot("both")), "SII": 0.02 * spot("SII")}


def of(y: np.ndarray, spot: str, by: float = 1.0) -> np.ndarray:
    x0, y0 = (round(v * by) for v in SPOTS[spot])
    return np.median(y[y0 - 4:y0 + 5, x0 - 4:x0 + 5].reshape(-1, 3), axis=0)


def of_lines(name: str) -> np.ndarray:
    ln = lines()
    return np.dstack([ln[palettes.LINE[c]] for c in name]).astype(np.float32)


@pytest.mark.parametrize("own", ["SHO", "HOO"])
@pytest.mark.parametrize("want", ["SHO", "HSO", "OHS", "HOO"])
def test_each_palette_puts_the_lines_where_its_name_says(own, want):
    x, valid = of_lines(own), np.ones((H, W), bool)
    y = palettes.mixed(x, own, {"palette": want}, palettes.ranges(x, valid, own))
    if set(want) <= set(own):
        assert want == own or want in palettes.choices_for(own)
        assert np.array_equal(y, of_lines(want))
    else:
        assert want not in palettes.choices_for(own) and np.array_equal(y, x), "without SII it stays as it is"


def test_a_line_s_strength():
    x, valid = of_lines("SHO"), np.ones((H, W), bool)
    span = palettes.ranges(x, valid, "SHO")
    assert palettes.mixed(x, "SHO", {"palette": "own", "palette_ha": 1.0}, span) is x, "nothing asked for, nothing done"
    y = palettes.mixed(x, "SHO", {"palette_ha": 0.5, "palette_sii": 0, "palette_oiii": 2}, span)
    assert np.allclose(y, x * np.float32([0, 0.5, 2]))


def test_the_dynamic_mix_goes_by_how_bright_the_lines_are():
    valid = np.ones((H, W), bool)
    for own in ("SHO", "HOO"):
        x = of_lines(own)
        y = palettes.mixed(x, own, {"palette": "dynamic"}, palettes.ranges(x, valid, own))
        r, g, b = of(y, "Ha")
        assert r > 0.018 and g < 0.001 and b < 0.001, "H-alpha alone is red"
        r, g, b = of(y, "OIII")
        assert g > 0.018 and b > 0.018 and r < 0.002, "OIII alone is green and blue"
        r, g, b = of(y, "both")
        assert min(g, b) > 0.018 and (r > 0.018 if own == "HOO" else r < 0.004), "with both, green is H-alpha, and red SII's"
    assert of(y, "SII").max() < 0.001
    x = of_lines("SHO")
    assert of(palettes.mixed(x, "SHO", {"palette": "dynamic"}, palettes.ranges(x, valid, "SHO")), "SII").max() < 0.002, \
        "SII alone, without OIII, isn't shown"


def test_the_dynamic_mixs_numbers():
    """Worked by hand: each line's sky is 0 and its brightest light 0.04, so light of 0.01 is shown at 0.5, the root of a
    quarter. Red has 0.5 ** 0.5 = 0.7071 of SII beside H-alpha, green 0.25 ** 0.75 = 0.3536 of H-alpha beside OIII."""
    x = np.full((40, 40, 3), 0.01, np.float32) * np.float32([1.2, 1, 1])                        # SII, H-alpha, OIII
    y = palettes.mixed(x, "SHO", {"palette": "dynamic", "palette_ha": 1.0}, dict.fromkeys(("SII", "Ha", "OIII"), (0.0, 0.04)))
    assert np.allclose(y[20, 20], [0.7071 * 0.012 + 0.2929 * 0.01, 0.01, 0.01], atol=2e-6)
    x[..., 2] = 0.0025                                                                          # OIII shown at 0.25
    y = palettes.mixed(x, "SHO", {"palette": "dynamic"}, dict.fromkeys(("SII", "Ha", "OIII"), (0.0, 0.04)))
    red, green = 0.25 ** 0.75, 0.125 ** 0.875
    assert np.allclose(y[20, 20], [red * 0.012 + (1 - red) * 0.01, green * 0.01 + (1 - green) * 0.0025, 0.0025], atol=2e-6)


def stack() -> np.ndarray:
    rng = np.random.default_rng(4)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    img = 0.01 + of_lines("SHO")
    for _ in range(50):
        x, y, f = rng.uniform(15, W - 15), rng.uniform(15, H - 15), 10 ** rng.uniform(-1.9, -0.4)
        if min(np.hypot(x - a, y - b) for a, b in SPOTS.values()) < 20:
            continue                                                # the nebulae's middles are measured without a star
        img += (f * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.7 ** 2)))[..., None]
    return (img + rng.normal(0, NOISE, img.shape)).astype(np.float32)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("palette")
    render.write_float(tmp / "combined_float32.tif", stack())

    def go(name, **options):
        s = copy.deepcopy(defaults.DEFAULTS)
        s["finish"].update(looks=["natural", "hdr"], chart=False, colour="matrix", crop="none", **options)
        s["platesolve"]["enabled"] = False
        if not (tmp / name).exists():
            finish.finish_one(tmp / "combined_float32.tif", tmp / name, s, Reporter("test"), None, palette="SHO")
        return tmp / name
    return go


def picture(folder, look="natural"):
    return render.read_float(layout.at(folder, f"finish/{look}.tif", layout.FINISHED)) / 65535


def hue(c) -> str:
    """The colours of a spot that are clearly above its weakest one."""
    return "".join(k for k, v in zip("RGB", c, strict=True) if v > c.min() + 0.6 * (c.max() - c.min()))


@pytest.mark.parametrize("options, colours", [
    ({}, {"Ha": "G", "OIII": "B", "SII": "R", "both": "GB"}),
    ({"palette": "HOO"}, {"Ha": "R", "OIII": "GB"}),
    ({"palette": "hso"}, {"Ha": "R", "OIII": "B", "SII": "G"})])
def test_a_finish_gives_the_stated_colours(run, options, colours):
    y = picture(run("-".join(options.values()) or "own", **options))
    assert {k: hue(of(y, k)) for k in colours} == colours


def test_a_finish_with_the_dynamic_mix(run):
    """The little that the sky model leaves of the other line gives some green to H-alpha, and takes some from OIII."""
    y = picture(run("dynamic", palette="dynamic"))
    r, g, b = of(y, "Ha")
    assert r > 1.3 * g and g > 5 * b
    r, g, b = of(y, "OIII")
    assert b >= g > 0.5 * b and r < 0.1
    r, g, b = of(y, "both")
    assert min(g, b) > 0.8 and r < 0.1


@pytest.mark.parametrize("options", [
    {}, {"palette": "HOO"}, {"palette": "dynamic", "palette_oiii": 1.6}, {"palette_ha": 0.4},
    {"palette": "HOO", "apart": True, "apart_stretch": 0.1}])
def test_the_smaller_copy_draws_what_a_new_finish_makes(run, options):
    kept = keep.Kept(keep.find(run("own")))
    again = run("-".join(map(str, options.values())) or "own", **options)
    fs = finish.resolve_options({**defaults.DEFAULTS["finish"], **options})
    for look in ("natural", "hdr"):
        d = np.abs(looks.Redraw(kept).draw(look, fs)[0] - frames.block_mean(picture(again, look), 2)) * 255
        assert d.mean() < 1 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99))


@pytest.mark.parametrize("palette", ["HOO", "dynamic"])
def test_the_stars_keep_their_colour_whatever_the_palette(run, palette):
    """The stars and what is right round them: a star on the H-alpha nebula gets no rim in the colour that it had."""
    a, b = picture(run("own")), picture(run(palette, palette=palette))
    stars = keep.Kept(keep.find(run("own"))).stars
    bright = np.argsort(-stars["peak"])[:25]
    at = [(round(2 * stars["y"][i] + 0.5), round(2 * stars["x"][i] + 0.5)) for i in bright]
    assert np.median([np.abs(a[p] - b[p]).max() for p in at]) < 0.03
    assert np.median([np.ptp(b[p]) for p in at]) < 0.05, "nearly white: nothing told their colours"
    yy, xx = np.mgrid[0:H, 0:W]
    ha = np.hypot(xx - SPOTS["Ha"][0], yy - SPOTS["Ha"][1]) < 35
    assert ha.sum() > 3000 and (b[ha][:, 1] - b[ha][:, 0]).max() < 0.1, "the nebula and its stars have no green in them"


def test_the_smaller_copy_knows_the_new_noise():
    """Weaker and stronger lines have less and more noise, which the stretch goes by."""
    rng = np.random.default_rng(7)
    full = np.full((200, 300, 3), 0.1, np.float32) + rng.normal(0, 0.01, (200, 300, 3)).astype(np.float32)
    kept = keep.Kept.__new__(keep.Kept)
    kept.valid = np.ones((100, 150), bool)
    at = np.arange(200 * 300)
    kept._at = (at // 300 // 2, at % 300 // 2)
    after = full * np.float32([0.2, 1, 2])
    got = kept.remixed(full.mean(axis=2).ravel(), frames.block_mean(full, 2), frames.block_mean(after, 2))
    want = after.mean(axis=2)
    assert abs(got.mean() / want.mean() - 1) < 0.001 and abs(got.std() / want.std() - 1) < 0.03

"""The cleaner finish: a clean dark sky, the sky darkened by a curve that keeps faint
signal, an edge tint removed with the sky's colour, and a colour balance that doesn't trust
stars inside a bright nebula."""
import json

import numpy as np
import pytest

from astrocore import finish as F
from astrocore import stars as S
from astrocore.defaults import DEFAULTS
from astrocore.starcolour import measure_stars, recolour_stars


def _sky_with_nebula(seed=2, h=360, w=540, blotch=0.01, noise=0.02):
    """Flat sky (0) with blotchy noise, a faint round nebula, a few stars and dark specks."""
    import cv2
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    neb = 0.25 * np.exp(-((xx - 150) ** 2 + (yy - 180) ** 2) / (2 * 45 ** 2))
    img = np.zeros((h, w, 3), np.float32)
    img += neb[..., None] * np.array([1.4, 0.8, 1.0], np.float32)
    bl = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 5.0)
    img += (blotch / bl.std() * bl)[..., None]
    img += rng.normal(0, noise, img.shape).astype(np.float32)
    stars = []
    for _ in range(25):
        x, y = rng.uniform(300, w - 15), rng.uniform(15, h - 15)
        g = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2))
        img += 2.0 * g[..., None]
        stars.append((int(round(y)), int(round(x))))
    specks = [(int(rng.uniform(20, h - 20)), int(rng.uniform(300, w - 20))) for _ in range(30)]
    for y, x in specks:
        img[y, x] -= 0.4
    return img, np.ones((h, w), bool), neb, stars, specks


def _blotch(L, mask):
    import cv2
    m = cv2.GaussianBlur(L, (0, 0), 6.0)
    return float(np.std(m[mask]))


def test_clean_background_smooths_sky_only():
    img, valid, neb, stars, specks = _sky_with_nebula()
    fs = F.resolve_options(DEFAULTS["finish"])
    out, signal, info = F.clean_background(img, valid, 0.02, fs)
    assert info["applied"]
    sky = np.zeros(valid.shape, bool)
    sky[20:-20, 320:-20] = True
    for y, x in stars:
        sky[max(0, y - 20):y + 21, max(0, x - 20):x + 21] = False
    L0, L1 = img.mean(axis=2), out.mean(axis=2)
    assert _blotch(L1, sky) < 0.8 * _blotch(L0, sky)          # blotches in the sky reduced (5 px ones partly)
    assert info["sky_noise_after"] < 0.4 * info["sky_noise_before"]   # the fine grain much more
    # the nebula's core and the stars are untouched
    core = neb > 0.15
    assert np.abs(out - img)[core].mean() < 0.002 and np.abs(out - img)[core].max() < 0.05
    for y, x in stars:
        assert abs(L1[y, x] - L0[y, x]) < 0.05 * L0[y, x]
    # dark specks filled
    assert np.median([L1[y, x] for y, x in specks]) > -0.1
    assert signal[core].min() > 0.99 and signal[sky].mean() < 0.3


def test_clean_background_off():
    img, valid, *_ = _sky_with_nebula()
    out, signal, info = F.clean_background(img, valid, 0.02, {**DEFAULTS["finish"], "background_smoothing": 0})
    assert not info["applied"] and out is img


def test_darken_sky_curve():
    y = np.linspace(0, 1, 2001).astype(np.float32)
    d = F.darken_sky(y, 0.15, 0.07)
    assert np.all(np.diff(d) >= 0)                              # monotonic
    assert abs(float(np.interp(0.15, y, d)) - 0.07) < 1e-3      # the sky lands at sky_level
    assert d[-1] == 1.0 and d[0] == 0.0
    # faint signal just above the sky stands out from it as much as before, or more (relative to the sky)
    s0, s1 = np.interp([0.15, 0.20], y, d)
    assert (s1 - s0) / s0 > (0.20 - 0.15) / 0.15 and (s1 - s0) > 0.9 * (0.20 - 0.15)
    # bright parts nearly unchanged
    assert abs(float(np.interp(0.6, y, d)) - 0.6) < 0.03
    assert np.array_equal(F.darken_sky(y, 0.07, 0.07), y)


def test_a_stronger_stretch_never_shows_a_part_darker():
    """From a stretch_level of 0.2 up, for skies from near the black point to a bright one (#1578): the stretched and
    darkened brightness of parts from just above the sky to 300 times as bright."""
    levels = np.arange(0.20, 0.501, 0.02)
    for sky_level in (0.03, 0.07, 0.12):
        for x0 in (3e-4, 1e-3, 3e-3, 0.01, 0.03, 0.1):
            x = np.geomspace(1.05, min(300, 1 / x0), 60) * x0
            shown = []
            for level in levels:
                a = F._solve_asinh(x0, level)
                shown.append(F.darken_sky(np.arcsinh(a * x) / np.arcsinh(a), level, sky_level))
            steps = np.diff(np.array(shown), axis=0)
            assert steps.min() > -1 / 1020, (sky_level, x0, steps.min())             # a quarter of a level of 255
            assert shown[-1][20] > shown[0][20] + 0.03, "0.5 shows the faint parts clearly brighter than 0.2"


def test_natural_sky_level_dark():
    img, valid, *_ = _sky_with_nebula(noise=0.01)
    fs = F.resolve_options(DEFAULTS["finish"])
    out, p = F.stretch_natural(img, valid, 0.01, fs)
    sky = out[20:-20, 320:-20].mean(axis=2)
    lvl = float(np.median(sky)) * 255
    assert 8 <= lvl <= 30, lvl                                  # about 10-25 of 255


def test_edge_tint_removed_nebula_kept():
    h, w = 400, 600
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(5)
    img = np.full((h, w, 3), 10.0, np.float32) + rng.normal(0, 0.5, (h, w, 3)).astype(np.float32)
    img[..., 0] += 0.15 * np.clip(1 - xx / 150.0, 0, 1) ** 2    # red rising over the last quarter of the left edge
    neb = 0.6 * np.exp(-((xx - 380) ** 2 + (yy - 200) ** 2) / (2 * 50 ** 2))
    img[..., 0] += neb
    valid = np.ones((h, w), bool)
    bg = F.background_builtin(img, valid, 3, 32, colour_detail=True)
    x = img - bg["model"]
    rg = x[..., 0] - x[..., 1]
    assert bg["colour_detail"]["applied"]
    before = img[..., 0] - img[..., 1]
    assert float(np.median(rg[:, 10:40])) < 0.4 * float(np.median(before[:, 10:40]))   # most of the edge tint gone
    assert float(np.median(rg[180:220, 360:400])) > 0.4          # the nebula keeps its colour
    bg0 = F.background_builtin(img, valid, 3, 32)
    assert "colour_detail" not in bg0


def test_balance_ignores_stars_in_nebula_and_uses_camera(tmp_path):
    settings = json.loads(json.dumps(DEFAULTS))
    book = F.ColourBook(tmp_path, settings)
    book.record("Cam|200mm", "M42", [0.73, 1.0, 1.44], 380, 380)
    book.record("Cam|telescope", "M45", [0.5, 1.0, 0.9], 72)      # old row, few stars: not trusted
    assert book.reference("Cam|telescope") is None
    ref = book.camera_reference("Cam|telescope")
    assert ref and ref["optics"] == ["200mm"] and abs(ref["gains"][2] - 1.44) < 1e-6
    fs = F.resolve_options(DEFAULTS["finish"])
    g, info = F.choose_balance(np.array([0.54, 1.0, 0.86]), 72, ref, "auto", fs, dark_stars=12)
    assert info["source"] == "equipment" and abs(g[0] - 0.73) < 1e-6
    assert "dark sky" in info["note"] and info["equipment_optics"] == ["200mm"]
    g2, info2 = F.choose_balance(np.array([0.72, 1.0, 1.40]), 300, ref, "auto", fs, dark_stars=250)
    assert info2["source"] == "image"


def test_deband_rows_that_change_along_the_row():
    """Row banding whose level drifts from one side of the frame to the other (undithered frames
    that drifted along the rows keep it): the windowed pass removes what a whole-row offset can't."""
    rng = np.random.default_rng(9)
    h, w = 300, 1200
    img = rng.normal(0, 1.0, (h, w, 3)).astype(np.float32) + 10
    a = rng.normal(0, 0.5, h).astype(np.float32)               # each row's level on the left ...
    b = rng.normal(0, 0.5, h).astype(np.float32)               # ... and on the right
    t = np.linspace(0, 1, w, dtype=np.float32)
    band = a[:, None] * (1 - t)[None, :] + b[:, None] * t[None, :]
    img += band[..., None]
    valid = np.ones((h, w), bool)

    def residual(x):
        L = x.mean(axis=2) - 10
        segs = [L[:, i * 150:(i + 1) * 150].mean(axis=1) for i in range(8)]
        truth = [band[:, i * 150:(i + 1) * 150].mean(axis=1) for i in range(8)]
        return float(np.mean([np.std(s - s.mean() - (0 * tr)) for s, tr in zip(segs, truth, strict=True)]))

    before = residual(img)
    g, info_g = F.deband(img, valid, local=False)
    loc, info_l = F.deband(img, valid, local=True)
    assert info_g["rows"] and info_l["rows"] and info_l["rows_local"]["applied"]
    assert residual(loc) < 0.6 * residual(g) < 0.8 * before
    assert not info_l["columns"]


def test_deband_without_a_yardstick_does_nothing():
    """A frame too short for any diagonal to reach 200 usable pixels has nothing to compare its rows
    with: the ratio is reported as not measured and nothing is removed, instead of a ratio against
    zero that looked like enormous banding (#459)."""
    rng = np.random.default_rng(4)
    h, w = 150, 900
    img = rng.normal(0, 1.0, (h, w, 3)).astype(np.float32) + 10
    img += rng.normal(0, 0.5, h).astype(np.float32)[:, None, None]       # real row banding
    out, info = F.deband(img, np.ones((h, w), bool), local=False)
    assert info["rows_ratio"] is None and info["columns_ratio"] is None
    assert not info["rows"] and not info["columns"] and info["strength"] == 0.0
    assert np.array_equal(out, img)


# ---- the noise's own extremes (#968)
def _blotchy_noise(seed, h=700, w=1000, blur=0.7):
    """Noise blurred like a resampled stack's, its brightness with a pixel noise of 1."""
    import cv2
    rng = np.random.default_rng(seed)
    img = np.stack([cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), blur) for _ in range(3)], -1)
    return img / S.robust_noise(img.mean(axis=2))


def _finished(img, tell=True):
    """(after noise reduction, after the clean sky, its signal map, its info), as finish_one runs them."""
    fs, valid = F.resolve_options(DEFAULTS["finish"]), np.ones(img.shape[:2], bool)
    d = F.denoise_builtin(img.copy(), valid, fs["denoise"], fs["colour_denoise"])["rgb"]
    out, signal, info = F.clean_background(d, valid, S.robust_noise(d.mean(axis=2)), fs,
                                           img.mean(axis=2).astype(np.float32) if tell else None)
    return d, out, signal, info


def _finished_sky(img, tell=True):
    """_finished, with the brightness of the two pictures."""
    d, out, signal, info = _finished(img, tell)
    return d.mean(axis=2), out.mean(axis=2), signal, info


def _dots(L, where=slice(None)):
    """The share of pixels that differ from the 5 x 5 around them by over half the original noise."""
    import cv2
    return float((np.abs(L - cv2.medianBlur(L.astype(np.float32), 5))[where] > 0.5).mean())


def test_pure_noise_leaves_no_dots_and_counts_as_sky():
    """Before #968, 1.7 % of the pixels stood out at the end, and under a third of the picture counted as sky."""
    for seed in range(3):
        img = _blotchy_noise(seed)
        d, out, _, info = _finished_sky(img)
        assert _dots(d) < 0.004 and _dots(out) < 0.0008, (_dots(d), _dots(out))
        assert info["sky_fraction"] > 0.85, info
        # it is the picture before noise reduction that tells
        assert _finished_sky(img, tell=False)[3]["sky_fraction"] < info["sky_fraction"] - 0.1


def test_faint_stars_outlive_the_noise():
    """Stars from 6 times the pixel noise keep at least the light they had before #968 (0.57, 0.65 and 0.79 of
    it for peaks of 6, 10 and 20), and the sky between them has no dots."""
    yy, xx = np.mgrid[-15:16, -15:16]
    psf = np.exp(-(xx ** 2 + yy ** 2) / 2 / 1.7 ** 2).astype(np.float32)
    img = _blotchy_noise(5)
    truth, sky, at = np.zeros(img.shape[:2], np.float32), np.ones(img.shape[:2], bool), []
    for i, (y, x) in enumerate((y, x) for y in range(30, 680, 50) for x in range(30, 980, 50)):
        peak = (6, 10, 20, 100)[i % 4]
        truth[y - 15:y + 16, x - 15:x + 16] += peak * psf
        sky[y - 10:y + 11, x - 10:x + 11] = False
        at.append((y, x, peak))
    _, out, _, _ = _finished_sky(img + truth[..., None])
    for peak, least in ((6, 0.6), (10, 0.7), (20, 0.85), (100, 0.95)):
        kept = np.mean([(out[y - 3:y + 4, x - 3:x + 4] - np.median(out[y - 14:y + 15, x - 14:x + 15])).sum()
                        / (peak * psf[12:19, 12:19].sum()) for y, x, p in at if p == peak])
        assert least < kept < 1.1, (peak, kept)
    assert _dots(out, sky) < 0.001


def test_a_lone_pixel_goes_and_a_star_stays():
    """By the neighbourhood's strength: one pixel of 4 times the threshold's noise goes, a 3 x 3 bump stays."""
    p = np.zeros((40, 40), np.float32)
    p[10, 10], p[25:28, 25:28] = 4.0, 4.0
    k = F._keep_by_neighbours(p, 2.0, 0)
    assert k[10, 10] == 0 and k[26, 26] > 2.9


def test_stars_are_judged_by_the_noise_from_before():
    """In a sky cleaned almost flat, leftovers of a quarter of the noise the picture had stand far above what is
    left, and would be given a colour as stars. By the noise from before, only the stars count."""
    rng = np.random.default_rng(7)
    yy, xx = np.mgrid[-15:16, -15:16]
    bump = np.exp(-(xx ** 2 + yy ** 2) / 2 / 2.0 ** 2)
    light = np.zeros((600, 900), np.float32)
    at = [(y, x) for y in range(40, 580, 50) for x in range(40, 870, 50)]
    for y, x in at:                                     # the stars on the left, the leftovers on the right
        light[y - 15:y + 16, x - 15:x + 16] += (40 if x < 450 else 0.25) * bump
    clean = light[..., None] + rng.normal(0, 0.003, (600, 900, 3)).astype(np.float32)
    valid = np.ones((600, 900), bool)
    before = (_blotchy_noise(7, 600, 900) + light[..., None]).mean(axis=2).astype(np.float32)
    own = measure_stars(clean, valid, None)["n"]
    assert own > 0.9 * len(at), own
    told = measure_stars(clean, valid, None, noise=F._star_noise(before, valid))
    assert told["n"] == told["starlike"].sum() == sum(x < 450 for _, x in at), (told["n"], told["starlike"].sum())


# ---- every star gets its colour (#985)
def _fringed_stars(at, peaks, h, w, seed=3, noise=0.05):
    """Stars with a red and a blue side, as demosaicing leaves them, on almost no noise."""
    yy, xx = np.mgrid[-9:10, -9:10]
    img = np.random.default_rng(seed).normal(0, noise, (h, w, 3)).astype(np.float32)
    for (y, x), peak in zip(at, peaks, strict=True):
        for k, dx in enumerate((-0.6, 0.0, 0.6)):
            img[y - 9:y + 10, x - 9:x + 10, k] += peak * np.exp(-((xx - dx) ** 2 + yy ** 2) / 2 / 1.7 ** 2)
    return img


def _fringed(img, at):
    """How many of the stars have sides of different colour: ln(red / blue) 1 px left against 1 px right."""
    lean = np.array([[np.log(img[y, x + d, 0] / img[y, x + d, 2]) for d in (-1, 1)] for y, x in at])
    return int((np.abs(lean[:, 0] - lean[:, 1]) > 0.4).sum())


def test_stars_past_three_thousand_get_their_colour():
    """The finish coloured the 3,000 brightest stars, and the rest kept their fringes. Past the limit it has now,
    it says so. The stars stay below 100 times the noise: the search for a brighter one's glow takes most of the time."""
    fs = F.resolve_options(DEFAULTS["finish"])
    at = [(y, x) for y in range(40, 40 + 45 * 20, 20) for x in range(40, 40 + 80 * 20, 20)]
    img = _fringed_stars(at, np.random.default_rng(1).permutation(np.linspace(0.5, 1.8, len(at))), 960, 1680, noise=0.005)
    valid = np.ones(img.shape[:2], bool)
    out, _, info, _ = recolour_stars(img, valid, None, fs, measured=measure_stars(img, valid, None, noise=0.02))
    assert len(at) == 3600 and _fringed(img, at) == 3600 and _fringed(out, at) < 40, _fringed(out, at)
    assert info["stars_recoloured"] > 3560 and "stars_past_the_limit" not in info, info
    few = measure_stars(img, valid, None, max_stars=500, noise=0.02)
    _, _, info, _ = recolour_stars(img, valid, None, fs, measured=few)
    assert few["n"] == 500 and 3000 < info["stars_past_the_limit"] < 3200, info
    said = []
    rep = type("Rep", (), {"warning": lambda self, t: said.append(t), "info": lambda self, t: None})()
    F._report_star_colours(rep, fs, ("true", 1.0), info)
    assert len(said) == 1 and "brightest 500 stars" in said[0]


def test_a_star_beside_a_brighter_one_gets_its_colour():
    """A faint star 10 px (2.5 widths) from one 6 times as bright was lost: joined to it, or hidden by its blur."""
    fs = F.resolve_options(DEFAULTS["finish"])
    bright = [(y, x) for y in range(40, 560, 60) for x in range(40, 860, 60)]
    faint = [(y, x + 10) for y, x in bright]
    img = _fringed_stars(bright + faint, [60] * len(bright) + [10] * len(faint), 600, 900)
    valid = np.ones(img.shape[:2], bool)
    out, _, info, m = recolour_stars(img, valid, None, fs, measured=measure_stars(img, valid, None, noise=0.02))
    assert _fringed(img, faint) == len(faint) and _fringed(out, faint) <= 0.05 * len(faint), _fringed(out, faint)
    assert m["n"] == len(bright + faint) == info["stars_recoloured"], (m["n"], info)


def test_an_out_of_focus_star_stays_one():
    """A star that is a ring with a dark middle and bright knots isn't divided into its knots."""
    yy, xx = np.mgrid[-20:21, -20:21]
    r, turn = np.hypot(yy, xx), np.arctan2(yy, xx)
    ring = 30 * np.exp(-(r - 6) ** 2 / 2 / 2.0 ** 2) * (1 + 0.25 * np.cos(3 * turn))
    img = np.random.default_rng(2).normal(0, 0.05, (500, 800, 3)).astype(np.float32)
    at = [(y, x) for y in range(50, 460, 80) for x in range(50, 760, 80)]
    for y, x in at:
        img[y - 20:y + 21, x - 20:x + 21] += ring[..., None]
    m = measure_stars(img, np.ones(img.shape[:2], bool), None, noise=0.02)
    assert m["n"] == len(at) == m["starlike"].sum(), (m["n"], len(at))


def test_a_grey_picture_has_no_star_temperatures():
    """A picture through one filter: its stars stay white, and the log doesn't call that their true colour (#1693)."""
    at = [(y, x) for y in range(40, 560, 50) for x in range(40, 860, 50)]
    img = np.repeat(_fringed_stars(at, [20] * len(at), 600, 900)[..., 1:2], 3, axis=2)
    fs, valid, said = F.resolve_options(DEFAULTS["finish"]), np.ones(img.shape[:2], bool), []
    _, _, info, _ = recolour_stars(img, valid, None, fs, measured=measure_stars(img, valid, None, noise=0.02))
    rep = type("Rep", (), {"warning": lambda self, t: said.append("! " + t), "info": lambda self, t: said.append(t)})()
    F._report_star_colours(rep, fs, ("true", 1.0), info)
    assert said == [f"stars stay white: {len(at)} stars, and no colour in this picture to measure"]


# ---- the widest star and the edge (#1692)
def _spot(img, y, x, light):
    """Adds `light` (an odd square), its middle at (y, x), as much of it as the picture holds."""
    r, (h, w) = light.shape[0] // 2, img.shape[:2]
    y0, y1, x0, x1 = max(0, y - r), min(h, y + r + 1), max(0, x - r), min(w, x + r + 1)
    img[y0:y1, x0:x1] += light[y0 - y + r:y1 - y + r, x0 - x + r:x1 - x + r]


def _sky_with_stars():
    """Fringed stars 1.7 px wide (sigma), with room in the middle and along the right edge."""
    at = [(y, x) for y in range(40, 560, 50) for x in range(40, 820, 50) if not (200 < y < 400 and 300 < x < 600)]
    return _fringed_stars(at, [20] * len(at), 600, 900), at


def test_a_clipped_star_is_a_star_although_it_is_wide():
    """A star that clipped is stacked flat on top and 2.7 times as wide as the others; it kept a coloured ring. A
    galaxy's core of the same width and brightness rises to its middle, and stays as it is."""
    yy, xx = np.mgrid[-24:25, -24:25]
    r2 = xx ** 2 + yy ** 2
    clipped = np.minimum(40 * 60 * np.exp(-r2 / 2 / 1.7 ** 2), 40)
    wide = 2 * np.sqrt((clipped > 20).sum() / np.pi)
    core = 40 * np.exp(-4 * np.log(2) * r2 / wide ** 2)
    assert 2.6 < wide / (2.3548 * 1.7) < 2.9
    for light, star in ((clipped, True), (core, False)):
        img, at = _sky_with_stars()
        _spot(img, 300, 450, light[..., None] * np.array([1.4, 0.4, 1.2]))
        m = measure_stars(img, np.ones(img.shape[:2], bool), None, noise=0.02)
        i = int(np.argmin(np.hypot(m["x"] - 450, m["y"] - 300)))
        assert np.hypot(m["x"][i] - 450, m["y"][i] - 300) < 1
        assert bool(m["starlike"][i]) is star and bool(m["sat"][i]) is star, (star, m["starlike"][i], m["sat"][i])
        assert m["starlike"].sum() == len(at) + star and m["sat"].sum() == star


def test_a_star_near_the_edge_gets_its_colour():
    """Stars 6, 13 and 30 px from the picture's edge lose their fringes too, and keep their places."""
    fs = F.resolve_options(DEFAULTS["finish"])
    img, _ = _sky_with_stars()
    edge = [(y, 900 - d) for y, d in ((65, 6), (115, 13), (165, 30), (215, 6), (265, 13))]
    yy, xx = np.mgrid[-9:10, -9:10]
    for y, x in edge:
        _spot(img, y, x, np.stack([20 * np.exp(-((xx - dx) ** 2 + yy ** 2) / 2 / 1.7 ** 2) for dx in (-0.6, 0.0, 0.6)], axis=2))
    valid = np.ones(img.shape[:2], bool)
    out, _, info, m = recolour_stars(img, valid, None, fs, measured=measure_stars(img, valid, None, noise=0.02))
    assert _fringed(img, edge) == 5 and _fringed(out, edge) == 0, (_fringed(out, edge), info)
    for y, x in edge:
        assert np.hypot(m["x"] - x, m["y"] - y).min() < 0.5, (x, y)


# ---- blotchy noise (#1022)
def test_the_blotchiness_table():
    """_BLOTCHY is what a blur makes of white noise, and it is read back from a picture with stars in it."""
    import cv2
    white = np.random.default_rng(0).normal(0, 1, (1100, 1100)).astype(np.float32)
    for blur, row in zip((0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0), F._BLOTCHY, strict=True):
        spread = [np.median(np.abs(p)) / n for p, n in
                  zip(F._atrous(cv2.GaussianBlur(white, (0, 0), blur) if blur else white, 6), F._SCALE_NOISE, strict=False)]
        assert np.allclose(np.array(spread[1:6]) / spread[0], row, rtol=0.12), (blur, np.array(spread[1:6]) / spread[0])
    lum = _blotchy_noise(2, blur=0.8).mean(axis=2)
    rng = np.random.default_rng(6)
    yy, xx = np.mgrid[-9:10, -9:10]
    for _ in range(400):
        y, x = rng.integers(10, 690), rng.integers(10, 990)
        lum[y - 9:y + 10, x - 9:x + 10] += 5 * (rng.pareto(1.0) + 1) * np.exp(-(xx ** 2 + yy ** 2) / 2 / 1.7 ** 2)
    got = F._blotchiness(lum.astype(np.float32), np.ones(lum.shape, bool))
    assert np.allclose(got[1:5], F._BLOTCHY[5][:4], rtol=0.15), got
    assert F._blotchiness(lum[:200, :200].astype(np.float32), np.ones((200, 200), bool)) is None


def test_no_specks_in_a_nebula_either():
    """Where there is a glow the clean sky doesn't smooth, so noise reduction alone must leave no specks: 0.3 % of
    the pixels stood out here, and 4 % in blotchier noise. Threads 4 times as bright as the pixel noise keep most of
    their light, and the picture comes closer to the truth than before (0.32 and 0.61 from it, in pixel noises)."""
    yy, xx = np.mgrid[0:700, 0:1000].astype(np.float32)
    glow = 20 * np.exp(-((xx - 500) ** 2 + (yy - 350) ** 2) / 2 / 300 ** 2)
    thread = sum(4 * np.exp(-(yy - c - 20 * np.sin(xx / 90)) ** 2 / 2 / 2.5 ** 2) for c in (150, 350, 550))
    inside = glow > 8
    for blur, most, light, off in ((0.7, 0.001, 0.65, 0.3), (0.85, 0.002, 0.55, 0.4)):
        img = _blotchy_noise(8, blur=blur) + (glow + thread)[..., None]
        _, out, _, _ = _finished_sky(img)
        left = out - glow - thread
        assert _dots(left - np.median(left), inside) < most, (blur, _dots(left - np.median(left), inside))
        kept = float(((out - glow - np.median(left)) * thread)[inside].sum() / (thread ** 2)[inside].sum())
        assert light < kept < 1.1 and np.std(left[inside]) < off, (blur, kept, np.std(left[inside]))


# ---- star colours from before noise reduction (#1029)
@pytest.mark.parametrize("nebula", [0, 15], ids=["sky", "red nebula"])
def test_faint_stars_keep_their_real_colour(nebula):
    """Noise reduction greys faint stars, so their colour comes from the picture before it. Stars of known colour, on
    the sky and on a red nebula: the colour found is nearer the truth than the one after noise reduction, and nearer
    than white, however faint."""
    from astrocore import frames as Fr
    rng = np.random.default_rng(3)
    h, w = 1000, 1400
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = _blotchy_noise(3, h, w)
    img += nebula * np.exp(-((xx - 700) ** 2 + (yy - 500) ** 2) / 2 / 350 ** 2)[..., None] * np.float32([1.8, 0.6, 0.6])
    gy, gx = np.mgrid[40:h - 40:42, 40:w - 40:42]
    at = np.stack([gy.ravel(), gx.ravel()], 1) + rng.uniform(-6, 6, (gy.size, 2))
    peak = np.exp(rng.uniform(np.log(6), np.log(300), len(at)))
    real = rng.normal(0, 0.3, len(at)).clip(-0.8, 0.8)                      # (blue - red) / mean
    for (y, x), p, q in zip(at, peak, real, strict=True):
        box = np.s_[int(y) - 20:int(y) + 21, int(x) - 20:int(x) + 21]
        star = p * np.exp(-((xx[box] - x) ** 2 + (yy[box] - y) ** 2) / 2 / (8 / 2.355) ** 2)
        img[box] += star[..., None] * np.float32([1 - q / 2, 1, 1 + q / 2])
    before, valid = img.mean(axis=2), np.ones((h, w), bool)
    half = np.stack([Fr.block_mean(img[..., k], 2) for k in range(3)], axis=-1)
    _, out, _, _ = _finished(img)
    m = measure_stars(out, valid, None, noise=F._star_noise(before, valid), before=half)
    d = np.hypot(m["x"][:, None] - at[None, :, 1], m["y"][:, None] - at[None, :, 0])
    i = d.argmin(axis=0)
    use = (d.min(axis=0) < 2) & np.isfinite(m["colour"][i]).all(axis=1)
    assert use.mean() > 0.95
    colour = lambda c: (c[i, 2] - c[i, 0]) / c[i].mean(axis=1)              # noqa: E731
    for lo, hi, most, follows in ((6, 12, 0.24, 0.45), (12, 25, 0.13, 0.85), (25, 50, 0.08, 0.9), (50, 300, 0.04, 0.95)):
        q = use & (peak >= lo) & (peak < hi)
        off = {k: float(np.sqrt(np.mean((colour(m[k])[q] - real[q]) ** 2))) for k in ("flux", "colour")}
        slope = float(np.polyfit(real[q], colour(m["colour"])[q], 1)[0])
        assert off["colour"] < min(most, off["flux"], float(np.std(real[q]))) and slope > follows, (lo, off, slope)


def test_a_star_too_noisy_to_tell_stays_near_white():
    """Stars as white as the reference, near the noise: the noise mustn't turn them orange or blue."""
    from astrocore import frames as Fr
    img = _blotchy_noise(4)
    yy, xx = np.mgrid[-15:16, -15:16]
    star = 6 * np.exp(-(xx ** 2 + yy ** 2) / 2 / 2.1 ** 2)[..., None]
    for y in range(30, 670, 40):
        for x in range(30, 970, 40):
            img[y - 15:y + 16, x - 15:x + 16] += star.astype(np.float32)
    half = np.stack([Fr.block_mean(img[..., k], 2) for k in range(3)], axis=-1)
    valid = np.ones(img.shape[:2], bool)
    c = measure_stars(img, valid, None, noise=F._star_noise(img.mean(axis=2), valid), before=half)
    ok = np.isfinite(c["colour"]).all(axis=1) & (c["flux"].mean(axis=1) > 0)
    d = {k: (c[k][ok, 2] - c[k][ok, 0]) / c[k][ok].mean(axis=1) for k in ("flux", "colour")}
    assert ok.sum() > 200 and np.std(d["colour"]) < 0.2 < 0.4 < np.std(d["flux"]), (ok.sum(), np.std(d["colour"]), np.std(d["flux"]))


# ---- dots beside bright stars (#1033)
def _bright_stars(seed, width, shape=(700, 1000), at=None):
    """The light of stars that peak at 20 to 2,000, in a picture with a pixel noise of 1. Their places go into `at`."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    light = np.zeros(shape, np.float32)
    for y in range(60, shape[0] - 50, 90):
        for x in range(60, shape[1] - 50, 90):
            cy, cx = np.array([y, x]) + rng.uniform(-10, 10, 2)
            if at is not None:
                at.append((cy, cx))
            box = np.s_[int(cy) - 45:int(cy) + 46, int(cx) - 45:int(cx) + 46]
            light[box] += np.exp(rng.uniform(np.log(20), np.log(2000))
                                 - ((yy[box] - cy) ** 2 + (xx[box] - cx) ** 2) / 2 / (width / 2.355) ** 2)
    return light


@pytest.mark.parametrize("width, blur, most", [(4, 0.7, 0.05), (8, 0.7, 0.012), (12, 0.85, 0.01)])
def test_no_dark_dots_beside_bright_stars(width, blur, most):
    """Within 4 px of a bright star's edge, 4 to 24 % of the pixels were dark dots; the star itself comes out as close
    to the truth as before."""
    import cv2
    light = _bright_stars(5, width)
    _, out, _, _ = _finished_sky(_blotchy_noise(5, blur=blur) + light[..., None])
    away = cv2.distanceTransform((light < 1).astype(np.uint8), cv2.DIST_L2, 5)
    out -= np.median(out[away > 25])
    beside = (away > 0.5) & (away <= 4)
    dark = float((out[beside] < -0.4).mean())
    assert dark < most, dark
    inside = light > 5
    assert np.std((out - light)[inside]) < 1.9 and abs(np.mean((out - light)[inside])) < 0.5


def _edge_unevenness(err, light, stars, reach=40):
    """How ragged the stars' faint edges are: how much the error varies along each thin ring round a star, where the
    star has 0.7 to 8 times the pixel noise."""
    yy, xx = np.mgrid[0:light.shape[0], 0:light.shape[1]]
    out = []
    for cy, cx in stars:
        box = np.s_[max(0, int(cy) - reach):int(cy) + reach + 1, max(0, int(cx) - reach):int(cx) + reach + 1]
        ring = np.hypot(yy[box] - cy, xx[box] - cx).astype(int)
        edge = (light[box] > 0.7) & (light[box] < 8)
        out += [err[box][edge & (ring == r)].var() for r in np.unique(ring[edge]) if (edge & (ring == r)).sum() > 12]
    return float(np.sqrt(np.mean(out)))


@pytest.mark.parametrize("width, blur, most", [(5, 0.7, 0.9), (12, 0.85, 0.6), (18, 0.85, 0.5)])
def test_the_edge_of_a_bright_star_is_smooth(width, blur, most):
    """The noise in a star's faint edge used to stay (1.15, 1.01 and 0.76 times the stack's pixel noise): a scalloped
    edge (#1061)."""
    at = []
    light = _bright_stars(5, width, at=at)
    _, out, _, _ = _finished_sky(_blotchy_noise(5, blur=blur) + light[..., None])
    uneven = _edge_unevenness(out - light, light, at)
    assert uneven < most, uneven


@pytest.mark.parametrize("width, most", [(8, 0.3), (12, 0.5)])
def test_no_coloured_disc_round_a_bright_star(width, most):
    """Orange and blue stars on a neutral sky. Colour noise reduction left a disc of their colour round them, 0.7 and 1.5
    pixel noises strong; the sky between the stars has no more colour noise than it had."""
    at = []
    light = _bright_stars(5, width, at=at)
    side = np.where(np.arange(light.shape[1]) < light.shape[1] / 2, 0.25, -0.25).astype(np.float32)
    img = _blotchy_noise(5, blur=0.85) + light[..., None] * np.stack([1 + side, np.ones_like(side), 1 - side], -1)
    after, out, _, _ = _finished(img)
    yy, xx = np.mgrid[0:light.shape[0], 0:light.shape[1]]
    for pic in (after, out):
        off = (pic[..., 0] - pic[..., 2]) / 2 - light * side
        worst = []
        for cy, cx in at:
            box = np.s_[max(0, int(cy) - 45):int(cy) + 46, max(0, int(cx) - 45):int(cx) + 46]
            ring = np.where(light[box] < 0.5, np.hypot(yy[box] - cy, xx[box] - cx) // 2, -1)
            worst.append(max(abs(off[box][ring == r].mean()) for r in range(3, 20) if (ring == r).sum() > 40))
        assert np.sqrt(np.mean(np.square(worst))) < most, np.sqrt(np.mean(np.square(worst)))
        assert off[light < 0.001].std() < 0.2, off[light < 0.001].std()


def test_out_of_focus_stars_keep_their_middles():
    """An out-of-focus star is a ring with a darker middle. The middles were filled in as dark specks (37 pixel noises
    off); a real speck still goes."""
    img = _blotchy_noise(5, blur=0.85)
    yy, xx = np.mgrid[-30:31, -30:31]
    ring = np.exp(-(np.hypot(yy, xx) - 3.6) ** 2 / 2 / 2.5 ** 2)
    light = np.zeros(img.shape[:2], np.float32)
    rng = np.random.default_rng(5)
    for y in range(60, 650, 90):
        for x in range(60, 950, 90):
            light[y - 30:y + 31, x - 30:x + 31] += np.exp(rng.uniform(np.log(20), np.log(2000))) * ring
    img += light[..., None]
    specks = [(y, x) for y in range(105, 650, 90) for x in range(105, 950, 90)]
    for y, x in specks:
        img[y, x] -= 15
    out, _, _, _ = _finished_sky(img)
    out -= np.median(out[light < 0.1])
    inside = light > 5
    assert np.std((out - light)[inside]) < 2.5, np.std((out - light)[inside])
    assert min(out[y, x] for y, x in specks) > -2


# ---- noise that varies over the picture (#1043)
def test_noisier_edges_and_a_quiet_middle():
    """Noise 2.2 times as strong in the corners. One level for all left 7 % of specks there, and took 61 % of the
    light of faint stars in the middle, where 30 % goes when the noise is even."""
    import cv2
    h, w = 900, 1200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out_from = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
    uneven = 1 + 1.2 * np.clip(out_from - 0.3, 0, 1) ** 1.5
    light = _bright_stars(5, 5, (h, w))
    rng = np.random.default_rng(7)
    faint = []
    for y, x in zip(rng.integers(20, h - 20, 250), rng.integers(20, w - 20, 250), strict=True):
        box = np.s_[y - 9:y + 10, x - 9:x + 10]
        if light[y - 12:y + 13, x - 12:x + 13].max() < 0.3:
            light[box] += 6 * uneven[y, x] * np.exp(-((yy[box] - y) ** 2 + (xx[box] - x) ** 2) / 2 / 2.1 ** 2)
            faint.append((y, x))
    noise = _blotchy_noise(3, h, w, 0.8)
    _, out, _, _ = _finished_sky(noise * uneven[..., None] + light[..., None])
    left = (out - light - np.median(out - light)) / uneven
    sky = cv2.dilate(light, np.ones((21, 21))) < 0.3
    corners, middle = sky & (out_from > 0.9), out_from < 0.5
    assert (np.abs(left[corners]) > 0.5).mean() < 0.02
    kept = [out[y - 3:y + 4, x - 3:x + 4].sum() / light[y - 3:y + 4, x - 3:x + 4].sum() for y, x in faint if middle[y, x]]
    assert np.mean(kept) > 0.6


def test_the_noise_map():
    """It finds the noise's shape under stars and beside a nebula, and is None for even noise."""
    h, w = 900, 1200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    valid = np.ones((h, w), bool)
    even = _blotchy_noise(3, h, w).mean(axis=2)
    assert F._noise_map(even.astype(np.float32), valid) is None
    uneven = 1 + xx / w
    nebula = 60 * np.exp(-((xx - 500) ** 2 + (yy - 450) ** 2) / 2 / 120 ** 2)
    got = F._noise_map((even * uneven * (1 + nebula / 60) + nebula + _bright_stars(5, 5, (h, w))).astype(np.float32), valid)
    shape = got / uneven
    assert shape.max() / shape.min() < 1.25, (shape.min(), shape.max())


# ---- knots of a nebula are no stars (#1062)
@pytest.mark.parametrize("width", [5, 9])
def test_round_knots_of_a_nebula_keep_their_colour(width):
    """A red nebula with round red knots 1.5 to 1.9 star widths across, which were given a star's colour, and white
    stars, on the nebula and beside it: the stars get theirs, faint ones on the nebula too, the knots stay red."""
    fs = F.resolve_options(DEFAULTS["finish"])
    h, w = 900, 1400
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    red = np.float32([1.8, 0.6, 0.6])
    img = np.random.default_rng(4).normal(0, 0.3, (h, w, 3)).astype(np.float32)
    img += (150 / (1 + np.exp((xx - 850) / 25)))[..., None] * red
    rng = np.random.default_rng(1)
    stars, knots = [], []
    for i, (y, x) in enumerate((y, x) for y in range(60, h - 50, 75) for x in range(60, w - 50, 75)):
        cy, cx = y + rng.uniform(-3, 3), x + rng.uniform(-3, 3)
        knot = x < 780 and i % 2
        size, peak = (width * rng.uniform(1.5, 1.9), rng.uniform(20, 100)) if knot else (width, rng.uniform(30, 400))
        light = peak * np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / 2 / (size / 2.355) ** 2)
        img += light[..., None] * (red if knot else 1)
        if x < 780:
            (knots if knot else stars).append((int(round(cy)), int(round(cx))))
    valid = np.ones((h, w), bool)
    m = measure_stars(img, valid, None, noise=0.15)
    out, share, _, _ = recolour_stars(img, valid, None, fs, measured=m)
    painted = np.array([share[y, x] > 0 for y, x in knots])
    assert len(knots) > 40 and painted.mean() < 0.05, painted.mean()
    assert np.mean([share[y, x] > 0 for y, x in stars]) > 0.95
    kept = np.array([out[y, x, 0] / out[y, x, 1] for y, x in knots])[~painted]
    assert np.allclose(kept, 3, atol=0.1)


# ---- bright, busy places keep their detail (#1377)
def _busy_night(seed, h=400, w=600, frames=24):
    """A stack of `frames`: (it, the truth, the pixels within 4 px of a star, how many noises the light has). The noise is the camera's and the light's own,
    so it is stronger where it is bright. A bright nebula with threads 4 px wide, and 120 stars."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    def clouds(size):
        import cv2
        a = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), size)
        return a / a.std()
    glow = np.exp(-((xx - 0.6 * w) ** 2 + (yy - 0.5 * h) ** 2) / 2 / (0.13 * w) ** 2)
    neb = 0.1 * glow * np.clip(1 + 0.25 * clouds(12) + 0.1 * clouds(3) + 0.05 * clouds(1.5), 0.05, None)
    neb += sum(0.03 * glow * np.exp(-(yy - c - 20 * np.sin(xx / 60 + c)) ** 2 / 2 / 1.6 ** 2) for c in (120, 200, 290))
    truth, near = neb[..., None] * np.float32([1.4, 0.7, 0.9]), np.zeros((h, w), bool)
    for _ in range(120):
        x, y, peak = rng.uniform(5, w - 5), rng.uniform(5, h - 5), 0.01 * 10 ** rng.uniform(0, 2)
        off = (xx - x) ** 2 + (yy - y) ** 2
        truth = truth + (peak * np.exp(-off / 2 / 1.7 ** 2))[..., None] * np.float32([rng.uniform(0.7, 1.3), 1, rng.uniform(0.7, 1.3)])
        near |= off < 16
    noise = np.sqrt((0.003 ** 2 + 1.2e-4 * (0.01 + truth)) / frames)
    stack = (truth + rng.normal(0, 1, truth.shape) * noise).astype(np.float32)
    return stack, truth.mean(axis=2), near, truth.mean(axis=2) / noise.mean(axis=2) * np.sqrt(3)


def test_noise_reduction_makes_no_part_of_the_picture_worse():
    """Ordinary pixels of bright nebulosity and star flanks were filled as dark specks: the error in the bright parts was
    twice that of the stack before any noise reduction. The sky's error stays a small part of the stack's."""
    off = {"before": [], "after": []}
    for seed in (1, 2, 3):
        stack, truth, near, times = _busy_night(seed)
        out = F.denoise_builtin(stack, np.ones(truth.shape, bool), 1.0, 1.5)["rgb"]
        for name, pic in (("before", stack), ("after", out)):
            e = (pic.mean(axis=2) - truth) ** 2
            off[name].append([np.sqrt(e[m].mean()) for m in ((times < 0.5) & ~near, (times > 5) & ~near, near)])
    sky, bright, stars = np.mean(off["after"], axis=0) / np.mean(off["before"], axis=0)
    assert sky < 0.1 and bright < 0.85 and stars < 1.02, (sky, bright, stars)


def test_specks_in_a_bright_nebula_are_still_filled():
    """Dead pixels in the bright, busy part, 25 of its noises deep. The few that stay lie on the threads, whose own light changes as much."""
    stack, truth, near, times = _busy_night(4)
    ys, xs = np.nonzero((times > 40) & ~near)
    at = np.random.default_rng(1).permutation(len(ys))[:40]
    noise = truth[ys[at], xs[at]] / times[ys[at], xs[at]]
    stack[ys[at], xs[at]] -= (25 * noise)[:, None]
    out = F.denoise_builtin(stack, np.ones(truth.shape, bool), 1.0, 1.5)["rgb"].mean(axis=2)
    left = (truth[ys[at], xs[at]] - out[ys[at], xs[at]]) / noise
    assert np.median(np.abs(left)) < 3 and (left > 12).mean() < 0.15, np.sort(left)[-5:]


def test_a_leftover_hot_pixel_in_the_dark_sky_goes():
    """A hot pixel that rejection left is a bright point with a dark ring, from the frames' alignment. The ring's pixels are far
    below the sky, and make their own surroundings busy: that must not save them."""
    stack, truth, near, times = _busy_night(5)
    sky = (times < 0.3) & ~near
    noise = np.std(stack.mean(axis=2)[sky] - truth[sky])
    yy, xx = np.mgrid[-3:4, -3:4]
    r = np.hypot(yy, xx)
    ring = np.where(r == 0, 60.0, -22 * np.exp(-((r - 2) / 0.8) ** 2)) * noise
    rng = np.random.default_rng(2)
    at = [(y, x) for y in range(20, truth.shape[0] - 20, 24) for x in range(20, truth.shape[1] - 20, 24)
          if sky[y - 6:y + 7, x - 6:x + 7].all()]
    assert len(at) > 20
    for y, x in at:
        stack[y - 3:y + 4, x - 3:x + 4] += (ring * rng.uniform(0.5, 1.2, (7, 7)))[..., None]
    out = F.denoise_builtin(stack, np.ones(truth.shape, bool), 1.0, 1.5)["rgb"].mean(axis=2)
    left = [np.abs(out - truth)[y - 3:y + 4, x - 3:x + 4].max() / noise for y, x in at]
    assert np.median(left) < 4 and np.mean(np.array(left) > 10) <= 0.05, (len(at), np.sort(left)[-8:])

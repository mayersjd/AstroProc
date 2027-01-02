"""The finish's steps for a live preview (astrocore.again): the same numbers as on the whole picture at once, also after
other settings were drawn in between, and a draft close to them."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import again, defaults, finish, keep, looks, starcolour  # noqa: E402

H, W, NOISE = 620, 760, 0.0008
SETTINGS = [{}, {"saturation": 2.0}, {"stretch_level": 0.3}, {"hdr_strength": 0.9}, {"hdr_scale": 0.05}, {"hdr_method": "midtones"},
            {"hdr_method": "midtones", "saturation": 0.5}, {"enhance_contrast": 1.2}, {"star_colour_amount": 1.6},
            {"star_colour_amount": 1.6, "hdr_strength": 0.3}, {"stretch_method": "ghs", "ghs_b": 5.0}, {"stretch_method": "arcsinh"},
            {"star_reduction": 0.7}, {"apart": True, "apart_stretch": 0.08, "stretch_level": 0.3}, {}]


@pytest.fixture(scope="module")
def kept(tmp_path_factory) -> keep.Kept:
    """60 stars on a glow, without valid pixels along two edges."""
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    img = 0.1 * np.exp(-((xx - 380) ** 2 + (yy - 300) ** 2) / (2 * 70 ** 2))[..., None] * np.array([1, 0.4, 0.5], np.float32)
    for _ in range(60):
        x, y, peak = rng.uniform(15, W - 15), rng.uniform(15, H - 15), 0.02 * 10 ** rng.uniform(0, 1.6)
        img += (peak * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.8 ** 2)))[..., None] * rng.uniform(0.6, 1.4, 3).astype(np.float32)
    img = (img + rng.normal(0, NOISE, img.shape)).astype(np.float32)
    valid = np.ones((H, W), bool)
    valid[:6], valid[:, -9:] = False, False
    stars = starcolour.measure_stars(img, valid, None)
    assert stars["n"] > 30
    tmp = tmp_path_factory.mktemp("kept")
    keep.write(tmp, {"clean": img}, valid, NOISE, stars)
    return keep.Kept(keep.find(tmp))


def options(changes: dict) -> dict:
    return finish.resolve_options({**defaults.DEFAULTS["finish"], **changes})


def redraw(kept, steps=None, threads: int = 3) -> looks.Redraw:
    r = looks.Redraw(kept)
    r._steps = steps or again.Again(threads)
    return r


@pytest.mark.parametrize("look", looks.LOOKS)
def test_the_same_numbers_as_the_whole_picture_at_once(kept, look):
    lasting = redraw(kept)                                  # (what it remembers must not show in the next picture)
    for changes in SETTINGS:
        y, p = lasting.draw(look, options(changes))
        want, wanted = redraw(kept, again.WHOLE).draw(look, options(changes))
        assert np.abs(y - want).max() < 1e-6, changes
        assert p == wanted, changes


def test_what_didnt_change_isnt_worked_out_again(kept, monkeypatch):
    done = []
    for name in ("hdr_compress", "level_stats"):
        was = getattr(finish, name)
        monkeypatch.setattr(finish, name, lambda *a, _n=name, _f=was, **k: done.append(_n) or _f(*a, **k))
    r = redraw(kept)
    r.draw("hdr", options({}))
    assert sorted(done) == ["hdr_compress", "level_stats"]
    r.draw("hdr", options({"saturation": 2.0}))
    assert len(done) == 2
    r.draw("hdr", options({"hdr_strength": 0.1}))
    assert len(done) == 4


@pytest.mark.parametrize("by", [1, 2])
def test_a_draft_is_close_and_paints_no_star_for_each_move(kept, by, monkeypatch):
    rest = redraw(kept)
    rest.draw("natural", options({}))
    small = redraw(kept.smaller(by)) if by > 1 else rest
    painted = []
    was = starcolour._paint_star
    monkeypatch.setattr(starcolour, "_paint_star", lambda *a, **k: painted.append(1) or was(*a, **k))
    drafts = {a: small.draft("natural", options({"star_colour_amount": a}), rest)[0] for a in (1.1, 0.2, 1.8)}
    assert len(painted) <= kept.stars["n"]                  # one paint for the three
    for changes in ({"saturation": 2.0}, {"sky_level": 0.2}):
        small.draft("natural", options(changes), rest)
    assert len(painted) <= kept.stars["n"]
    for a, y in drafts.items():
        fresh = redraw(small.kept)
        d = np.abs(y - fresh.draw("natural", options({"star_colour_amount": a}))[0]) * 255
        assert d.mean() < 0.6, (a, d.mean())
        star = fresh.painted("natural", options({"star_colour_amount": a}))[1] > 0.5      # (stars are little of the whole, #1800)
        assert d[star].mean() < (0.1 if by == 1 else 2.0), (a, d[star].mean())


def test_a_step_that_fails_in_one_strip_ends_them_all():
    x, valid = np.ones((400, 50, 3), np.float32), np.ones((400, 50), bool)

    def tone(_y):
        raise ValueError("no")
    with pytest.raises((ValueError, again.threading.BrokenBarrierError)):
        again.Again(3).stretch(x, valid, NOISE, options({}), levels=again.Levels(np.linspace(0, 1, 100)), tone=tone)


def test_ring_medians_are_numpys():
    rng = np.random.default_rng(1)
    for i in range(300):
        shape, n = tuple(rng.integers(1, 30, 2)), int(rng.integers(1, 15))
        e = rng.normal(0, 1, shape).astype(np.float64 if i % 4 == 0 else np.float32)
        e = e.round(1) if i % 3 == 0 else e                 # (equal values too)
        ring = rng.integers(0, n, shape)
        want = np.array([np.median(e[ring == k]) if (ring == k).any() else 0.0 for k in range(n)])
        got = starcolour.ring_medians(e, ring, n)
        assert got.dtype == want.dtype and np.array_equal(got, want)

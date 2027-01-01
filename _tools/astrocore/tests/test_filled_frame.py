"""A nebula that covers the whole picture isn't taken for sky (#1595): known from the catalogue's size and the
gear's image scale, and a plane under the darkest parts instead of the usual sky model. Made-up nebulae with a
known brightness everywhere, over a light-pollution gradient."""
import copy
import json

import numpy as np
import pytest

from astrocore import diagnose, finish, keep, looks, render, skycat
from astrocore.defaults import DEFAULTS
from astrocore.events import Reporter
from astrocore import layout

H, W = 480, 720
RED = np.array([1.0, 0.55, 0.6])


def _knots(rng) -> np.ndarray:
    """Clouds of every size, 0 to 1."""
    k = np.hypot(np.fft.fftfreq(H)[:, None], np.fft.rfftfreq(W)[None]) * W
    k[0, 0] = 1
    a = np.fft.irfft2(np.fft.rfft2(rng.normal(size=(H, W))) * k ** -1.5, s=(H, W))
    return (a - a.min()) / np.ptp(a)


def _field(seed: int, reach: float = 0.8, stars: int = 200) -> tuple[np.ndarray, np.ndarray]:
    """(a picture, the nebula alone): a bright middle, faint light that falls to a third at `reach` widths, and
    white stars."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W]
    u, v = (xx - W / 2) / W, (yy - H / 2) / H
    cx, cy = rng.uniform(-0.15, 0.15, 2)
    r = np.hypot(u - cx, (v - cy) * H / W)
    neb = (0.4 * np.exp(-r / 0.06) + 0.06 * np.exp(-(r / reach) ** 2)) * (0.35 + _knots(rng))
    neb = neb[..., None] * RED
    sky = (0.05 + 0.03 * (rng.uniform(-1, 1) * u + rng.uniform(-1, 1) * v))[..., None] * [1.1, 1.0, 0.9]
    light = np.zeros((H, W))
    for x, y, peak in zip(rng.uniform(12, W - 12, stars), rng.uniform(12, H - 12, stars), 0.03 * rng.pareto(1.2, stars) + 0.03,
                          strict=True):
        near = np.s_[int(y) - 10:int(y) + 11, int(x) - 10:int(x) + 11]
        light[near] += min(peak, 0.6) * np.exp(-((xx[near] - x) ** 2 + (yy[near] - y) ** 2) / (2 * 1.5 ** 2))
    return (neb + sky + light[..., None] + rng.normal(0, 0.002, (H, W, 3))).astype(np.float32), neb


def _errors(img: np.ndarray, neb: np.ndarray, **how) -> tuple[float, float]:
    """(how far the faint light's shape is off, how much of it was taken away), over the fainter two thirds."""
    import cv2
    x = img - finish.background_builtin(img, np.ones((H, W), bool), 3, 32, **how)["model"]
    left, true = (cv2.GaussianBlur(a.mean(axis=2).astype(np.float32), (0, 0), 12) for a in (x, neb))
    faint = true < np.percentile(true, 67)
    d = (left - true)[faint]
    return float(np.std(d)), float(-np.median(d))


def test_a_nebula_that_fills_the_frame_keeps_its_faint_light():
    got = np.array([[_errors(*_field(s)), _errors(*_field(s), filled=True)] for s in range(8)])
    before, now = got.mean(axis=0)
    assert now[0] < 0.75 * before[0], (before, now)         # the faint light's shape is nearer the truth
    assert now[1] < 0.85 * before[1], (before, now)         # and less of it is gone


@pytest.mark.parametrize("name,w,h,fills", [
    ("M42 - Orion Nebula", 50, 44, True), ("M42", 120, 80, False),          # 90' x 60' in the catalogue
    ("M51 - Whirlpool Galaxy", 16, 12, False),                              # sky in the corners
    ("M31 - Andromeda Galaxy", 100, 70, False),                             # long and thin: sky beside it
    ("NGC 7000 - North America Nebula", 25, 20, True),
    ("NGC 6960 - Veil Nebula", 60, 40, False),                              # threads with sky between them
    ("M44 - Beehive", 30, 20, False),                                       # stars alone
    ("M27", 24, 22, False)])
def test_what_fills_a_picture(name, w, h, fills):
    assert (skycat.covers(skycat.find(name), w, h) >= finish.FILLED_SHARE) == fills
    assert (finish._filling(name, (h * 60, w * 60), 1.0) is not None) == fills


def test_unknown_names_and_scales_fill_nothing():
    assert skycat.covers(None, 10, 10) == 0
    assert finish._filling("My first night", (480, 720), 1.0) is None
    assert finish._filling("M42", (480, 720), None) is None


class _Log(Reporter):
    def __init__(self):
        super().__init__("test")
        self.lines = []

    def info(self, text, *a, **k):
        self.lines.append(text)


def _finished(tmp_path, img, on: bool, scale: float | None = 3.0, **more) \
        -> tuple[dict, dict, np.ndarray, list[str]]:
    """The finish of a picture of M 42: (report.json, diagnosis.json, the linear picture, the log)."""
    src, out, log = tmp_path / "combined_float32.tif", tmp_path / f"f-{on}", _Log()
    render.write_float(src, img * 1000)
    settings = copy.deepcopy(DEFAULTS)
    settings["finish"].update({"engine": "builtin", "colour": "none", "looks": ["natural"], "crop": "none", "chart": False,
                               "background_filled": on, **more})
    settings["platesolve"]["enabled"] = False
    finish.finish_one(src, out, settings, log, None, object_name="M42 - Orion Nebula", scale_hint=scale)
    read = [json.loads(layout.at(out, f"finish/{n}").read_text(encoding="utf-8")) for n in ("report.json", diagnose.FILE_JSON)]
    return *read, render.read_float(layout.at(out, "linear_calibrated_float32.tif")), log.lines


def _grey(y: np.ndarray, neb: np.ndarray) -> tuple[float, float, float]:
    """A finished picture (0..1) in grey levels: (its darkest twentieth, the nebula's middling light, the noise)."""
    import cv2
    g = y.mean(axis=2) * 255
    true = cv2.GaussianBlur(neb.mean(axis=2).astype(np.float32), (0, 0), 6)
    low, high = np.percentile(true, [40, 60])
    fine = np.abs(g - cv2.medianBlur(g.astype(np.float32), 5))
    dark = true < np.percentile(true, 30)
    return float(np.percentile(g, 5)), float(np.median(g[(true > low) & (true < high)])), 1.4826 * float(np.median(fine[dark]))


@pytest.mark.parametrize("seed,method", [(2, "natural"), (5, "natural"), (7, "ghs"), (5, "arcsinh")])
def test_the_finished_faint_light_stands_above_the_sky(tmp_path, monkeypatch, seed, method):
    """The stretch doesn't put the nebula's own middle at the sky's place (#1733): the middling light ends well above
    the darkest parts, which stay dark, and without the noise of a stretch from the darkest parts alone."""
    img, neb = _field(seed)

    def made(what):
        _finished(tmp_path / what, img, True, stretch_method=method)
        return _grey(render.read_float(layout.at(tmp_path / what / "f-True", "natural.tif")) / 65535, neb)
    for what in ("now", "before", "darkest"):
        (tmp_path / what).mkdir()
    dark, faint, noise = made("now")
    stats = finish.level_stats
    monkeypatch.setattr(finish, "level_stats", lambda v, pct, filled=False: stats(v, pct))
    _, faint_before, _ = made("before")

    def from_the_darkest(v, pct, filled=False):
        d = v[v <= np.percentile(v, 2 * finish.DARKEST_PCT)]
        return *stats(d, pct)[:2], stats(v, pct)[2]
    monkeypatch.setattr(finish, "level_stats", from_the_darkest)
    _, faint_darkest, noise_darkest = made("darkest")
    assert dark < 18 and faint > dark + 9, (dark, faint)                            # plain sky is at 18
    assert faint_before + 4 < faint < faint_darkest - 4, (faint_before, faint, faint_darkest)
    assert noise < 0.75 * noise_darkest and noise < 2, (noise, noise_darkest)


def test_the_finish_tab_draws_the_same(tmp_path):
    """Each look, drawn from what the finish kept, has the stretch of the finish; one of an earlier run keeps its own."""
    report, *_ = _finished(tmp_path, _field(3)[0], True, looks=["natural", "hdr", "enhanced"])
    kept = keep.Kept(keep.find(tmp_path / "f-True"))
    fs = finish.resolve_options(kept.meta["finish"])
    assert kept.meta["filled"] is True
    for look in ("natural", "hdr", "enhanced"):
        _, p = looks.Redraw(kept).draw(look, fs)
        for k in ("black", "median", "mad", "asinh"):
            assert p[k] == pytest.approx(report["looks"][look][k], rel=0.02), (look, k)
    now = looks.Redraw(kept).draw("natural", fs)[1]["asinh"]
    del kept.meta["filled"]
    assert looks.Redraw(kept).draw("natural", fs)[1]["asinh"] < 0.7 * now


@pytest.mark.parametrize("on,scale,filled", [(True, 3.0, True), (False, 3.0, False), (True, 30.0, False),
                                             (True, None, False)])
def test_the_finish_notices_and_says_so(tmp_path, on, scale, filled):
    report, diagnosis, _, lines = _finished(tmp_path, _field(3)[0], on, scale)
    assert report["background"]["degree"] == (1 if filled else 3)
    assert (report["background"]["filled_by"] or {}).get("object") == ("M 42 Great Orion Nebula" if filled else None)
    assert any("covers the whole picture" in t for t in lines) == filled
    assert ("covers the whole picture" in diagnosis["not_judged"].get("gradient", "")) == filled


def test_the_faint_light_keeps_more_of_its_colour(tmp_path):
    """The red of the nebula's middling light, which the usual sky model takes away with it (measured without
    finish.sky_colour, which fades colour in the faintest parts of any picture)."""
    kept = []
    for seed in (2, 5, 7):
        img, neb = _field(seed)
        true = neb.mean(axis=2)
        part = (true > np.percentile(true, 50)) & (true < np.percentile(true, 90))
        want = 1000 * float(np.median((neb[..., 0] - neb[..., 1])[part]))
        got = [_finished(tmp_path, img, on, sky_colour="keep")[2] for on in (False, True)]
        kept.append([float(np.median((x[..., 0] - x[..., 1])[part])) / want for x in got])
    before, now = np.mean(kept, axis=0)
    assert now > before + 0.1 and now < 1.1, (before, now)

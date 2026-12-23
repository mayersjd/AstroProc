"""Subframe weighting (#203): "quality" weighs each frame by sharpness, roundness and star count as
well as noise, so soft or trailed frames count for less and the stack's stars come out smaller."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import stack as S  # noqa: E402

H, W = 120, 160
STARS = [(40.0, 30.0), (110.0, 70.0), (70.0, 95.0)]


def _rec(noise=0.01, fwhm=3.0, elong=1.1, stars=200, **kw):
    return {"noise_norm": noise, "fwhm": fwhm, "elong": elong, "stars": stars, **kw}


def test_noise_and_equal_unchanged():
    frames = [_rec(noise=0.01), _rec(noise=0.02), _rec(noise=0.005)]
    w, info = S.frame_weights(frames, "noise")
    assert np.allclose(w, [0.25, 0.0625, 1.0]) and info["method"] == "noise"
    w, info = S.frame_weights(frames, "equal")
    assert np.array_equal(w, np.ones(3)) and info["formula"] == "w = 1"


def test_quality_parts():
    frames = [_rec(), _rec(fwhm=6.0), _rec(elong=2.2), _rec(stars=100), _rec(noise=0.02)]
    w, info = S.frame_weights(frames, "quality")
    # twice the fwhm: a quarter; twice the elongation: a half; half the stars: a half; twice the noise: a quarter
    assert np.allclose(w, [1.0, 0.25, 0.5, 0.5, 0.25])
    assert info["method"] == "quality" and set(info["parts"]) == {"noise", "sharpness", "roundness", "stars"}
    assert info["spread"] == 0.25
    # more stars than the median doesn't raise a frame above 1, and rounder than round counts as round
    w, _ = S.frame_weights([_rec(stars=400, elong=0.9), _rec(stars=200, elong=1.0), _rec(stars=200)], "quality")
    assert np.allclose(w, [1.0, 1.0, 1 / 1.1])


def test_quality_missing_measures_count_as_the_median():
    frames = [_rec(), _rec(fwhm=float("nan")), _rec(fwhm=5.0), {"noise_norm": 0.01, "fwhm": 3.0}]
    w, info = S.frame_weights(frames, "quality")
    assert np.all(np.isfinite(w)) and w.max() == 1.0
    assert np.isclose(w[1], 1.0) and np.isclose(w[2], 0.36)     # nan takes the median of 3, 5, 3
    assert info["parts"]["roundness"][3] == 1.0
    assert S.frame_weights([], "quality")[0].size == 0


def test_unknown_method_named():
    with pytest.raises(ValueError, match="quality"):
        S.frame_weights([_rec()], "snr")


def _sigma(fwhm):
    return fwhm / 2.3548


def _fake_load(path, group, cal_dir, pattern=None, deband=False):
    """Frame i's stars are as wide as its name says (f_<i>_<fwhm>), on a flat sky."""
    fwhm = float(Path(path).stem.split("_")[2])
    yy, xx = np.mgrid[0:H, 0:W]
    img = np.full((H, W), 0.1, np.float32)
    s = _sigma(fwhm)
    for x, y in STARS:
        img += (0.5 * (3.0 / fwhm) ** 2 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))).astype(np.float32)
    mosaic = (img * 1000).astype(np.uint16)
    return mosaic, {"black": [0], "clip": 60000, "cfa": [[0, 1], [3, 2]]}, img, np.ones((H, W), bool)


def _stack(frames):
    job = {"group": "g", "cal_dir": "/x", "shape": [H, W], "ref_bg": [0.1] * 3, "sat_level": 0.99,
           "interp": "linear", "clip_sigma": 3.0, "min_clip_frames": 3, "pattern": None, "deband": False,
           "pass": 1, "frames": frames, "rows": [0, H], "small_maps": False}
    r = S.accumulate(job)
    return (r["swx"] / np.maximum(r["sw"], 1e-9)[..., None]).mean(axis=2)


def _width2(img):
    """The first star's second-moment width (px^2): grows as the star's width squared."""
    x, y = STARS[0]
    cut = np.clip(img[int(y) - 15:int(y) + 16, int(x) - 15:int(x) + 16] - 0.1, 0, None)
    yy, xx = np.mgrid[-15:16, -15:16]
    return float((cut * (xx ** 2 + yy ** 2)).sum() / cut.sum())


def test_quality_weights_give_smaller_stars(monkeypatch):
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    fw = [3.0, 3.0, 3.0, 6.0, 6.0, 6.0]                    # three sharp frames, three soft ones, equally noisy
    recs = [_rec(fwhm=f) | {"path": f"/x/f_{i}_{f}.cr2", "m": [[1, 0, 0], [0, 1, 0]], "k": 1.0,
                            "bg": [0.1] * 3} for i, f in enumerate(fw)]
    areas = {}
    for method in ("noise", "quality"):
        wts, _ = S.frame_weights(recs, method)
        for r, w in zip(recs, wts, strict=True):
            r["w"] = float(w)
        areas[method] = _width2(_stack(recs))
    sharp = _width2(_stack([r | {"w": 1.0} for r in recs[:3]]))
    assert sharp < areas["quality"] < areas["noise"]


def _group(n=20, poor=0.0, fwhm=6.0, elong=2.5, seed=4):
    """n frames of 4 px round stars, a part of them soft or trailed instead, each a little different."""
    rng = np.random.default_rng(seed)
    out = [_rec(noise=0.01 * rng.uniform(0.95, 1.05), fwhm=4.0 * rng.uniform(0.95, 1.05), elong=1.1 * rng.uniform(0.98, 1.05))
           for _ in range(n)]
    for f in out[:round(poor * n)]:
        f.update(fwhm=fwhm * rng.uniform(0.9, 1.1), elong=elong * rng.uniform(0.9, 1.1))
    return out


def test_auto_keeps_noise_weights_for_an_even_group():
    for frames in (_group(), _group(poor=0.3), _group(n=6, poor=0.7)):     # even; a few poor ones; too few to tell
        w, info = S.frame_weights(frames, "auto")
        plain, _ = S.frame_weights(frames, "noise")
        assert np.array_equal(w, plain) and info["method"] == "noise" and info["asked"] == "auto" and info["why"]


def test_auto_takes_quality_weights_when_most_frames_are_poor():
    frames = _group(poor=0.7)
    w, info = S.frame_weights(frames, "auto")
    assert np.array_equal(w, S.frame_weights(frames, "quality")[0])
    assert info["method"] == "quality" and info["unevenness"]["ratio"] > 3 and "times the sky" in info["why"]
    assert info["unevenness"]["best_elong"] < 1.2 and info["unevenness"]["elong"] > 2

    class Rep:
        said = []

        def info(self, t):
            self.said.append(t)
    S._weights_line("g", info, Rep())
    S._weights_line("g", S.frame_weights(frames, "quality")[1], Rep())       # asked for: nothing to explain
    assert len(Rep.said) == 1 and "auto chose quality" in Rep.said[0]


def test_auto_gives_rounder_stars_when_most_frames_are_trailed(monkeypatch):
    """14 of 20 frames are trailed to an elongation of 2.5; the stack's stars are rounder than with noise weights."""
    def load(path, group, cal_dir, pattern=None, deband=False):
        elong = float(Path(path).stem.split("_")[2])
        yy, xx = np.mgrid[0:H, 0:W]
        s = _sigma(4.0)
        img = np.full((H, W), 0.1, np.float32)
        for x, y in STARS:
            img += (0.5 / elong * np.exp(-((xx - x) ** 2 / elong ** 2 + (yy - y) ** 2) / (2 * s * s))).astype(np.float32)
        return ((img * 1000).astype(np.uint16), {"black": [0], "clip": 60000, "cfa": [[0, 1], [3, 2]]}, img,
                np.ones((H, W), bool))
    monkeypatch.setattr(S, "_load_calibrated", load)
    elongs = [2.5] * 14 + [1.0] * 6
    recs = [_rec(fwhm=4.0 * e ** 0.5, elong=e) | {"path": f"/x/f_{i}_{e}.cr2", "m": [[1, 0, 0], [0, 1, 0]], "k": 1.0,
                                                 "bg": [0.1] * 3} for i, e in enumerate(elongs)]

    def longness(method):
        for r, w in zip(recs, S.frame_weights(recs, method)[0], strict=True):
            r["w"] = float(w)
        x, y = STARS[0]
        cut = np.clip(_stack(recs)[int(y) - 15:int(y) + 16, int(x) - 15:int(x) + 16] - 0.1, 0, None)
        yy, xx = np.mgrid[-15:16, -15:16]
        return float(np.sqrt((cut * xx ** 2).sum() / (cut * yy ** 2).sum()))
    assert longness("auto") < 0.85 * longness("noise")


def test_the_session_health_names_an_uneven_group():
    from astrocore import health
    clock = health.Clock(None)

    def found(poor):
        rows = [{"t": 60.0 * i, "stars": 200, "sky": 0.02, "fwhm": f["fwhm"], "elong": f["elong"], "cls": "light"}
                for i, f in enumerate(_group(poor=poor))]
        order = np.random.default_rng(1).permutation(len(rows))              # the poor frames all through the night
        rows = [{**rows[j], "t": 60.0 * i} for i, j in enumerate(order)]
        return [f for f in health.night_findings(rows, "g", clock)[0] if f["kind"] == "uneven"]
    assert not found(0.0)
    f = found(0.7)
    assert len(f) == 1 and "The optics can do better" in f[0]["message"] and f[0]["ratio"] > 3

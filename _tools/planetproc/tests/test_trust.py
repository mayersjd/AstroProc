"""Which detail can be trusted (trust.py, #1292): on discs whose true detail is known, detail coarser than the
figure matches the truth and finer detail doesn't."""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from planetproc import config, faithful, pipeline, post, report, trust
from planetproc.post import _disc_curve
from astrocore.lucky.imgutil import to_lum
from astrocore.lucky.sharpen import radial_filter


def _truth(seed, radius):
    """A limb-darkened disc with belts and fractal texture down to the pixel."""
    size = int(radius * 3.7) // 2 * 2
    rng = np.random.default_rng(seed)
    f = np.hypot(np.fft.fftfreq(size)[:, None], np.fft.rfftfreq(size)[None, :])
    f[0, 0] = 1
    tex = np.fft.irfft2(np.fft.rfft2(rng.standard_normal((size, size))) * f ** -1.6 * (f > 1 / (2 * radius)), s=(size, size))
    yy, xx = np.mgrid[:size, :size] - size / 2 + 0.5
    rr = np.hypot(xx, yy) / radius
    return np.where(rr < 1, (1 + 0.12 * np.sin(yy / radius * 9) + 0.05 * tex / tex.std())
                    * (0.35 + 0.65 * np.sqrt(np.clip(1 - rr ** 2, 0, 1))), 0).astype(np.float32)


def _capture(seed, radius=50, blur=1.8, noise=0.006):
    """(truth, stack, the half-stacks' noise image): the truth blurred, with noise a stack's interpolation softened."""
    t = _truth(seed, radius)
    rng = np.random.default_rng(seed + 100)
    a, b = (cv2.GaussianBlur(rng.normal(0, noise * np.sqrt(2), t.shape).astype(np.float32), (0, 0), 0.6) for _ in "ab")
    return t, cv2.GaussianBlur(t, (0, 0), blur) + (a + b) / 2, (a - b) / 2


def _finish(stack, noise, optics=None, **more):
    cfg = config.load_config(None, {"post": {"pad_factor": 1.5, **more.pop("post", {})}})
    k = 0.6 / float(np.percentile(stack, 99.9))
    out, rep = post.process(np.dstack([stack * k + 0.02] * 3), None if noise is None else np.dstack([noise * k] * 3),
                            config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None, planet="Jupiter",
                            optics=optics or {}, full_frame=True, **more)
    return to_lum(out), rep


def _agreement(a, truth, f, geo):
    """How well a picture and the truth agree at the scale 1/f on the disc: their correlation there."""
    def band(q):
        return np.exp(-0.5 * (np.log(np.maximum(q, 1e-6) / f) / 0.1) ** 2)
    m = geo["inner"]
    return float(np.corrcoef(radial_filter(np.asarray(a, np.float32), band)[m], radial_filter(truth, band)[m])[0, 1])


def _ring_agreement(a, truth, f, geo, half_width=0.08):
    """Their correlation over the frequencies within 8 % of f (a Fourier ring correlation), through the finish's own
    window on the disc."""
    _, win = faithful.disc_window(geo["sd"], geo["diameter"], geo["sigma"])

    def spectrum(x):
        x = np.asarray(x, np.float32)
        return np.fft.fft2((x - cv2.GaussianBlur(x, (0, 0), geo["diameter"] / faithful.HIGHPASS)) * win)
    A, B = spectrum(a), spectrum(truth)
    q = np.hypot(np.fft.fftfreq(a.shape[0])[:, None], np.fft.fftfreq(a.shape[1])[None, :])
    ring = (q > f * (1 - half_width)) & (q < f * (1 + half_width))
    A, B = A[ring], B[ring]
    return float(np.real((A * np.conj(B)).sum()) / np.sqrt((np.abs(A) ** 2).sum() * (np.abs(B) ** 2).sum()))


@pytest.mark.parametrize("radius,blur,noise", [(70, 1.2, 0.006), (70, 1.8, 0.02), (45, 1.8, 0.006), (70, 2.6, 0.006)])
def test_coarser_detail_matches_the_truth_and_finer_doesnt(radius, blur, noise):
    """In the finished picture, after its sharpening. The limits stated in HOW-IT-WORKS: above 0.8 at sizes a third
    coarser than the figure, below 0.5 at sizes a third finer."""
    coarse, fine = [], []
    for seed in range(2):
        t, st, nz = _capture(seed, radius, blur, noise)
        final, rep = _finish(st, nz)
        d = rep["detail"]
        assert d["known"] and d["limited_by"] == "noise" and d["finest_arcsec"] is None and "pixels) is" not in d["text"]
        geo = post.geometry(st, (st > 0.12 * st.max()).astype(np.uint8))
        coarse.append(_ring_agreement(final, t, 1 / (1.33 * d["finest_px"]), geo))
        fine.append(_ring_agreement(final, t, min(1 / (0.75 * d["finest_px"]), 0.46), geo))
    assert np.mean(coarse) > 0.8 and np.mean(fine) < 0.5, (coarse, fine)


def test_more_noise_means_a_coarser_figure():
    sizes = [_finish(*_capture(1, noise=n)[1:])[1]["detail"]["finest_px"] for n in (0.002, 0.006, 0.02)]
    assert sizes == sorted(sizes) and sizes[2] > 1.4 * sizes[0]


def test_the_map_marks_where_the_picture_is_less_true():
    inside, outside = [], []
    for seed in range(4):
        t, st, nz = _capture(seed, noise=0.02)
        geo = post.geometry(st, (st > 0.12 * st.max()).astype(np.uint8))
        inner, win = faithful.disc_window(geo["sd"], geo["diameter"], geo["sigma"])
        snr, share, _, _ = _disc_curve(st, nz, geo["sd"], geo["diameter"], inner, win)
        f, _ = trust.cutoff(snr, geo["diameter"])
        wins = trust.noise_wins(st, nz, share, f, geo["sd"])
        assert 0.02 < wins[inner].mean() < 0.7 and not wins[geo["sd"] <= 0].any()
        inside.append(_agreement(st, t, f, {"inner": inner & wins}))
        outside.append(_agreement(st, t, f, {"inner": inner & ~wins}))
    assert np.mean(outside) > np.mean(inside) + 0.08, (inside, outside)


def test_arcseconds_the_telescopes_limit_and_the_final_scale():
    _, st, nz = _capture(2, blur=1.2, noise=0.001)
    d = _finish(st, nz, {"arcsec_px": 0.25})[1]["detail"]
    assert d["finest_arcsec"] == pytest.approx(0.25 * d["finest_px"], rel=0.01) and "arcseconds" in d["text"]
    small = _finish(st, nz, {"arcsec_px": 0.25, "aperture_mm": 60.0})[1]["detail"]                      # 60 mm: 1.9 arcsec
    assert small["limited_by"] == "telescope" and small["finest_arcsec"] == pytest.approx(1.89, abs=0.02) \
        and "telescope's own limit" in small["text"]
    twice = _finish(st, nz, {"arcsec_px": 0.25}, post={"final_scale": 2.0})[1]["detail"]
    assert twice["finest_px"] == pytest.approx(2 * d["finest_px"], rel=0.01) and twice["finest_arcsec"] == d["finest_arcsec"]


@pytest.mark.parametrize("case,words", [("no noise image", "no noise image"), ("estimated", "no noise image"),
                                        ("overexposed", "overexposed"), ("small", "too small")])
def test_unknown_is_said_with_the_reason(case, words):
    _, st, nz = _capture(0, radius=5 if case == "small" else 50)
    if case == "overexposed":
        st = np.minimum(st, 0.5 * st.max())
    d = _finish(st, None if case == "no noise image" else nz, noise_estimated=case == "estimated")[1]["detail"]
    assert d["known"] is False and words in d["why"] and d["text"].startswith("Which detail is reliable isn't known"), d


def test_nothing_above_the_noise_and_everything():
    assert trust.cutoff(np.full(25, 0.1), 100) == (None, "noise")
    f, by = trust.cutoff(np.full(25, 50.0), 100)
    assert by == "pixels" and f == pytest.approx(0.49)
    snr = np.r_[np.full(8, 50.0), 0.5, np.full(16, 3.0)]                       # a bump past the crossing doesn't count
    assert trust.cutoff(snr, 100)[0] < 0.18


def test_texture_the_finish_left_is_named():
    t, st, nz = _capture(0)
    geo = post.geometry(st, (st > 0.12 * st.max()).astype(np.uint8))
    inner, win = faithful.disc_window(geo["sd"], geo["diameter"], geo["sigma"])
    curve = _disc_curve(st, nz, geo["sd"], geo["diameter"], inner, win)[:2]
    grainy = st + np.random.default_rng(0).normal(0, 0.05, st.shape).astype(np.float32)
    quiet, loud = (trust.judge(st, nz, curve, geo, x, None, None)[0] for x in (st, grainy))
    assert "take it for noise" in loud["text"] and "take it for noise" not in quiet["text"]
    assert "compressed" in trust.judge(st, nz, curve, geo, st, None, None, lossy=True)[0]["text"]


def test_picture_index_and_log(tmp_path):
    t, st, nz = _capture(0, noise=0.02)
    final, rep = _finish(st, nz)
    result, said = {}, []

    class Prog:
        log = staticmethod(said.append)
    pipeline._reliable_detail(result, {"detail": rep["detail"], "_noise_wins": np.asarray(final > 0.3)}, final,
                              tmp_path / trust.FILE, Prog)
    im = cv2.imread(str(tmp_path / trust.FILE))
    assert im.shape[1] == 640 and result["detail"]["map"] == trust.FILE and rep["detail"]["text"] in said[0]
    b, r = im[..., 0].astype(int), im[..., 2].astype(int)
    assert ((r - b) > 40).mean() > 0.05                                                                 # amber is there
    card = report._card({"output": str(tmp_path), "planet": "Jupiter", "detail": result["detail"]}, tmp_path)
    assert "is not reliable here" in card
    assert "reliable here" not in report._card({"output": str(tmp_path), "planet": "Jupiter"}, tmp_path)      # an earlier result

"""Deconvolution with a PSF measured from the stack's own stars (#201): synthetic fields with a known blur."""
import cv2
import numpy as np
import pytest

from astrocore import deconv, stars

H = W = 600
NOISE = 1.0
STAR_SIGMA = 0.9            # the stars' own size before the blur
BLUR = 1.6                  # the known blur (Gaussian sigma, px)


def _field(seed=1, blur=BLUR, bright=None, n=250):
    rng = np.random.default_rng(seed)
    img = np.zeros((H, W), np.float32)
    yy, xx = np.mgrid[:H, :W]
    xs, ys = rng.uniform(20, W - 20, n), rng.uniform(20, H - 20, n)
    fl = 10 ** rng.uniform(1.5, 3.5, n)
    if bright is not None:                       # one very bright star in the middle
        xs, ys, fl = np.r_[xs, bright[0]], np.r_[ys, bright[1]], np.r_[fl, bright[2]]
    for x, y, f in zip(xs, ys, fl, strict=True):
        sl = (slice(max(0, int(y) - 10), int(y) + 11), slice(max(0, int(x) - 10), int(x) + 11))
        img[sl] += f / (2 * np.pi * STAR_SIGMA ** 2) * np.exp(-((xx[sl] - x) ** 2 + (yy[sl] - y) ** 2)
                                                              / (2 * STAR_SIGMA ** 2))
    img += 30 * np.exp(-((xx - 300) ** 2 + (yy - 300) ** 2) / (2 * 80 ** 2))      # a faint nebula
    if callable(blur):
        out = blur(img)
    else:
        out = cv2.GaussianBlur(img, (0, 0), blur)
    out = out + rng.normal(0, NOISE, out.shape).astype(np.float32)
    return np.repeat(out[..., None], 3, 2) * np.array([1.0, 0.9, 0.8], np.float32)


def _fwhm(rgb):
    return stars.shape_stats(stars.detect(rgb.mean(axis=2), sigma=8, valid=np.ones((H, W), bool)))["fwhm"]


def test_strengths():
    assert deconv.iterations({"deconvolution": "off"}) == 0
    assert deconv.iterations({"deconvolution": "normal"}) == 12
    assert deconv.iterations({"deconvolution": "off", "deconvolution_iterations": 7}) == 7
    assert deconv.iterations({}) == 0


def test_psf_measured_from_the_stars():
    rgb = _field()
    m = deconv.measure(rgb.mean(axis=2), np.ones((H, W), bool))
    truth = stars.FWHM_PER_SIGMA * np.hypot(STAR_SIGMA, BLUR)
    assert m["ok"] and m["stars"] >= 30
    assert m["fwhm"] == pytest.approx(truth, rel=0.12)
    assert m["psf"].sum() == pytest.approx(1.0, abs=1e-4) and m["grid"] is None


def test_known_blur_gives_smaller_stars_and_leaves_the_sky():
    rgb = _field()
    valid = np.ones((H, W), bool)
    out, info = deconv.deconvolve(rgb, valid, NOISE, 12)
    before, after = _fwhm(rgb), _fwhm(out)
    assert info["applied"] and info["psf_fwhm_px"] > 3.5
    assert after < 0.8 * before, (before, after)
    assert info["fwhm_after_px"] < info["psf_fwhm_px"]
    sky = (slice(0, 60), slice(0, 60))                # the sky's noise is left as it was
    assert stars.robust_noise(out.mean(axis=2)[sky]) == pytest.approx(stars.robust_noise(rgb.mean(axis=2)[sky]),
                                                                      rel=0.05)
    ratio = out[..., 2] / np.maximum(out[..., 0], 1e-6)
    lit = rgb.mean(axis=2) > 20
    assert np.allclose(ratio[lit], 0.8, atol=1e-3)    # colours unchanged


def test_no_ringing_around_a_bright_star():
    rgb = _field(seed=3, bright=(300.4, 200.6, 2.0e5))
    valid = np.ones((H, W), bool)
    out, _ = deconv.deconvolve(rgb, valid, NOISE, 25)
    L0, L1 = rgb.mean(axis=2), out.mean(axis=2)
    yy, xx = np.mgrid[:H, :W]
    ring = (np.hypot(xx - 300.4, yy - 200.6) > 3) & (np.hypot(xx - 300.4, yy - 200.6) < 25)
    assert L1[ring].min() >= L0[ring].min() - 1.5 * NOISE


def test_saturated_stars_are_protected():
    rgb = _field(seed=4, bright=(300.4, 200.6, 2.0e5))
    sat = float(np.percentile(rgb.mean(axis=2), 99.99)) * 0.5
    rgb = np.minimum(rgb, sat)
    out, info = deconv.deconvolve(rgb, np.ones((H, W), bool), NOISE, 25, clipped=rgb.max(axis=2) >= sat)
    core = (slice(195, 207), slice(295, 307))
    assert info["protected_fraction"] > 0
    assert np.allclose(out[core], rgb[core], rtol=0.02)


def test_too_few_stars_leaves_the_picture():
    rgb = np.random.default_rng(0).normal(0, NOISE, (200, 200, 3)).astype(np.float32)
    out, info = deconv.deconvolve(rgb, np.ones((200, 200), bool), NOISE, 12)
    assert not info["applied"] and "stars" in info["why"] and out is rgb


def test_a_psf_per_part_when_star_sizes_vary_across_the_field():
    def varying(img):
        a, b = cv2.GaussianBlur(img, (0, 0), 1.0), cv2.GaussianBlur(img, (0, 0), 2.4)
        t = np.linspace(0, 1, W, dtype=np.float32)[None, :]
        return a * (1 - t) + b * t                    # sharp on the left, soft on the right
    rgb = _field(seed=5, blur=varying, n=900)
    valid = np.ones((H, W), bool)
    m = deconv.measure(rgb.mean(axis=2), valid)
    assert m["ok"] and m["grid"] is not None
    left, right = m["cell_fwhm"][1][0], m["cell_fwhm"][1][2]
    assert right > 1.3 * left
    out, info = deconv.deconvolve(rgb, valid, NOISE, 12, measured=m)
    assert info["field_varying"]
    assert _fwhm(out) < 0.85 * _fwhm(rgb)
    # the blend leaves no seam: the parts' weights add up to 1 everywhere
    hats = deconv._hats(3, 101)
    assert np.allclose(sum(hats), 1.0)


def test_finish_reports_it_only_when_on(tmp_path):
    import copy
    import json

    from astrocore import defaults, finish, render
    from astrocore.events import Reporter

    rgb = _field(seed=6) * 1e-3 + 0.02
    src = tmp_path / "combined_float32.tif"
    render.write_float(src, rgb.astype(np.float32))
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"].update(looks=["natural"], crop="none", chart=False)
    settings["platesolve"]["enabled"] = False
    finish.finish_one(src, tmp_path / "off", settings, Reporter("test"), None)
    off = json.loads((tmp_path / "off" / "report.json").read_text())
    assert off["deconvolution"] == {"applied": False}
    settings["finish"]["deconvolution"] = "normal"
    finish.finish_one(src, tmp_path / "on", settings, Reporter("test"), None)
    on = json.loads((tmp_path / "on" / "report.json").read_text())["deconvolution"]
    assert on["applied"] and on["iterations"] == 12 and on["stars"] >= 20
    assert on["fwhm_after_px"] < on["psf_fwhm_px"]
    said = []
    assert finish.resolve_options({**defaults.DEFAULTS["finish"], "deconvolution": "max"},
                                  said.append)["deconvolution"] == "off" and said

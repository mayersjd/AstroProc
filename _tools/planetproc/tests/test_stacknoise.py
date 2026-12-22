"""A noise image for a stack that has none (stacknoise.estimate, #312): on a simulated capture stacked by
planetproc, the estimate's noise spectrum on the disc follows the half-stacks' difference far more
closely than the stack's own floor does. `python tests/test_stacknoise.py`."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, stack, stacknoise  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.imgutil import disc_mask, to_lum  # noqa: E402
from astrocore.lucky.sharpen import _F_CENTERS, _ring_power  # noqa: E402

H, W, R = 240, 320, 40


def _capture(seed, n=100, bayer="RGGB"):
    """A stack and its half-stacks' difference, from a capture with read and photon noise."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    pos = [(W / 2 + rng.normal(0, 1.5), H / 2 + rng.normal(0, 1.5)) for _ in range(n)]

    def frames():
        for cx, cy in pos:
            rr = np.hypot(xx - cx, yy - cy)
            disc = np.where(rr < R, 0.55 * np.sqrt(np.clip(1 - (rr / R) ** 2, 0, 1)) ** 0.4, 0).astype(np.float32)
            disc *= 1 + 0.15 * np.sin((yy - cy) / R * 9) * (rr < R)
            disc = cv2.GaussianBlur(disc, (0, 0), 1.6) + 0.04
            fr = disc + rng.normal(0, 1, (H, W)).astype(np.float32) * np.sqrt(0.015 ** 2 + 0.03 ** 2 * disc)
            yield (np.clip(fr, 0, 1) * 60000).astype(np.uint16)
    cfg = config.load_config(None, None)
    prof = config.planet_profile(cfg, "Jupiter")
    d = Path(tempfile.mkdtemp(prefix="planetproc_stacknoise_"))
    sources.write_ser(d / "t.ser", frames(), bayer=bayer)
    fs, _ = stack.extract(sources.open_source(str(d / "t.ser")), d / "w", cfg, lambda *a: None)
    res, _ = stack.stack(fs, cfg, prof, lambda *a: None)
    return res["image"], res["noise"]


def _factors(img, noise, est):
    """Median factor between the real noise's ring power on the disc and the estimate's, and the stack
    floor's (the finest rings' power, taken as flat: what the finish used before)."""
    lum = to_lum(img)
    inner = cv2.erode(disc_mask(lum, rel=0.12, dilate=0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    wi = cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 2.0)
    real = _ring_power(to_lum(noise), wi)
    sel = (_F_CENTERS > 0.05) & (_F_CENTERS < 0.45)
    floor = float(np.median(_ring_power(lum - float(np.median(lum[inner])), wi)[_F_CENTERS > 0.33]))
    f_est = float(np.exp(np.median(np.abs(np.log(_ring_power(to_lum(est), wi)[sel] / real[sel])))))
    f_floor = float(np.exp(np.median(np.abs(np.log(floor / real[sel])))))
    return f_est, f_floor


def test_the_estimate_follows_the_half_stacks_difference():
    for seed, bayer in ((1, "RGGB"), (3, None)):
        img, noise = _capture(seed, bayer=bayer)
        est, info = stacknoise.estimate(img)
        assert est is not None and est.shape == img.shape, info
        assert info["from"] == "sky" and info["sky_px"] > 5000, info
        f_est, f_floor = _factors(img, noise, est)
        assert f_est < 1.4, (seed, f_est, f_floor)
        assert f_est < f_floor, (seed, f_est, f_floor)
        again, _ = stacknoise.estimate(img)
        assert np.array_equal(est, again)       # the same picture is finished the same way twice


def test_a_tight_crop_falls_back_to_the_stack():
    img, _ = _capture(2, n=40)
    lum = to_lum(img)
    ys, xs = np.nonzero(lum > 0.5 * lum.max())
    cy, cx = int(ys.mean()), int(xs.mean())
    crop = img[cy - R - 12: cy + R + 12, cx - R - 12: cx + R + 12]
    est, info = stacknoise.estimate(crop)
    assert est is None and info["from"] == "stack" and "too little sky" in info["reason"], info


if __name__ == "__main__":
    test_the_estimate_follows_the_half_stacks_difference()
    test_a_tight_crop_falls_back_to_the_stack()
    print("PASSED")

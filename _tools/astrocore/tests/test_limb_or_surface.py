"""A limb is found where the Sun's or the Moon's disc ends, and nowhere else: not on a close-up of the surface (#1722),
nor as a small circle through the ground beside an uneven lunar limb (#1724). Without a limb, the blur comes from the
close-up's own detail."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks  # noqa: E402
from astrocore.lucky import disctool, sharpen, synthetic  # noqa: E402


def _texture(shape, g, sx, sy=None):
    x = cv2.GaussianBlur(g.normal(size=shape).astype(np.float32), (0, 0), sigmaX=sx, sigmaY=sy or sx)
    return x / x.std()


def _surface(seed, n=200):
    """The chromosphere in close-up: texture at three scales and a few bright patches, no limb anywhere."""
    g = np.random.default_rng(seed)
    x = 1 + 0.03 * _texture((n, n), g, 2) + 0.05 * _texture((n, n), g, 6) + 0.08 * _texture((n, n), g, 18)
    yy, xx = np.mgrid[:n, :n]
    for _ in range(3):
        cx, cy = g.uniform(0, n, 2)
        x += g.uniform(0.2, 0.6) * np.exp(-((xx - cx) ** 2 / (2 * g.uniform(6, 22) ** 2)
                                            + (yy - cy) ** 2 / (2 * g.uniform(6, 22) ** 2)))
    return x.astype(np.float32)


def _uneven_limb(seed, n=480, r=2500):
    """The Moon's edge near a pole: mountains in profile, long shadows; blurred by 1.5 px."""
    g = np.random.default_rng(seed)
    yy, xx = np.mgrid[:n, :n].astype(np.float32)
    relief = cv2.GaussianBlur(g.normal(size=(1, n)).astype(np.float32), (0, 0), 25)
    top = 270 + r - np.sqrt(r * r - (xx - n / 2) ** 2) + 5 * relief / relief.std()
    land = np.clip(0.55 + 0.3 * _texture((n, n), g, 16, 5), 0.03, 1)
    land[_texture((n, n), g, 22, 7) > 1] = 0.03
    im = cv2.GaussianBlur(np.where(yy > top, land, 0.02).astype(np.float32), (0, 0), 1.5)
    return im + 0.002 * g.normal(size=(n, n)).astype(np.float32)


def _disc(seed, kind, haze, n=400):
    """The Sun's arc or whole disc, or a Moon, under haze (its share of the light): (picture, radius)."""
    g = np.random.default_rng(seed)
    yy, xx = np.mgrid[:n, :n].astype(np.float32)
    r, cx, cy = 150.0, 200.0, 200.0
    if kind == "arc":
        r = g.uniform(500, 1200)
        a, d = g.uniform(0, 2 * math.pi), r - g.uniform(-60, 60)
        cx, cy = n / 2 + d * math.cos(a), n / 2 + d * math.sin(a)
    x, y = (xx - cx) / r, (yy - cy) / r
    mu = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    if kind in ("crescent", "gibbous"):
        i = math.radians(130 if kind == "crescent" else 50)
        light = np.clip(x * math.sin(i) + mu * math.cos(i), 0, 1) ** 0.6
    else:
        light = 0.4 + 0.6 * mu
    im = np.where(mu > 0, light * (1 + 0.04 * _texture((n, n), g, 5)), 0).astype(np.float32)
    return cv2.GaussianBlur(im, (0, 0), 1.5) * (1 - haze) + haze + 0.004 * g.normal(size=(n, n)).astype(np.float32), r


def test_a_surface_has_no_limb():
    got = [disks.fit_limb(_surface(s)) for s in range(60)]
    assert sum(f["ok"] for f in got) <= 3                       # (without the check: about one in three)
    assert any("goes on beyond" in f["reason"] for f in got)


def test_an_uneven_limb_gets_no_small_circle():
    fits = [disks.fit_limb(_uneven_limb(s)) for s in range(20)]
    assert sum(f["ok"] for f in fits) <= 1                      # (without the check: half of them, under half the radius)


@pytest.mark.parametrize("kind", ["arc", "whole", "crescent", "gibbous"])
def test_a_real_limb_is_kept_in_any_haze(kind):
    for haze in (0.0, 0.3, 0.6):
        for seed in range(3):
            im, r = _disc(seed, kind, haze)
            f = disks.fit_limb(im)
            assert f["ok"] and f["r"] == pytest.approx(r, rel=0.1) and f["edge_share"] > 0.97, (kind, haze, seed, f)


def test_a_refined_limb_keeps_to_the_size_asked_for():
    """The arc at the tip of a crescent, 22 degrees of it: refined, it went from 270 px or more to 207."""
    im = synthetic.moon(700, 700, 350, 350, 300, phase_deg=145, bright_pa_deg=90.0, seed=145)
    im = cv2.GaussianBlur(im, (0, 0), 1.5)[250:, 250:]
    f = disks.fit_limb(im, r_range=(270, 330))
    assert not f["ok"] or 264 <= f["r"] <= 337


def test_prominences_dont_hide_the_limb():
    im, r = _disc(1, "whole", 0.0)
    yy, xx = np.mgrid[:400, :400]
    for a in (0.3, 2.0):                                         # as bright as the disc, which real ones aren't
        im[np.hypot(xx - 200 - 156 * math.cos(a), yy - 200 - 156 * math.sin(a)) < 6] = 1.0
    f = disks.fit_limb(im)
    assert f["ok"] and f["r"] == pytest.approx(r, rel=0.02)


def _craters(n, seed):
    g = np.random.default_rng(seed)
    yy, xx = np.mgrid[:n, :n].astype(np.float32)
    h = 1.5 * _texture((n, n), g, 12)
    for _ in range(200):
        r = min(60.0, 3 / g.uniform(0.03, 1))
        cx, cy = g.uniform(0, n, 2)
        q = np.hypot(xx - cx, yy - cy) / r
        h += r * 0.18 * np.where(q < 1, q * q - 0.75, 0.25 * np.exp(-((q - 1) / 0.25) ** 2))
    return np.clip(0.4 - 1.1 * np.gradient(h, axis=1), 0.02, 1.2).astype(np.float32)


@pytest.mark.parametrize("sigma", [1.5, 2.5, 3.5])
def test_the_blur_is_measured_from_the_detail(sigma):
    n = 320
    inner = sharpen._frame_inner((n, n))
    for seed in range(3):
        g = np.random.default_rng(seed)
        noise = 0.002 * g.normal(size=(2, n, n)).astype(np.float32)
        got = sharpen.blur_from_detail(cv2.GaussianBlur(_craters(n, seed), (0, 0), sigma) + noise[0], noise[1], inner)
        assert got == pytest.approx(sigma, rel=0.25)


def test_no_blur_is_read_from_noise():
    g = np.random.default_rng(0)
    a, b = g.normal(size=(2, 300, 300)).astype(np.float32)
    assert sharpen.blur_from_detail(1 + a, b, sharpen._frame_inner((300, 300))) is None
    assert sharpen.blur_from_detail(a[:30, :30], b[:30, :30], np.ones((30, 30))) is None


def test_an_uneven_limb_isnt_oversharpened():
    """#1724: the blur was read as 6 px where it is 1.5, across a circle through the landscape."""
    for seed in range(8):
        im = _uneven_limb(seed)
        fit = disks.fit_limb(im)
        if fit["ok"]:
            continue
        noise = 0.002 * np.random.default_rng(99).normal(size=im.shape).astype(np.float32)
        _out, rep = sharpen.sharpen_disc(im, noise, fit)
        assert rep["blur"].startswith("measured from the detail") and 1.0 <= rep["psf_sigma_px"] <= 2.25, rep


def test_the_gear_gives_a_close_ups_radius_only_when_it_agreed():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    sun, t = SimpleNamespace(body="sun"), datetime(2026, 5, 1, 9, tzinfo=timezone.utc)
    got = disctool._close_up_radius(sun, {"expected_scale_arcsec_px": 1.0, "mismatches": []}, t, 2.0, None)
    assert got == pytest.approx(2 * 953, rel=0.01)               # the Sun's radius on 1 May, drizzled x2
    assert disctool._close_up_radius(sun, {"expected_scale_arcsec_px": 1.0, "mismatches": ["too small"]}, t, 1, None) is None
    assert disctool._close_up_radius(sun, None, t, 1, None) is None
    assert disctool._close_up_radius(sun, {"expected_scale_arcsec_px": 1.0}, None, 1, None) is None


def test_a_short_piece_of_limb_is_called_that():
    """#1781: under 60 degrees of limb the blur comes from the detail, but the limb is there."""
    im = np.random.default_rng(1).normal(1000, 5, (200, 200)).astype(np.float32)
    noise = np.random.default_rng(2).normal(0, 2, im.shape).astype(np.float32)
    short = {"ok": True, "cx": 100.0, "cy": 900.0, "r": 800.0, "span_deg": 14.3}
    assert "only 14 degrees of the limb are in the frame" in sharpen.sharpen_disc(im, noise, short)[1]["blur"]
    assert "no limb in the frame" in sharpen.sharpen_disc(im, noise, {"ok": False})[1]["blur"]


def test_a_mosaics_warnings_name_the_captures():
    from astrocore.lucky import disctool
    result = {"panels": ["Sun/2026-05-01/sun_0900", "Sun/2026-05-01/sun_0902", "Sun/2026-05-01/sun_0904"], "warnings": []}
    disctool._mosaic_warnings(result, {"left_out": [{"panel": 2, "reason": "overlaps no other panel"}], "seams_flagged": [[0, 1]]})
    assert result["warnings"] == ["left out of the mosaic: sun_0904 (overlaps no other panel)",
                                  "a seam is still visible between sun_0900 and sun_0902"]


def test_a_file_without_exif_data_says_nothing(tmp_path, caplog):
    import logging

    from astrocore import frames
    logging.getLogger("exifread").setLevel(logging.NOTSET)
    (tmp_path / "a.fits").write_bytes(b"SIMPLE  =                    T" + b" " * 4000)
    frames.read_exif(tmp_path / "a.fits")
    assert "not recognized" not in caplog.text

"""Bayer drizzle for deep-sky stacks (stack.drizzle): the setting, finer stars than the plain stack on an
undersampled, dithered field, the warning for a night that was not dithered, and stacking in bands."""
import sys
from math import erf
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import drizzle as D  # noqa: E402
from astrocore import stack as S  # noqa: E402

H, W = 96, 128
SIGMA = 0.42           # star sigma in sensor pixels: badly undersampled (FWHM ~1 px)
CFA = [[0, 1], [3, 2]]
RNG = np.random.default_rng(3)
STARS = [(x, y) for y in np.arange(14, H - 14, 17.0) for x in np.arange(14, W - 14, 17.0)]
STARS = [(x + RNG.uniform(-3, 3), y + RNG.uniform(-3, 3)) for x, y in STARS]


def _pix(c, a):
    """The integral over a pixel [a - 0.5, a + 0.5] of a unit Gaussian at c with sigma SIGMA."""
    s = SIGMA * np.sqrt(2)
    return 0.5 * (np.vectorize(erf)((a + 0.5 - c) / s) - np.vectorize(erf)((a - 0.5 - c) / s))


def _frame(dx, dy, seed):
    """A frame whose pixel (x, y) sees the reference's (x + dx, y + dy): stars of a grey colour."""
    img = np.full((H, W), 0.05, np.float64)
    xs, ys = np.arange(W), np.arange(H)
    for x, y in STARS:
        img += 2.0 * np.outer(_pix(y - dy, ys), _pix(x - dx, xs))
    img += np.random.default_rng(seed).normal(0, 0.002, img.shape)
    return img.astype(np.float32)


def _setup(monkeypatch, shifts):
    imgs = {i: _frame(dx, dy, i) for i, (dx, dy) in enumerate(shifts)}

    def load(path, group, cal_dir, pattern=None, deband=False):
        img = imgs[int(Path(path).stem.split("_")[1])]
        mosaic = (img * 1000 + 1024).astype(np.uint16)
        return mosaic, {"black": [1024], "clip": 60000, "cfa": CFA}, img.copy(), None
    monkeypatch.setattr(S, "_load_calibrated", load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: None)
    return [{"path": f"/x/f_{i}.cr2", "m": [[1, 0, dx], [0, 1, dy]], "k": 1.0, "bg": [0.05] * 3,
             "w": 1.0, "noise_norm": 0.002} for i, (dx, dy) in enumerate(shifts)]


def _stack(fn, frames, shape, tmp_path, rows=None, extra=None):
    rows = rows or (0, shape[0])
    job = {"group": "g", "cal_dir": "/x", "shape": list(shape), "ref_bg": [0.05] * 3, "sat_level": 0.99,
           "interp": "lanczos", "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False,
           "frames": frames, "rows": list(rows), "small_maps": False, **(extra or {})}
    p1 = fn({**job, "pass": 1})
    files = {}
    for k in ("sw", "swx", "swx2"):
        files[f"{k}_file"] = str(tmp_path / f"{k}.npy")
        np.save(files[f"{k}_file"], p1[k])
    files["n_file"] = str(tmp_path / "n.npy")
    np.save(files["n_file"], p1["ncount"])
    p2 = fn({**job, "pass": 2, **files})
    per = S._per_colour
    with np.errstate(invalid="ignore", divide="ignore"):
        mean1 = np.nan_to_num(p1["swx"] / per(p1["sw"]))
        st = np.where(per(p2["sw"]) > 0, p2["swx"] / per(p2["sw"]), mean1).astype(np.float32)
    return st, p1, p2


def _fwhm(img, s):
    """Median star FWHM, in sensor pixels, from second moments around each known star."""
    lum = img.mean(axis=2) - 0.05
    out = []
    r = int(round(3 * s))
    for x, y in STARS:
        u, v = int(round((x + 0.5) * s - 0.5)), int(round((y + 0.5) * s - 0.5))
        cut = np.clip(lum[v - r:v + r + 1, u - r:u + r + 1], 0, None)
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        tot = cut.sum()
        cx, cy = (cut * xx).sum() / tot, (cut * yy).sum() / tot
        var = (cut * ((xx - cx) ** 2 + (yy - cy) ** 2)).sum() / tot / 2
        out.append(2.355 * np.sqrt(var) / s)
    return float(np.median(out))


def _dithered(n=24, seed=7):
    r = np.random.default_rng(seed)
    return [(float(a), float(b)) for a, b in r.uniform(-3, 3, (n, 2))]


def test_setting():
    assert D.scale_of("off") is None and D.scale_of(None) is None and D.scale_of(False) is None
    assert D.scale_of(2) == 2.0 and D.scale_of("1.5") == 1.5 and D.scale_of("2x") == 2.0 and D.scale_of(1) == 1.0
    for bad in ("big", 4, 0.5):
        with pytest.raises(ValueError):
            D.scale_of(bad)
    assert D.out_shape((100, 151), 1.5) == (150, 226)


def test_drizzle_gives_finer_stars_than_the_plain_stack(monkeypatch, tmp_path):
    frames = _setup(monkeypatch, _dithered())
    plain, _, _ = _stack(S.accumulate, frames, (H, W), tmp_path)
    shape = D.out_shape((H, W), 2.0)
    dz, _, p2 = _stack(D.accumulate, frames, shape, tmp_path, extra={"drizzle": 2.0})
    dz, filled = D.fill_holes(dz, p2["sw"], 2.0)
    f_plain, f_dz = _fwhm(plain, 1.0), _fwhm(dz, 2.0)
    assert f_dz < 0.8 * f_plain, (f_plain, f_dz)
    inner = (slice(10, -10), slice(10, -10))
    assert filled[inner].mean() < D.HOLES_WARN                   # dithered: the colour grids are nearly all filled
    # the sky level and the colour are kept: grey stars stay grey
    sky = np.median(dz[inner].reshape(-1, 3), axis=0)
    assert np.allclose(sky, 0.05, atol=0.002)
    flux = [dz[..., c][inner].sum() / 4 for c in range(3)]
    assert max(flux) / min(flux) < 1.03
    # the total light is kept (a drizzled pixel is a quarter of a sensor pixel)
    tot_dz = float((dz[20:-20, 20:-20] - 0.05).sum()) / 4
    tot_plain = float((plain[10:-10, 10:-10] - 0.05).sum())
    assert abs(tot_dz / tot_plain - 1) < 0.03, (tot_dz, tot_plain)
    d = D.dither(frames, (H, W), 2.0)
    assert d["cell_share"] > D.SPREAD_WARN and d["spread_px"] > 3
    text, warn = D.message("g", 2.0, {"dither": d, "filled_share": float(filled[inner].mean())})
    assert not warn and "Bayer drizzle x2" in text


def test_a_night_without_dither_is_warned(monkeypatch, tmp_path):
    frames = _setup(monkeypatch, [(0.0, 0.0)] * 8)
    shape = D.out_shape((H, W), 2.0)
    st, _, p2 = _stack(D.accumulate, frames, shape, tmp_path, extra={"drizzle": 2.0})
    st, filled = D.fill_holes(st, p2["sw"], 2.0)
    share = float(filled[10:-10, 10:-10].mean())
    assert share > 0.5
    assert np.isfinite(st).all() and (st[10:-10, 10:-10] > 0.03).all()       # the gaps were filled
    d = D.dither(frames, (H, W), 2.0)
    assert d["cells_hit"] == 1 and d["spread_px"] == 0
    text, warn = D.message("g", 2.0, {"dither": d, "filled_share": share})
    assert warn and "not dithered enough" in text


def test_drizzle_in_bands_equals_the_whole_frame(monkeypatch, tmp_path):
    frames = _setup(monkeypatch, _dithered(8))
    shape = D.out_shape((H, W), 1.5)
    whole = D.accumulate(_job_for(frames, shape, (0, shape[0]), 1))
    for y0, y1 in S.band_rows(shape[0], 2):
        part = D.accumulate(_job_for(frames, shape, (y0, y1), 1))
        for k in ("sw", "swx", "swx2", "swsat", "swcov", "ncount"):
            assert np.allclose(part[k], whole[k][y0:y1], rtol=1e-12, atol=1e-12), (k, y0)


def _job_for(frames, shape, rows, pas):
    return {"group": "g", "cal_dir": "/x", "shape": list(shape), "ref_bg": [0.05] * 3, "sat_level": 0.99,
            "interp": "lanczos", "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False,
            "frames": frames, "rows": list(rows), "small_maps": False, "pass": pas, "drizzle": 1.5}


def test_two_pass_divides_per_colour():
    sw = np.ones((4, 5, 3))
    assert S._per_colour(sw) is sw and S._per_colour(np.ones((4, 5))).shape == (4, 5, 1)

"""Local normalization (#331, astrocore.localnorm, stack.local_normalization): each frame's sky matched to the
reference's place by place, so a gradient that moves during the night averages out of the stack."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import frames as F  # noqa: E402
from astrocore import localnorm as L  # noqa: E402
from astrocore import stack as S  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

H, W = 384, 512
CFA = [[0, 1], [3, 2]]


def _sky(dx=0.0, dy=0.0, gx=0.0, gy=0.0, level=100.0, k=1.0, seed=0, stars=True, noise=1.0):
    """A frame (Bayer mosaic, calibrated ADU) whose pixel (x, y) sees the reference's (x + dx, y + dy): a sky of
    `level` with a gradient of gx, gy (share of the level across the frame), a faint nebula and stars, all
    divided by k (a frame k times fainter than the reference)."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    x, y = xx + dx, yy + dy
    img = level * (1 + gx * (x / W - 0.5) + gy * (y / H - 0.5))
    img += 30 * np.exp(-((x - 300) ** 2 + (y - 180) ** 2) / (2 * 60 ** 2))        # the nebula: in every frame
    rng = np.random.default_rng(seed)
    if stars:
        srng = np.random.default_rng(99)
        for sx, sy in srng.uniform(10, [W - 10, H - 10], (80, 2)):
            img += 400 * np.exp(-((x - sx) ** 2 + (y - sy) ** 2) / (2 * 1.5 ** 2))
    img = img / k + rng.normal(0, noise, img.shape)
    return img.astype(np.float32)


def _map(img):
    return L.sky_map(F.superpixel(img, CFA))


def test_sky_map_leaves_out_the_stars():
    with_stars, without = _map(_sky(seed=1)), _map(_sky(seed=1, stars=False))
    assert with_stars.shape == (-(-H // 2 // L.CELL), -(-W // 2 // L.CELL), 3)
    assert float(np.nanmax(np.abs(with_stars - without))) < 2.0


def test_sky_map_marks_cells_outside_the_valid_field():
    rgb = F.superpixel(_sky(), CFA)
    valid = np.ones(rgb.shape[:2], bool)
    valid[:, : L.CELL * 2] = False
    m = L.sky_map(rgb, valid)
    assert np.isnan(m[:, :2]).all() and np.isfinite(m[:, 2:]).all()


@pytest.mark.parametrize("mode", ["plane", "quadratic", "smooth"])
def test_a_frame_with_another_gradient_takes_the_reference_sky(mode):
    ref = _sky(gx=0.10, seed=1)
    dx, dy, k = 6.0, -4.0, 2.0
    fr = _sky(dx=dx, dy=dy, gx=-0.15, gy=0.12, k=k, seed=2)
    m = [[1, 0, dx], [0, 1, dy]]                    # frame (x, y) -> reference (x + dx, y + dy)
    surf = L.correction(_map(fr), _map(ref), m, k, mode)
    assert surf is not None and surf.shape == _map(fr).shape
    rgb = L.apply(S.demosaic(fr.copy(), CFA), surf, k)
    want = S.demosaic(_sky(dx=dx, dy=dy, gx=0.10, stars=False, noise=0.0), CFA)  # the reference's sky there
    d = (rgb - want)[32:-32, 32:-32]
    patches = d[: d.shape[0] // 32 * 32, : d.shape[1] // 32 * 32].reshape(d.shape[0] // 32, 32, d.shape[1] // 32, 32, 3)
    miss = np.median(patches, axis=(1, 3))                  # each patch's typical difference (stars left out)
    assert float(np.abs(miss).max()) < 1.5, miss            # within 1.5 % of the sky everywhere, from 25 % apart
    assert L.spread(surf, 100.0) > 0.15                     # the gradients differed by about a quarter of the sky


def test_off_or_too_little_overlap_gives_no_surface():
    a = _map(_sky())
    assert L.correction(a, a, [[1, 0, 0], [0, 1, 0]], 1.0, "off") is None
    assert L.correction(a, a, [[1, 0, 5000], [0, 1, 0]], 1.0, "plane") is None


def test_off_by_default():
    assert DEFAULTS["stack"]["local_normalization"] == "off"
    assert set(L.MODES) == {"off", "plane", "quadratic", "smooth"}


def _job_frames(n=8):
    """n frames of a night whose gradient turns from one side to the other, all registered on frame 0."""
    out = []
    for i in range(n):
        g = -0.3 + 0.6 * i / (n - 1)
        out.append((_sky(gx=g, seed=10 + i, stars=False), g))
    return out


def test_the_stack_keeps_the_reference_sky_with_it_and_a_mixture_without(monkeypatch, tmp_path):
    night = _job_frames()
    imgs = [img for img, _ in night]

    def load(path, group, cal_dir, pattern=None, deband=False):
        img = imgs[int(Path(path).stem.split("_")[1])]
        return (img + 1024).astype(np.uint16), {"black": [1024], "clip": 60000, "cfa": CFA}, img.copy(), None
    monkeypatch.setattr(S, "_load_calibrated", load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: None)
    ref_map = _map(imgs[0])
    bg = [float(np.median(F.superpixel(im, CFA)[..., c])) for im in imgs for c in range(3)]
    frames = []
    for i in range(len(imgs)):
        f = {"path": f"/x/f_{i}.cr2", "m": [[1, 0, 0], [0, 1, 0]], "k": 1.0, "bg": bg[3 * i:3 * i + 3], "w": 1.0,
             "noise_norm": 1.0}
        frames.append(f)
    job = {"group": "g", "cal_dir": "/x", "shape": [H, W], "ref_bg": frames[0]["bg"], "sat_level": 0.99,
           "interp": "linear", "clip_sigma": 3.0, "min_clip_frames": 50, "pattern": None, "deband": False,
           "rows": [0, H], "small_maps": False}
    plain = S.accumulate({**job, "frames": frames, "pass": 1})
    for f, im in zip(frames, imgs, strict=True):
        f["ln"] = L.correction(_map(im), ref_map, f["m"], f["k"], "plane")
    local = S.accumulate({**job, "frames": frames, "pass": 1})
    ref = S.demosaic(_sky(gx=-0.3, seed=50, stars=False), CFA)
    inner = (slice(40, -40), slice(40, -40))

    def tilt(res):
        st = res["swx"] / res["sw"][..., None]
        lum = st[inner].mean(axis=2)
        return float(lum[:, -20:].mean() - lum[:, :20].mean())
    want = float(ref[inner].mean(axis=2)[:, -20:].mean() - ref[inner].mean(axis=2)[:, :20].mean())
    assert abs(tilt(plain)) < 3.0, "without it the turning gradients average to about none"
    assert abs(tilt(local) - want) < 2.0, (tilt(local), want)
    rows = S._frame_rows([{**frames[1], "ln_spread": 0.12}])
    assert "ln" not in rows[0] and rows[0]["ln_spread"] == 0.12


class _Rep:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(msg)


def test_report_line():
    rep = _Rep()
    fr = [{"ln": np.zeros((2, 2, 3)), "ln_spread": 0.05}, {"ln": np.zeros((2, 2, 3)), "ln_spread": 0.15}, {}]
    out = S._ln_report(fr, {"local_normalization": "smooth"}, "g", rep)
    assert out == {"mode": "smooth", "frames": 2, "of": 3, "spread_median": 0.1, "spread_max": 0.15}
    assert rep.lines == ["g: local normalization (smooth) on 2 of 3 frames; their gradients differed from the "
                         "reference's by 10.0 % of the sky (at most 15.0 %)"]
    assert S._ln_report(fr, {"local_normalization": "off"}, "g", rep) == {"mode": "off"}


def test_drizzle_samples_take_the_surface_too():
    from astrocore import drizzle as D
    img = _sky(gx=0.2, seed=4)
    ch = D.channel_index(img.shape, CFA)
    ys, xs = np.nonzero(np.ones(img.shape, bool))
    c = ch[ys, xs].astype(np.int64)
    bg, ref_bg = np.float32([100, 100, 100]), np.float32([80, 80, 80])
    plain = D._normalised(img, ys, xs, c, {"k": 1.5}, np.float32(1.5), bg, ref_bg, img.shape)
    assert np.allclose(plain, (img[ys, xs] - 100) * 1.5 + 80)
    surf = np.full(_map(img).shape, 7.0, np.float32)            # a flat surface: a plain offset of 7
    local = D._normalised(img, ys, xs, c, {"ln": surf}, np.float32(1.5), bg, ref_bg, img.shape)
    assert np.allclose(local, img[ys, xs] * 1.5 + 7, atol=1e-3)

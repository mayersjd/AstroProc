"""Lens distortion in star alignment (astrocore.lensmap): two framings through a lens with a known distortion line up
to the corners, the mapping is left alone where a similarity is enough or the stars can't tell, and a stack that uses it
is the same whole, in bands and with Bayer drizzle."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import drizzle as D  # noqa: E402
from astrocore import lensmap as L  # noqa: E402
from astrocore import stack as S  # noqa: E402
from astrocore import stars as T  # noqa: E402

H, W = 2400, 3600
K = -0.012              # radial distortion: the corners drawn 1.2 % (26 px) further in


def distort(p, k=K, shape=(H, W)):
    c = np.array([(shape[1] - 1) / 2, (shape[0] - 1) / 2])
    d = np.asarray(p, float) - c
    return c + d * (1 + k * (d ** 2).sum(axis=1, keepdims=True) / (c ** 2).sum())


def undistort(q, k=K, shape=(H, W)):
    p = np.asarray(q, float)
    for _ in range(12):
        p = p - (distort(p, k, shape) - q)
    return p


def framing(turn_deg, dx, dy, shape=(H, W)):
    """The ideal (undistorted) reference position to this framing's ideal position, about the middle."""
    a, c = math.radians(turn_deg), np.array([(shape[1] - 1) / 2, (shape[0] - 1) / 2])
    r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return lambda p: (np.asarray(p) - c) @ r.T + c + [dx, dy]


def both(n=700, turn=3.0, dx=60.0, dy=420.0, noise=0.12, k=K, seed=0, shape=(H, W)):
    """The same n stars on the reference and on a frame framed differently, each with its own measuring error."""
    rng = np.random.default_rng(seed)
    h, w = shape
    sky = rng.uniform([-0.3 * w, -0.3 * h], [1.3 * w, 1.3 * h], (n, 2))
    ref, frm = distort(sky, k, shape), distort(framing(turn, dx, dy, shape)(sky), k, shape)

    def seen(p):
        return (p[:, 0] > 5) & (p[:, 1] > 5) & (p[:, 0] < w - 6) & (p[:, 1] < h - 6)
    r = ref[seen(ref)] + rng.normal(0, noise, (int(seen(ref).sum()), 2))
    f = frm[seen(frm)] + rng.normal(0, noise, (int(seen(frm).sum()), 2))
    return f, r


def _start(f, r, tol=2.0):
    """The similarity that the star matching starts from."""
    a = {"x": f[:, 0] / 2, "y": f[:, 1] / 2, "count": len(f)}
    b = {"x": r[:, 0] / 2, "y": r[:, 1] / 2, "count": len(r)}
    res = T.match(a, b, tol_px=tol / 2, min_matches=8, scale_range=(0.97, 1.03), n_bright=60)
    assert res["ok"], res
    m = res["m"].copy()
    m[:, 2] *= 2
    return m


def _true_error(m, lens, turn=3.0, dx=60.0, dy=420.0, k=K):
    """How far the mapping puts points of the frame from where the reference shows them, over the overlap."""
    g = np.stack(np.meshgrid(np.linspace(20, W - 20, 30), np.linspace(20, H - 20, 20)), -1).reshape(-1, 2)
    q = distort(framing(turn, dx, dy)(undistort(g, k)), k)
    inside = (q[:, 0] > 0) & (q[:, 1] > 0) & (q[:, 0] < W - 1) & (q[:, 1] < H - 1)
    return np.hypot(*(L.forward(m, lens, q[inside]) - g[inside]).T)


def test_two_framings_line_up_to_the_corners():
    f, r = both()
    m = _start(f, r)
    before = _true_error(m, None)
    got = L.fit(f, r, m, (H, W), (H, W), 2.0)
    assert got["lens"] is not None and before.max() > 5                # doubled stars at the edges
    after = _true_error(got["m"], got["lens"])
    assert np.median(after) < 0.1 and after.max() < 0.5, (np.median(after), after.max())
    assert got["rms"] < 0.3 < got["rms_similarity"] and got["zone_px"] < 0.4
    assert len(got["pairs"]) > 0.9 * min(len(f), len(r)) * 0.7
    json.dumps(got["lens"])                                            # it goes into report.json


@pytest.mark.parametrize("n", [110, 60])
def test_few_stars_never_make_it_worse(n):
    f, r = both(n=n, seed=4)
    m = _start(f, r)
    got = L.fit(f, r, m, (H, W), (H, W), 2.0)
    if got["lens"] is not None:
        assert np.median(_true_error(got["m"], got["lens"])) < 0.5 * np.median(_true_error(m, None))
        assert _true_error(got["m"], got["lens"]).max() < _true_error(m, None).max()


def test_a_similarity_that_is_enough_is_left_alone():
    # a perfect lens, moved framing; and a distorting lens whose frames hardly moved
    for kw in ({"k": 0.0}, {"turn": 0.05, "dx": 6.0, "dy": -9.0}):
        f, r = both(**kw)
        got = L.fit(f, r, _start(f, r), (H, W), (H, W), 2.0)
        assert got["lens"] is None and "m" not in got and got["zone_px"] < 0.5, kw


def test_too_few_stars_keep_the_similarity_and_say_how_far_off_it_is():
    f, r = both(n=45, seed=2)
    m = framing(3.0, 60, 420)
    a = np.array([m([[0, 0]])[0], m([[1, 0]])[0], m([[0, 1]])[0]])
    fwd = np.hstack([np.column_stack([a[1] - a[0], a[2] - a[0]]), a[0][:, None]])
    got = L.fit(f, r, L._invert(fwd), (H, W), (H, W), 2.0)
    assert got["lens"] is None and got["zone_px"] > L.ZONE_WARN_PX


def test_maps_agree_with_each_other_and_with_the_model():
    f, r = both()
    got = L.fit(f, r, _start(f, r), (H, W), (H, W), 2.0)
    m, lens = got["m"], got["lens"]
    mx, my = L.maps(m, lens, W, 0, H)
    a, b = L.maps(m, lens, W, 700, 1111)
    assert np.array_equal(a, mx[700:1111]) and np.array_equal(b, my[700:1111])         # rows are exact
    p = np.random.default_rng(1).integers(0, [W, H], (500, 2))
    q = np.column_stack([mx[p[:, 1], p[:, 0]], my[p[:, 1], p[:, 0]]]).astype(float)
    assert np.abs(L.forward(m, lens, q) - p).max() < 0.002                              # there and back
    bx, by = L.back_maps(m, lens, (H, W))
    s = np.column_stack([bx[p[:, 1], p[:, 0]], by[p[:, 1], p[:, 0]]])
    assert np.abs(s - L.forward(m, lens, p.astype(float))).max() < 0.01
    # a grid twice as fine and the frame at an eighth: the same places
    fine = L.resized(lens, 2.0)
    assert np.allclose(L.offset(fine, 2 * p + 0.5), L.offset(lens, p.astype(float)), atol=1e-9)
    assert np.allclose(L.offset(L.resized(lens, 1.0, 0.125), p.astype(float)), L.offset(lens, p.astype(float)) / 8)


# --------------------------------------------------------------------------- the stack

h, w = 330, 480
KS = -0.05


def _render(p, size=1.5, flux=1.0):
    img = np.zeros((h, w), np.float32)
    for x, y in p:
        x0, y0 = int(round(x)), int(round(y))
        if not (12 <= x0 < w - 12 and 12 <= y0 < h - 12):
            continue
        yy, xx = np.mgrid[y0 - 10:y0 + 11, x0 - 10:x0 + 11]
        img[y0 - 10:y0 + 11, x0 - 10:x0 + 11] += flux * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * size ** 2))
    return img


def _night(monkeypatch, moves):
    """Frames through a strongly distorting lens: the reference, then one per move (turn in degrees, dx, dy).
    Returns the frame records and the stars' places on the reference."""
    g = np.stack(np.meshgrid(np.arange(-60, w + 60, 31.0), np.arange(-60, h + 60, 31.0)), -1).reshape(-1, 2)
    sky = g + np.random.default_rng(7).uniform(-8, 8, g.shape)
    ref = distort(sky, KS, (h, w))
    frames, data = [], {}
    for i, move in enumerate([(0.0, 0.0, 0.0), *moves]):
        pos = distort(framing(*move, (h, w))(sky), KS, (h, w))
        img = 0.1 + _render(pos) + np.random.default_rng(i).normal(0, 0.002, (h, w)).astype(np.float32)
        data[i] = img.astype(np.float32)
        fr = {"path": f"/x/f_{i}.cr2", "m": [[1, 0, 0], [0, 1, 0]], "k": 1.0, "bg": [0.1] * 3, "w": 1.0,
              "noise_norm": 0.002}
        if i:
            see = [(p > 6).all(axis=1) & (p < [w - 7, h - 7]).all(axis=1) for p in (pos, ref)]
            k = see[0] & see[1]
            sim = T.similarity_lsq(pos[k], ref[k])
            got = L.fit(pos[see[0]], ref[see[1]], sim, (h, w), (h, w), 2.0)
            fr.update(m=sim.tolist(), similarity=sim.tolist())
            if got["lens"] is not None:
                fr.update(m=got["m"].tolist(), lens=got["lens"])
        frames.append(fr)

    def load(path, group, cal_dir, pattern=None, deband=False):
        img = data[int(Path(path).stem.split("_")[1])]
        mask = np.ones((h, w), bool)
        mask[:9, :25] = False
        return (img * 1000 + 1024).astype(np.uint16), {"black": [1024], "clip": 60000, "cfa": [[0, 1], [3, 2]]}, \
            img.copy(), mask
    monkeypatch.setattr(S, "_load_calibrated", load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: np.ones((h // 8, w // 8), np.float32))
    return frames, ref


@pytest.fixture
def night(monkeypatch):
    """A reference and five frames framed about 35 px and 4 degrees away."""
    frames, ref = _night(monkeypatch, [(4.0, 35.0 + 0.3 * i, -20.0 + 0.2 * i) for i in range(1, 6)])
    assert all(f["lens"]["max_px"] > 2 for f in frames[1:])
    return frames, ref


def _job(frames, shape, rows, **kw):
    return {"group": "g", "cal_dir": "/x", "shape": list(shape), "ref_bg": [0.1] * 3, "sat_level": 0.9,
            "interp": "lanczos", "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False,
            "pass": 1, "frames": frames, "rows": list(rows), "small_maps": rows[0] == 0, "trail_mask": True, **kw}


def _widths(img, ref, s=1.0):
    """Each star's size (second moment, in sensor pixels) around where the reference shows it, away from the edges."""
    out = []
    for x, y in ref:
        if not (60 < x < w - 60 and 60 < y < h - 60):
            continue
        u, v = (x + 0.5) * s - 0.5, (y + 0.5) * s - 0.5
        r = int(9 * s)
        x0, y0 = int(round(u)), int(round(v))
        yy, xx = np.mgrid[y0 - r:y0 + r + 1, x0 - r:x0 + r + 1]
        c = np.clip(img[y0 - r:y0 + r + 1, x0 - r:x0 + r + 1] - 0.13, 0, None)
        if c.sum() > 0:
            out.append(math.sqrt((c * ((xx - u) ** 2 + (yy - v) ** 2)).sum() / c.sum() / 2) / s)
    return np.array(out)


def test_stack_with_lens_model_is_sharp_and_the_same_in_bands(night):
    frames, ref = night
    frames[2]["trails"] = [{"x0": 40.0, "y0": 60.0, "x1": 400.0, "y1": 250.0, "fwhm_px": 4.0, "reach_px": 4.0}]
    whole = S.accumulate(_job(frames, (h, w), (0, h)))
    for y0, y1 in S.band_rows(h, 3):
        part = S.accumulate(_job(frames, (h, w), (y0, y1)))
        for k in ("sw", "swx", "swx2", "swsat", "swcov", "ncount", "ntrail"):
            assert np.array_equal(part[k], whole[k][y0:y1]), (k, y0)
        if y0 == 0:
            assert np.array_equal(part["swtp"], whole["swtp"])
    # the optics' light, mapped at 1/8: as much as the frames' weights where all cover
    assert abs(float(whole["swtp"][20, 30]) - 6.0) < 0.01
    img = (whole["swx"] / np.maximum(whole["sw"], 1e-9)[..., None])[..., 1]
    plain = S.accumulate(_job([{k: v for k, v in f.items() if k != "lens"} | ({"m": f["similarity"]} if "similarity" in f
                               else {}) for f in frames], (h, w), (0, h)))
    old = (plain["swx"] / np.maximum(plain["sw"], 1e-9)[..., None])[..., 1]
    one = _widths(S.demosaic(S._load_calibrated("/x/f_0.cr2", "g", "/x")[2], [[0, 1], [3, 2]])[..., 1], ref)
    new_w, old_w = _widths(img, ref), _widths(old, ref)
    assert new_w.max() < 1.05 * one.max(), (new_w.max(), one.max())
    assert old_w.max() > 1.15 * one.max()                             # what the similarity alone gave


def test_drizzle_with_lens_model(night):
    frames, ref = night
    out = D.out_shape((h, w), 1.5)
    r = D.accumulate(_job(frames, out, (0, out[0]), drizzle=1.5))
    img = np.where(r["sw"] > 0, r["swx"] / np.maximum(r["sw"], 1e-9), 0.1)[..., 1]
    whole = r
    for y0, y1 in S.band_rows(out[0], 3):
        part = D.accumulate(_job(frames, out, (y0, y1), drizzle=1.5))
        for k in ("sw", "swx", "swcov", "ncount"):
            assert np.array_equal(part[k], whole[k][y0:y1]), (k, y0)
    assert np.median(_widths(img, ref, 1.5)) < 1.7


def _give(path):
    _, _, img, mask = S._load_calibrated(path, "g", "/x")
    return path, img.astype(np.float16), mask


def test_pattern_with_lens_model(monkeypatch):
    """The sky is drawn from each frame onto the reference and back through the lens, so its stars cancel. Frames
    framed alike keep their stars at one place on the sensor, where a mapping that didn't come back to where it
    started would leave them in the pattern."""
    class Rep:
        def progress(self, *a, **k):
            pass
    frames, _ = _night(monkeypatch, [(4.0, 35.0 + 0.1 * i, -20.0 + 0.1 * i) for i in range(10)])
    frames = frames[1:]
    assert all("lens" in f for f in frames)
    monkeypatch.setattr(S._workers, "pool", _InProcess)               # the made-up frames live in this process
    ss = {"pattern_frames": 24, "pattern_min_frames": 3, "deband_frames": False}
    inner = (slice(60, h - 60), slice(60, w - 60))

    def left_over(frames=frames):
        pat, info = S.measure_pattern(frames, "g", "/x", (h, w), [0.1] * 3, [[0, 1], [3, 2]], ss, 1, Rep(),
                                      load=lambda f: (_give, (f["path"],)))
        assert info["used"]
        return float(np.std(pat[inner]))
    good = left_over()
    # as clean as the similarity's own way there and back (what is left is the two interpolations' blur)
    plain = left_over([{k: v for k, v in f.items() if k != "lens"} | {"m": f["similarity"]} for f in frames])
    # the way back without the lens: the stars stay behind
    real = L.back_maps
    monkeypatch.setattr(L, "back_maps", lambda m, lens, shape: real(m, {**lens, "x": [0.0] * len(lens["x"]),
                                                                       "y": [0.0] * len(lens["y"])}, shape))
    bad = left_over()
    assert good < 1.1 * plain and bad > 2 * good, (good, plain, bad)


class _InProcess:
    def __init__(self, max_workers=None, threads=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future
        f = Future()
        f.set_result(fn(*args))
        return f

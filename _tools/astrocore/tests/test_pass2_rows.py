"""pass 2's outlier test in a few rows at a time (#1200) gives the same bytes as the whole-band arithmetic it
replaced: outliers, NaN pixels, masked pixels, pixels below min_clip_frames, a frame floor, and row counts that
don't divide the frame's height."""
import numpy as np
import pytest

from astrocore import stack
from astrocore.stack import WINSOR_CLAMP, _floor, _t_thresholds  # noqa: F401  (the references below use them)


# the code before #1200, as it was, for the comparison
def _old_pass2_add(s: dict, f: dict, fr: dict, wgt, job: dict, p: tuple, t_table) -> None:
    """A frame added to pass 2's sums where it isn't an outlier against the other frames.

    Leave-one-out test: with the frame's own value inside the mean and spread, a single outlier can never lie
    more than (N-1)/sqrt(N) sigma out (2.3 sigma for 7 frames), so a 3-sigma clip would never fire in small
    stacks. Half the frame's normalised noise is the least deviation that counts (a guard against a spread
    that came out ~0 by chance); with job["noise_floor"] = "frame" (cometproc) its own noise (fr["noise"]) x k
    when that is more, so noisy frames (short exposures scaled up) are not thrown out piecemeal just for
    being noisy. Done in bands to bound memory."""
    rgb, good = f["rgb"], f["good"]
    p_sw, p_swx, p_swx2, p_n = p
    floor = _floor(fr, job)
    shape = good.shape
    out = np.zeros(shape, bool)
    for r0 in range(0, shape[0], 256):
        b = slice(r0, min(shape[0], r0 + 256))
        x = rgb[b].astype(np.float64)
        gw = np.where(good[b], wgt, 0.0)[..., None]
        w_o = np.asarray(p_sw[b], np.float64)[..., None] - gw
        n_o = np.asarray(p_n[b], np.float64) - good[b]
        with np.errstate(invalid="ignore", divide="ignore"):
            m_o = (p_swx[b] - gw * x) / w_o
            v_o = (p_swx2[b] - gw * x * x) / w_o - m_o ** 2
            v_o *= (n_o / np.maximum(n_o - 1, 1))[..., None]
        # a new value around the others' mean follows Student's t with n-1 degrees of
        # freedom, scaled by sqrt(1 + 1/n): thresholds that reject as rarely as kappa sigma would
        df = np.clip(n_o - 1, 1, len(t_table) - 1).astype(np.int32)
        fac = t_table[df] * np.sqrt(1 + 1 / np.maximum(n_o, 1))
        lim = fac[..., None] * np.maximum(np.sqrt(np.clip(np.nan_to_num(v_o), 0, None)), floor)
        out[b] = (np.abs(x - m_o) > lim).any(axis=2) & (n_o >= job["min_clip_frames"] - 1)
    keep = good & ~out
    g = keep.astype(np.float32) * wgt
    s["sw"] += g
    s["swx"] += rgb * g[..., None]
    s["nrej"] += good & out


def _old_winsor_add(s: dict, f: dict, wgt, c, sc) -> None:
    """A frame's values pulled in to c +- WINSOR_CLAMP sc, added to the sums (a Winsorized pass)."""
    x = np.clip(f["rgb"], c - WINSOR_CLAMP * sc, c + WINSOR_CLAMP * sc)
    g = f["good"].astype(np.float32) * wgt
    s["sw"] += g
    gx = x * g[..., None]
    s["swx"] += gx
    s["swx2"] += gx * x


def _old_pass2_winsor(s: dict, f: dict, fr: dict, wgt, job: dict, c, sc, n, t_table) -> None:
    """Pass 2 with Winsorized sigma clipping: a value further from the Winsorized centre (in any colour) than its
    spread x the Student-t limit that stack.clip_sigma stands for (as in _pass2_add) is left out, where at least
    stack.min_clip_frames frames cover the pixel."""
    rgb, good = f["rgb"], f["good"]
    n = np.asarray(n)
    df = np.clip(n.astype(np.int32) - 1, 1, len(t_table) - 1)
    lim = (t_table[df] * np.sqrt(1 + 1 / np.maximum(n, 1)))[..., None] * np.maximum(np.asarray(sc), _floor(fr, job))
    out = (np.abs(rgb - np.asarray(c)) > lim).any(axis=2) & (np.asarray(n) >= job["min_clip_frames"])
    keep = good & ~out
    g = keep.astype(np.float32) * wgt
    s["sw"] += g
    s["swx"] += rgb * g[..., None]
    s["nrej"] += good & out


def _case(seed: int, h: int = 75, w: int = 41, frames: int = 9, sums32: bool = False):
    rng = np.random.default_rng(seed)
    stackv = rng.normal(100, 5, (frames, h, w, 3)).astype(np.float32)
    stackv[2, 10:14, 5:9] += 400                                  # a trail in one frame
    stackv[:, 30, 3] = np.nan                                     # no value anywhere
    good = rng.random((frames, h, w)) > 0.1
    good[:, 50:52, :] = False                                     # masked rows
    good[:6, 60, :] = False                                       # too few frames there
    wts = rng.uniform(0.5, 1.5, frames).astype(np.float32)
    sw = np.zeros((h, w), np.float64)
    swx = np.zeros((h, w, 3), np.float64)
    swx2 = np.zeros((h, w, 3), np.float64)
    n = np.zeros((h, w), np.float64)
    for k in range(frames):
        g = np.where(good[k], wts[k], 0.0)
        sw += g
        swx += stackv[k] * g[..., None]
        swx2 += stackv[k] * stackv[k] * g[..., None]
        n += good[k]
    dt = np.float32 if sums32 else np.float64
    p = (sw.astype(dt), swx.astype(dt), swx2.astype(dt), n.astype(dt))
    return stackv, good, wts, p


def _sums(h, w):
    return {"sw": np.zeros((h, w), np.float64), "swx": np.zeros((h, w, 3), np.float64),
            "nrej": np.zeros((h, w), np.int32)}


@pytest.mark.parametrize("seed", [0, 1, 2])
@pytest.mark.parametrize("rows", [1, 8, 32, 256, 1000])
@pytest.mark.parametrize("floor", ["norm", "frame"])
def test_the_same_bytes(seed, rows, floor):
    stackv, good, wts, p = _case(seed, sums32=seed == 2)
    h, w = good.shape[1:]
    job = {"min_clip_frames": 5, "noise_floor": floor}
    t_table = _t_thresholds(3.0)
    a, b = _sums(h, w), _sums(h, w)
    for k in range(len(stackv)):
        f = {"rgb": stackv[k], "good": good[k]}
        fr = {"noise_norm": 2.0 + k / 10, "noise": [1.0 + k, 2.0, 3.0], "k": 1.1}
        _old_pass2_add(a, f, fr, wts[k], job, p, t_table)
        stack._pass2_add(b, f, fr, wts[k], job, p, t_table, rows=rows)
    for key in a:
        assert a[key].tobytes() == b[key].tobytes(), key
    assert a["nrej"].sum() > 0, "the case has outliers"


@pytest.mark.parametrize("rows", [1, 8, 33, 1000])
def test_the_winsorized_passes_give_the_same_bytes(rows):
    stackv, good, wts, p = _case(4)
    h, w = good.shape[1:]
    rng = np.random.default_rng(9)
    c = rng.normal(100, 1, (h, w, 3)).astype(np.float32)
    sc = np.abs(rng.normal(5, 1, (h, w, 3))).astype(np.float32)
    sc[3, 4] = np.nan
    n = p[3].astype(np.float32)
    job = {"min_clip_frames": 5}
    t_table = _t_thresholds(3.0)
    a, b = ({"sw": np.zeros((h, w), np.float32), "swx": np.zeros((h, w, 3), np.float32),
             "swx2": np.zeros((h, w, 3), np.float32), "nrej": np.zeros((h, w), np.int32)} for _ in range(2))
    for k in range(len(stackv)):
        f = {"rgb": stackv[k], "good": good[k]}
        fr = {"noise_norm": 2.0}
        _old_winsor_add(a, f, wts[k], c, sc)
        stack._winsor_add(b, f, wts[k], c, sc, rows=rows)
        _old_pass2_winsor(a, f, fr, wts[k], job, c, sc, n, t_table)
        stack._pass2_winsor(b, f, fr, wts[k], job, c, sc, n, t_table, rows=rows)
    for key in a:
        assert a[key].tobytes() == b[key].tobytes(), key
    assert a["nrej"].sum() > 0

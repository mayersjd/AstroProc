"""Where the HDR merge hands over from a long exposure to a shorter one: the long run's weight must reach
zero before its response compresses, or the merged corona dips along the handover. Fast (a few seconds).

Run from the tool's folder:  python tests/merge_taper_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402

H, W, F = 256, 1024, 8          # image, and the block size of the small maps
K_FIELD, K_STRIP = 1.5, 3.6     # how steeply the long run's response compresses


def compress_k(level, onset, k):
    """A sensor's response relative to linear: 1 up to `onset`, then falling as 1 - k (level - onset)^2."""
    return 1 - k * np.maximum(level - onset, 0) ** 2


def scene() -> np.ndarray:
    """Radiance (ADU per second at ISO 100) falling steeply along x, as the corona falls from the limb:
    the long run's raw level goes from 0.95 to 0.2 across the image."""
    x = np.linspace(0, 1, W)
    return np.tile(0.95 * (0.2 / 0.95) ** x, (H, 1)) * 16000.0      # long run: 1 s, full scale 16000


def write_runs(work: Path, truth: np.ndarray) -> list[dict]:
    """A short run (0.25 s, linear) and a long run (1 s, compressing near clipping), with no noise. Each
    run has 10 frames whose brightness differs by up to 9 % either way (thin cloud), as on real data; a
    frame is scaled to the run's middle before stacking, and left out where it saturates, as _stack_run
    does. A pixel's level is the mean raw level over the frames, saturated ones included."""
    runs = []
    scales = np.linspace(0.91, 1.09, 10)
    # Most of the field compresses gently from 0.5 (the field-wide knee is then 0.6); a strip, a quarter
    # of the field, compresses from 0.42, as the brightest part of a picture can.
    rows = np.arange(H)[:, None]
    onset = np.where(rows < H // 4, 0.42, 0.5) * np.ones((1, W))
    k_ = np.where(rows < H // 4, K_STRIP, K_FIELD) * np.ones((1, W))
    for key, te in (("01", 0.25), ("02", 1.0)):
        num = np.zeros((H, W))
        cnt = np.zeros((H, W))
        lev = np.zeros((H, W))
        for s_ in scales:
            level = truth * te * s_ / 16000.0
            meas = truth * te * s_ * (compress_k(level, onset, k_) if key == "02" else 1.0)
            ok = level < 1.0
            num += np.where(ok, meas / s_, 0)
            cnt += ok
            lev += np.minimum(level, 1.0)
        stack = np.where(cnt > 0, num / np.maximum(cnt, 1), 0)
        np.save(work / f"run_{key}_stack.npy", np.repeat(stack[..., None], 3, -1).astype(np.float32))
        np.save(work / f"run_{key}_count.npy", cnt.astype(np.float32))
        np.save(work / f"run_{key}_level.npy", (lev / len(scales)).astype(np.float16))
        runs.append({"key": key, "iso": 100, "exp": te, "t_eff": te, "frames": len(scales)})
    return runs


def small_maps(work: Path, runs: list[dict]) -> tuple[dict, dict, dict]:
    def block(a):
        return a[: H // F * F, : W // F * F].reshape(H // F, F, W // F, F).mean(axis=(1, 3))
    small, small_c, small_l = {}, {}, {}
    for r in runs:
        k = r["key"]
        small[k] = block(np.load(work / f"run_{k}_stack.npy")[..., 1].astype(np.float64))
        small_c[k] = block(np.load(work / f"run_{k}_count.npy").astype(np.float64))
        small_l[k] = block(np.load(work / f"run_{k}_level.npy").astype(np.float64))
    return small, small_c, small_l


def check_handover() -> None:
    """The long run's knee, measured over the whole field, is 0.6, but a quarter of the field compresses
    from 0.42. With the taper ending at the knee, the merged radiance there dips by over 1 % where the
    long run takes over; ending it KNEE_MARGIN below the knee keeps the merge within 0.3 % of the truth."""
    truth = scene()
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        runs = write_runs(work, truth)
        small, small_c, small_l = small_maps(work, runs)
        factors = {"01": 1.0, "02": 1.0}
        gains = {k: np.zeros_like(v) for k, v in small.items()}
        lin = hdr.linearity(runs, small, small_c, small_l, factors, gains)
        knee = lin["02"]["knee"]
        err = {}
        for name, margin in (("at the knee", 0.0), ("before the knee", hdr.KNEE_MARGIN)):
            tapers, _ = hdr.tapers_from_linearity(lin, (0.5, 0.85), margin)
            rad, valid = hdr.merge(runs, work, factors, {100: 0.0}, 0.42, (H, W), taper=(0.5, 0.85),
                                   feather_px=0.0, tapers=tapers)
            ratio = rad[..., 1][valid] / truth[valid]
            err[name] = float(np.max(np.abs(ratio - 1)))
            print(f"taper {name} ({tapers['02'][0]:.2f}-{tapers['02'][1]:.2f}): merged radiance off the truth "
                  f"by up to {err[name] * 100:.2f}%")
    print(f"long run's knee measured at {knee}")
    assert knee == 0.6, knee
    assert err["at the knee"] > 0.01, err
    assert err["before the knee"] < 0.003, err


def check_no_knee() -> None:
    """A run whose response stays linear gets no taper of its own (the default applies)."""
    tapers, limits = hdr.tapers_from_linearity({"03": {"knee": None}}, (0.5, 0.85))
    assert tapers == {} and limits == {}
    tapers, limits = hdr.tapers_from_linearity({"03": {"knee": 0.35}}, (0.5, 0.85))
    assert tapers["03"] == (0.05, 0.3) and abs(limits["03"] - 0.3) < 1e-9, (tapers, limits)


def main() -> None:
    check_handover()
    check_no_knee()
    print("merge taper checks passed (2)")


if __name__ == "__main__":
    main()

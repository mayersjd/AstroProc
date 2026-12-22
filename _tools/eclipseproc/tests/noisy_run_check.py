"""A run whose stack is noisier than its photon and read noise predict, near the top of its range, is
weighted down there in the HDR merge (#556). Fast (a few seconds).

The long run's frames compress more the brighter they are, and their brightness differs by up to 9 %
either way (thin haze), so after scaling to the run's middle frame they no longer agree. Where its level
passes 0.3, 6 % of frames are left out pixel by pixel, as the clipping and saturation masks do: each
pixel averages a different subset, and the stack speckles. The speckle is measured while stacking
(hdr.SpeckleAcc, as _stack_run does). Without the noise weight that speckle comes through the merge's
hand-over band; with it, the merged corona there is no noisier than the short run alone, and where every
frame is kept the merge is unchanged.

Run from the tool's folder:  python tests/noisy_run_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402
from eclipseproc import imaging as im  # noqa: E402

H, W, FS = 256, 1024, 16000.0      # image size; full scale (ADU)
ALPHA, SIG_R = 0.42, 6.0           # ADU per electron at ISO 100; read noise (ADU)
TAPER = (0.25, 0.5)                # the long run's merge taper, as after #534
BAND = (0.35, 0.5)                 # the long run's levels where the speckle shows


def truth() -> np.ndarray:
    """Radiance falling along x as the corona falls from the limb: the long run's level 0.7 to 0.1."""
    x = np.linspace(0, 1, W)
    return np.tile(0.7 * (0.1 / 0.7) ** x, (H, 1)) * FS


def write_runs(work: Path, drop: float) -> list[dict]:
    """A short (0.5 s, linear) and a long (1 s) run of 10 frames each, with photon and read noise."""
    rng = np.random.default_rng(556)
    rad = truth()
    scales = np.linspace(0.91, 1.09, 10)
    runs = []
    for key, te in (("01", 0.5), ("02", 1.0)):
        num, cnt, lev = np.zeros((H, W)), np.zeros((H, W)), np.zeros((H, W))
        spk = hdr.SpeckleAcc((H, W))
        for s_ in scales:
            level = rad * te * s_ / FS
            comp = np.maximum(1 - 12.0 * np.maximum(level - 0.3, 0) ** 2, 0.3) if key == "02" else 1.0
            raw = rng.poisson(rad * te * s_ * comp / ALPHA) * ALPHA + rng.normal(0, SIG_R, level.shape)
            keep = np.ones(level.shape, bool)
            if key == "02":
                keep = ~((level > 0.3) & (rng.random(level.shape) < drop))
            num += np.where(keep, raw / s_, 0)
            cnt += keep
            spk.add((raw / s_).astype(np.float32), keep.astype(np.float32))
            lev += np.minimum(level, 1.0)
        stack = num / np.maximum(cnt, 1)
        np.save(work / f"run_{key}_stack.npy", np.repeat(stack[..., None], 3, -1).astype(np.float32))
        np.save(work / f"run_{key}_count.npy", cnt.astype(np.float32))
        np.save(work / f"run_{key}_level.npy", (lev / len(scales)).astype(np.float16))
        np.save(work / f"run_{key}_smallx.npy", spk.excess(ALPHA * np.maximum(stack, 0) + SIG_R ** 2, 8))
        runs.append({"key": key, "iso": 100, "exp": te, "t_eff": te, "frames": len(scales)})
    return runs


def merged_noise(drop: float, tol: float, only: str | None = None) -> tuple[float, dict]:
    """Pixel-scale noise (high-pass, relative) of the merged corona in BAND, and the merge's noise report."""
    old = hdr.NOISE_EXCESS_TOL
    hdr.NOISE_EXCESS_TOL = tol
    try:
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            runs = write_runs(work, drop)
            if only:
                runs = [r for r in runs if r["key"] == only]
            noise: dict = {}
            rad, _ = hdr.merge(runs, work, {"01": 1.0, "02": 1.0}, {100: SIG_R}, ALPHA, (H, W), taper=TAPER,
                               feather_px=0.0, tapers={"02": TAPER}, noise=noise)
    finally:
        hdr.NOISE_EXCESS_TOL = old
    lum = rad[..., 1]
    hp = lum - cv2.GaussianBlur(lum, (0, 0), 1.5)
    lvl = truth() / FS
    band = (lvl > BAND[0]) & (lvl < BAND[1])
    band[:8] = band[-8:] = False
    return float(np.std(hp[band] / lum[band])), noise


def check_noisy_run_weighted_down() -> None:
    clean, n_clean = merged_noise(0.0, hdr.NOISE_EXCESS_TOL)
    clean_off, _ = merged_noise(0.0, 1e9)
    off, _ = merged_noise(0.06, 1e9)
    on, n_on = merged_noise(0.06, hdr.NOISE_EXCESS_TOL)
    short, _ = merged_noise(0.06, hdr.NOISE_EXCESS_TOL, only="01")
    print(f"noisy run: merged corona noise in the hand-over band {clean * 100:.3f}% with agreeing frames, "
          f"{off * 100:.3f}% with the speckled long run, {on * 100:.3f}% with it weighted down "
          f"(short run alone {short * 100:.3f}%); long run's worst excess {n_on['02']['max_excess']:.1f}x")
    assert clean == clean_off, (clean, clean_off)        # nothing noisier than predicted: merge unchanged
    assert "02" in n_clean and n_clean["02"]["down_frac"] == 0.0, n_clean
    assert off > 1.4 * clean, (off, clean)               # the speckle comes through without the weight
    assert on < 1.05 * short, (on, short)                # and not with it
    assert n_on["02"]["down_frac"] > 0.0 and n_on["02"]["max_excess"] > 4.0, n_on


def moving_moon_excess(shift: float) -> float:
    """The worst block excess of a clean run (frames agree, photon and read noise only) whose Moon moves
    1.5 px between frames, its edge crossing a corona that falls steeply from it, as next to the limb."""
    old = hdr.SPECKLE_SHIFT
    hdr.SPECKLE_SHIFT = shift
    try:
        rng = np.random.default_rng(869)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
        rm = 900.0
        spk = hdr.SpeckleAcc((H, W))
        num, cnt = np.zeros((H, W)), np.zeros((H, W))
        for i in range(10):
            mx = -rm + 120 + 1.5 * i                           # the Moon's centre, off the frame to the left
            r = np.hypot(xx - mx, yy - H / 2)
            rad = 0.6 * FS * (np.maximum(r, rm) / rm) ** -8   # the inner corona's steep fall
            keep = r > rm + 4
            raw = rng.poisson(np.maximum(rad, 0) / ALPHA) * ALPHA + rng.normal(0, SIG_R, rad.shape)
            num += np.where(keep, raw, 0)
            cnt += keep
            spk.add(raw.astype(np.float32), keep.astype(np.float32))
        stack = num / np.maximum(cnt, 1)
        ex = spk.excess(ALPHA * np.maximum(stack, 0) + SIG_R ** 2, 8)
        cb = im.block_mean(cnt.astype(np.float32), 8)[: ex.shape[0], : ex.shape[1]]
        return float(ex[cb > 0].max())
    finally:
        hdr.SPECKLE_SHIFT = old


def check_moving_moon_not_flagged() -> None:
    """A clean run next to its moving Moon is not taken as speckled (#869)."""
    before = moving_moon_excess(1e9)
    after = moving_moon_excess(hdr.SPECKLE_SHIFT)
    print(f"clean run, moving Moon: worst excess {before:.1f}x counting one-sided means at the Moon's edge, "
          f"{after:.2f}x without them (tolerance {hdr.NOISE_EXCESS_TOL})")
    assert before > hdr.NOISE_EXCESS_TOL, before          # the false flag is there to remove
    assert after < hdr.NOISE_EXCESS_TOL, after


def check_weight() -> None:
    ex = np.array([0.5, 1.0, 1.5, 2.0, 4.0], np.float32)
    w = hdr.noise_weight(ex)
    assert np.allclose(w, [1, 1, 1, 1 / 1.5, 1 / 3.5]), w
    print("noisy run: weight 1 up to an excess of 1.5, then the inverse of the excess beyond it")


def main() -> None:
    check_weight()
    check_noisy_run_weighted_down()
    check_moving_moon_not_flagged()
    print("noisy run checks passed (3)")


if __name__ == "__main__":
    main()

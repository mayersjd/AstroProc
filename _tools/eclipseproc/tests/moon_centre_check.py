"""Refining each frame's Moon centre from its dark edge (#868). Fast (a few seconds).

The coarse Moon fit runs on a grid 4 to 8 times coarser than the frame, where the bright chromosphere on
one side can pull it a few pixels off-centre. The frames here are made in memory on the half-resolution
grid, with a known centre: a dark disk blurred into a corona that falls steeply, a bright chromosphere arc
on one side, a prominence, and photon-like noise. The refinement must find the centre from a coarse fit
a few pixels off, also in a faint short exposure, and must refuse frames where the edge doesn't show.

Run from the tool's folder:  python tests/moon_centre_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402
from eclipseproc import imaging as im  # noqa: E402

H, W = 1300, 1300
TRUE = (652.3, 640.7, 510.0)          # the Moon on the half-resolution grid: cx, cy, r
SUN = (646.0, 643.0, 488.0)           # the Sun sits a little off, as in a real totality: chromosphere on one side


def frame(level: float, noise: float, seed: int = 0, moon=TRUE, blur: float = 2.7) -> tuple[np.ndarray, np.ndarray]:
    """Luminance on the half-resolution grid and its unusable-pixel mask."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    rs = np.hypot(xx - SUN[0], yy - SUN[1])
    sky = level * (np.maximum(rs, SUN[2]) / SUN[2]) ** -6               # the inner corona's steep fall
    sky += 6 * level * np.exp(-0.5 * ((rs - SUN[2] - 4) / 3.0) ** 2)    # the chromosphere, a thin bright ring
    ang = np.degrees(np.arctan2(yy - SUN[1], xx - SUN[0])) % 360
    sky += 3 * level * np.exp(-0.5 * ((rs - SUN[2] - 30) / 10.0) ** 2) * (np.abs(ang - 200) < 4)  # a prominence
    sky[np.hypot(xx - moon[0], yy - moon[1]) < moon[2]] = 0.02 * level  # the dark Moon (a little earthshine)
    sky = cv2.GaussianBlur(sky, (0, 0), blur)
    lum = sky + rng.normal(0, noise, sky.shape) + rng.normal(0, 1, sky.shape) * np.sqrt(np.maximum(sky, 0) * noise / 50)
    return lum.astype(np.float32), np.zeros((H, W), bool)


def miss(ref: dict | None) -> float:
    assert ref is not None, "no refined centre"
    return float(np.hypot(ref["cx"] - TRUE[0], ref["cy"] - TRUE[1]))


def check_recovers_centre() -> None:
    lum, bad = frame(400.0, 3.0)
    for off in ((4.0, -3.0), (-6.0, 2.5), (0.0, 0.0)):
        ref = hdr.refine_moon_centre(lum, bad, TRUE[0] + off[0], TRUE[1] + off[1], TRUE[2])
        print(f"coarse fit off by {np.hypot(*off):.1f} px: refined centre {miss(ref):.2f} px from the truth "
              f"({ref['sectors']} sectors, scatter {ref['rms']:.2f} px)")
        assert miss(ref) < 0.3, ref


def check_faint_short_exposure() -> None:
    # the corona next to the Moon only a few times the noise per pixel, as in a 1/4000 s frame
    lum, bad = frame(12.0, 4.0, seed=1)
    ref = hdr.refine_moon_centre(lum, bad, TRUE[0] + 5.0, TRUE[1] - 4.0, TRUE[2])
    print(f"faint frame (corona 3x the noise next to the Moon): refined centre {miss(ref):.2f} px from the truth")
    assert miss(ref) < 0.6, ref


def check_refuses_no_edge() -> None:
    rng = np.random.default_rng(2)
    lum = rng.normal(0, 5.0, (H, W)).astype(np.float32)
    assert hdr.refine_moon_centre(lum, np.zeros((H, W), bool), *TRUE) is None
    lum, bad = frame(400.0, 3.0)
    bad[:, :] = True                                     # nothing usable
    assert hdr.refine_moon_centre(lum, bad, *TRUE) is None
    small = hdr.refine_moon_centre(lum, np.zeros((H, W), bool), TRUE[0], TRUE[1], 30.0)
    assert small is None                                 # small Moons keep their coarse fit
    print("no edge, nothing usable, or a small Moon: the coarse fit is kept")


def check_work_grid() -> None:
    """refine_on_work_grid converts to and from a work grid b times coarser, in place."""
    b = 4
    lum, bad = frame(400.0, 3.0)
    true_w = ((TRUE[0] + 0.5) / b - 0.5, (TRUE[1] + 0.5) / b - 0.5)
    moon = {"ok": True, "cx": true_w[0] + 1.2, "cy": true_w[1] - 0.8, "r": TRUE[2] / b}
    hdr.refine_on_work_grid(moon, lum, bad, b)
    err = np.hypot(moon["cx"] - true_w[0], moon["cy"] - true_w[1])
    print(f"work grid (1/{b}): coarse fit 1.4 work px off, refined {err:.3f} work px from the truth")
    assert err < 0.08 and moon["coarse"] == [true_w[0] + 1.2, true_w[1] - 0.8], moon
    assert moon["refined"]["move"] > 1.3


def check_shared_with_run() -> None:
    """Every fitted frame of a run moves by the run's median refinement, its own refined or not."""
    def mo(refined: bool, dx: float = 0.0) -> dict:
        m = {"ok": True, "cx": 100.0 + dx, "cy": 50.0, "r": 120.0}
        if refined:
            m["coarse"] = [100.0, 50.0]
            m["refined"] = {"move": abs(dx), "rms": 0.2, "sectors": 100}
        return m
    prepared = {"a": {"moon": mo(True, 1.0)}, "b": {"moon": mo(True, 1.4)}, "c": {"moon": mo(False)},
                "d": {"moon": mo(True, 0.5)}, "e": {"moon": mo(False)}, "f": {"moon": mo(False)},
                "g": {"moon": mo(False)}}
    prepared["e"]["moon"]["ok"] = False                  # no fit at all: left alone
    run_of = {"a": "01", "b": "01", "c": "01", "d": "02", "e": "02", "f": "02", "g": "02"}
    st = hdr.share_refinement(prepared, run_of)
    assert st["refined"] == 3 and st["shared"] == 1, st
    for f in "abc":                                       # run 01: all at the median move, 1.2
        assert abs(prepared[f]["moon"]["cx"] - 101.2) < 1e-9, (f, prepared[f]["moon"])
    assert prepared["a"]["moon"]["refined"]["own"] == [1.0, 0.0] and prepared["c"]["moon"]["refined"]["from_run"]
    # run 02: one of three fitted frames refined, under half: it keeps its own, the others their coarse fit
    assert prepared["d"]["moon"]["cx"] == 100.5 and prepared["f"]["moon"]["cx"] == 100.0
    assert prepared["e"]["moon"]["cx"] == 100.0 and "refined" not in prepared["e"]["moon"]
    print("a run's frames move by the run's median refinement; a run with few refined frames keeps its own")


def check_rescued_frames_refined() -> None:
    """A frame whose Moon fit came from a neighbour's position, after _prepare, is refined too, and a frame
    already refined (or refused) in _prepare isn't read again."""
    b = 4
    lum, bad = frame(400.0, 3.0)
    true_w = ((TRUE[0] + 0.5) / b - 0.5, (TRUE[1] + 0.5) / b - 0.5)
    read = []

    def arrays(path, iso, exp, cal, b_):
        read.append(path)
        wl = im.block_mean(lum, b_)
        return {"lum_sp": lum, "bad_sp": bad, "wl": wl, "wv": np.ones(wl.shape, bool)}
    old, hdr._work_arrays = hdr._work_arrays, arrays
    try:
        prepared = {"rescued": {"noise": 1.0, "moon": {"ok": True, "cx": true_w[0] + 2.0, "cy": true_w[1], "r": TRUE[2] / b}},
                    "refused": {"noise": 1.0, "moon": {"ok": True, "cx": 0.0, "cy": 0.0, "r": TRUE[2] / b, "refined": False}},
                    "nofit": {"noise": 1.0, "moon": {"ok": False}}}
        frames_in = [{"id": i, "path": i, "iso": 100, "exp": 0.001} for i in prepared]
        n = hdr.refine_rescued(prepared, frames_in, None, b)
    finally:
        hdr._work_arrays = old
    m = prepared["rescued"]["moon"]
    err = np.hypot(m["cx"] - true_w[0], m["cy"] - true_w[1])
    print(f"a frame fitted from its neighbour's position, 2 work px off: refined to {err:.3f} work px")
    assert n == 1 and read == ["rescued"] and err < 0.08, (n, read, m)
    assert "reg" in prepared["rescued"] and "reg" not in prepared["refused"]


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"moon centre checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

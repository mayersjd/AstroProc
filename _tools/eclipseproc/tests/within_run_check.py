"""Frames of a run placed by time in the HDR alignment: a within-run alignment that passes its correlation
threshold but disagrees with the mount's drift (a rotation of degrees, a shift of tens of pixels) is not
used. Fast (well under a second).

Run from the tool's folder:  python tests/within_run_check.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import align  # noqa: E402

V = np.array([0.5, -0.2])                     # the mount's drift, px/s


def place(t: float) -> np.ndarray:
    """The true map of a frame taken at time t: the drift only (no rotation)."""
    return np.array([[1, 0, -20 + V[0] * t], [0, 1, 7 + V[1] * t], [0, 0, 1.0]])


def turn(deg: float, dx: float, dy: float) -> np.ndarray:
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), dx], [math.sin(a), math.cos(a), dy], [0, 0, 1.0]])


def check_bad_within_maps() -> None:
    """Run 04 is aligned (5 frames over 30 s). Run 06, 6 frames 10 to 15 s, couldn't be aligned on the
    Moon or to another run, so it is placed by time; its frames' within-run alignments all pass the
    correlation threshold, but two of them are wrong (2.2 deg and 36 px, 0.8 deg and 16 px off). Those
    two are placed by the drift, within 0.01 px of the truth; the other four keep their alignment."""
    frames, maps, method, byid, within = [], {}, {}, {}, {}
    for i, t in enumerate(np.linspace(0, 30, 5)):
        f = {"id": f"a{i}", "run": "04", "t": float(t), "t_eff": 1.0, "reg": None}
        frames.append(f)
        maps[f["id"]], method[f["id"]] = place(t), "ecc"
    run06 = []
    for i, t in enumerate(np.arange(10.0, 16.0)):
        f = {"id": f"b{i}", "run": "06", "t": float(t), "t_eff": 8.0, "reg": None}
        frames.append(f)
        run06.append(f)
        method[f["id"]] = "unaligned"
    for f in frames:
        byid[f["id"]] = f
    ref = run06[3]
    bad = {"b0": turn(2.2, 30.0, -20.0), "b1": turn(0.8, -12.0, 10.0)}
    for f in run06:
        w = place(f["t"]) @ np.linalg.inv(place(ref["t"]))
        if f["id"] in bad:
            w = bad[f["id"]] @ w
        within[f["id"]] = (w, 0.8)
    runs = {"04": [f for f in frames if f["run"] == "04"], "06": run06}
    ctx = {"runs": runs, "run_ref": {"04": runs["04"][2], "06": ref}, "order": ["04", "06"],
           "within": within, "byid": byid}
    real_pair = align.align_pair
    align.align_pair = lambda *a, **k: {"m": np.eye(3), "cc": float("nan")}   # no refinement between runs
    try:
        align._place_the_rest(ctx, maps, method, min_cc=0.5, tol=3.0)
    finally:
        align.align_pair = real_pair
    assert sorted(ctx["within_rejected"]) == sorted(bad), ctx["within_rejected"]
    err = max(float(np.abs(maps[f["id"]] - place(f["t"])).max()) for f in run06)
    assert err < 0.01, err
    print(f"within-run: {len(bad)} wrong alignments set aside, every frame of the run within {err:.3f} px "
          f"of the truth")


def check_plausible() -> None:
    """The test itself: the drift between two frames passes; a rotation over 0.2 deg or a shift over
    tol off the drift fails."""
    interp = place
    m_ref = place(10.0)
    good = place(12.0) @ np.linalg.inv(m_ref)
    assert align._within_plausible(good, m_ref, interp, 10.0, 12.0, 3.0)
    assert not align._within_plausible(turn(0.3, 0, 0) @ good, m_ref, interp, 10.0, 12.0, 3.0)
    assert not align._within_plausible(turn(0.0, 4.0, 0) @ good, m_ref, interp, 10.0, 12.0, 3.0)
    assert align._within_plausible(turn(0.0, 2.0, 0) @ good, m_ref, interp, 10.0, 12.0, 3.0)
    print("within-run: the drift passes; 0.3 deg or 4 px off it fails, 2 px passes")


def main() -> None:
    check_plausible()
    check_bad_within_maps()
    print("within-run checks passed (2)")


if __name__ == "__main__":
    main()

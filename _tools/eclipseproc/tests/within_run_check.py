"""Frames of a run placed by time in the HDR alignment: a within-run alignment that passes its correlation
threshold but disagrees with the mount's drift (a rotation of degrees, a shift of tens of pixels) is not
used. Fast (well under a second).

Run from the tool's folder:  python tests/within_run_check.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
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


def check_drift_outside_span() -> None:
    """A run placed by time 5 s after the last aligned frame, and one 5 s before the first, are placed
    by the mount's drift carried on past the aligned frames (#468), not held at the nearest one's place.
    The aligned frames carry 0.3 px of noise; one of them is 4 px off and is left out of the fit."""
    rng = np.random.default_rng(468)
    frames, maps, method, byid = [], {}, {}, {}
    for i, t in enumerate(np.linspace(0, 30, 11)):
        f = {"id": f"a{i}", "run": "04", "t": float(t)}
        m = place(t)
        m[:2, 2] += rng.normal(0, 0.3, 2)
        if i == 9:
            m[0, 2] += 4.0
        frames.append(f)
        maps[f["id"]], method[f["id"]] = m, "ecc"
    for f in frames:
        byid[f["id"]] = f
    interp = align._drift_map([f["id"] for f in frames], byid, maps)
    for t in (-5.0, 35.0, 60.0):
        err = float(np.hypot(*(interp(t)[:2, 2] - place(t)[:2, 2])))
        assert err < 1.0, (t, err)
    inside = float(np.hypot(*(interp(15.0)[:2, 2] - maps["a5"][:2, 2])))
    assert inside < 1e-9, inside              # inside the span: still the aligned frames' own places
    one = {"a0": maps["a0"]}
    held = align._drift_map(["a0"], byid, one)(10.0)
    assert np.allclose(held, one["a0"]), held  # a single aligned frame: nothing to fit, held
    print("within-run: runs 5 s before and after the aligned frames placed by the drift, within 1 px")


def check_steady_turn() -> None:
    """A long exposure's run with little to hold on to (faint, noisy structure, its middle blank as if saturated),
    on a mount that turns the field by 0.002 deg/s: each frame gets the turn of the mount and only its shift is
    fitted (#1072), so it lies within 1.5 px everywhere and 0.02 deg of the truth. Fitted freely, some turn by
    more than that."""
    h, w, rate, t_mid = 420, 620, 0.002, 15.0
    rng = np.random.default_rng(3)
    scene = cv2.GaussianBlur(rng.normal(0, 1, (h + 80, w + 80)).astype(np.float32), (0, 0), 6)
    scene /= scene.std()
    yy, xx = np.mgrid[0:h, 0:w]
    mask = (np.hypot(xx - w / 2, yy - h / 2) > 130).astype(np.uint8)

    def true_map(t):
        a = math.radians(rate * (t - t_mid))
        c, s_ = math.cos(a), math.sin(a)
        x, y = w / 2 + 0.3 * (t - t_mid), h / 2 - 0.15 * (t - t_mid)
        return np.array([[c, -s_, x - c * w / 2 + s_ * h / 2], [s_, c, y - s_ * w / 2 - c * h / 2], [0, 0, 1]])

    def frame(i, run, t, noise):
        m = true_map(t).copy()                                     # reference -> frame
        m[:2, 2] += m[:2, :2] @ [-40, -40]                         # the scene has a 40 px border
        img = cv2.warpAffine(scene, m[:2], (w, h), flags=cv2.INTER_LINEAR)
        img = (img + rng.normal(0, noise, (h, w))).astype(np.float32) * mask
        return {"id": i, "run": run, "t": float(t), "t_eff": 8.0 if run == "06" else 1.0, "reg": (img, mask),
                "moon": {"ok": False}}

    short = [frame(f"a{k}", "04", t, 0.1) for k, t in enumerate(np.linspace(0, 30, 7))]
    long_ = [frame(f"b{k}", "06", t, 4.0) for k, t in enumerate(np.linspace(8, 20, 7))]
    byid = {f["id"]: f for f in short + long_}
    runs, ref = {"04": short, "06": long_}, {"04": short[3], "06": long_[3]}
    within = align._within_runs(runs, ref)
    turns = [align.rotation_deg(within[f["id"]][0]) - rate * (f["t"] - ref["06"]["t"]) for f in long_]
    maps = {f["id"]: true_map(f["t"]) for f in short}
    method = {f["id"]: "ecc" if f["run"] == "04" else "unaligned" for f in short + long_}
    ctx = {"runs": runs, "run_ref": ref, "order": ["04", "06"], "within": within, "byid": byid,
           "rot_track": (0.0, rate, t_mid)}
    align._place_the_rest(ctx, maps, method, min_cc=0.05, tol=3.0)
    worst_px = worst_deg = 0.0
    for f in long_:
        t = true_map(f["t"])
        worst_deg = max(worst_deg, abs(align.rotation_deg(maps[f["id"]]) - align.rotation_deg(t)))
        worst_px = max(worst_px, *(align._apart(maps[f["id"]], t, p) for p in ((0, 0), (w, 0), (0, h), (w, h))))
    print(f"within-run: a faint run turned by up to {max(abs(x) for x in turns):.3f} deg too much when fitted freely; "
          f"with the mount's turn, {worst_deg:.4f} deg and {worst_px:.2f} px at worst")
    assert max(abs(x) for x in turns) > 0.02, turns
    assert worst_deg < 0.02 and worst_px < 1.5, (worst_deg, worst_px)


def main() -> None:
    check_plausible()
    check_bad_within_maps()
    check_drift_outside_span()
    check_steady_turn()
    print("within-run checks passed (4)")


if __name__ == "__main__":
    main()

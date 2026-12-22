"""The report's check of the corona next to each run's Moon (#892): how well each stacked run agrees there with
the runs that see the same corona clear. Three stacks with known brightness are written as _stack_run writes
them. The Moon stands elsewhere in each, exposures and haze gradients differ, and one run reads low next to
its Moon by a known amount. Fast (a few seconds).

Run from the tool's folder:  python tests/moon_edge_report_check.py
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

H, W, R = 900, 900, 300.0
SUN = (450.0, 450.0)
CENTRES = {"01": (425.0, 450.0), "02": (450.0, 450.0), "03": (475.0, 450.0)}   # the Moon crosses the Sun
TE = {"01": 0.05, "02": 0.4, "03": 0.1}
MARGIN = 2.0
YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)


def write(work: Path, low: dict) -> list:
    """Stacks of a corona falling as r^-3, each with a haze gradient of its own; `low` gives a run's
    deficit at its Moon's edge, falling off over 2 px."""
    rng = np.random.default_rng(892)
    truth = 20000.0 * (np.maximum(np.hypot(XX - SUN[0], YY - SUN[1]), 0.9 * R) / R) ** -3
    runs = []
    for i, (k, (cx, cy)) in enumerate(CENTRES.items()):
        d = np.hypot(XX - cx, YY - cy) - R
        haze = 1 + 0.04 * (i - 1) * (XX - W / 2) / W + 0.03 * i
        lum = truth * TE[k] * haze * (1 - low.get(k, 0.0) * np.exp(-np.maximum(d, 0) / 2.0))
        lum = np.where(d > MARGIN, lum + rng.normal(0, 3.0, lum.shape), 0)
        np.save(work / f"run_{k}_stack.npy", np.repeat(lum[..., None], 3, -1).astype(np.float32))
        np.save(work / f"run_{k}_count.npy", np.where(d > MARGIN, 10.0, 0.0).astype(np.float32))
        np.save(work / f"run_{k}_level.npy", np.clip(lum / 14000.0, 0, 1).astype(np.float16))
        runs.append({"key": k, "t_eff": TE[k]})
    return runs


def check(low: dict) -> dict:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        runs = write(work, low)
        out = hdr.moon_edge_check(runs, work, dict.fromkeys(TE, 1.0), {k: [np.array(c)] for k, c in CENTRES.items()}, R)
    assert out is not None
    return out


def check_clean() -> None:
    out = check({})
    print("clean runs: " + hdr.edge_check_message(out))
    assert abs(out["worst"]["percent"]) < 0.5, out


def check_low_run_found() -> None:
    out = check({"03": 0.40})
    print("run 03 low next to its Moon: " + hdr.edge_check_message(out))
    lo, hi = out["worst"]["distance_px"]
    d = np.linspace(lo, hi, 200)
    want = -40.0 * float(np.mean(np.exp(-d / 2.0)))
    got = out["worst"]["percent"]
    print(f"run 03 from {lo} to {hi} px: {got:+.1f}% (true {want:+.1f}%)")
    assert out["worst"]["run"] == "03" and abs(got - want) < 1.0, out
    assert all(abs(q) < 0.6 for k in ("01",) for q in out["by_run"][k]["percent"] if q is not None), out
    assert ", low, " in hdr.edge_check_message(out)


def check_nothing_to_compare() -> None:
    with tempfile.TemporaryDirectory() as td:
        runs = write(Path(td), {})
        assert hdr.moon_edge_check(runs[:1], Path(td), dict.fromkeys(TE, 1.0), {"01": [np.array(CENTRES["01"])]}, R) is None
        same = {k: [np.array(SUN)] for k in CENTRES}         # the Moon in one place: no run sees another's rim clear
        assert hdr.moon_edge_check(runs, Path(td), dict.fromkeys(TE, 1.0), same, R) is None
    print("one run, or a Moon that didn't move: no check")


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"moon edge report checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

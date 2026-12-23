"""The HDR exposure factors on small synthetic run maps with known shutter errors. Fast.

Run from the tool's folder:  python tests/exposure_factors_check.py
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402  (finds astrocore)
from astrocore import health  # noqa: E402


def make_runs(true_k: list[float], seed: int = 0):
    """Block-mean maps of a corona falling over five decades, seen by an exposure ladder in steps of 4 x."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:200, 0:300]
    lum = 10.0 ** (5.0 * (1 - np.hypot(xx - 150, yy - 100) / 180.0))       # 1e5 at the centre
    runs, small, small_c, small_l = [], {}, {}, {}
    sat = 6e3                                                                # full scale
    for i, k_true in enumerate(true_k):
        key = f"{i + 1:02d}"
        t = 4.0 ** i / 4000.0
        sig = lum * t * 1000.0 * k_true
        level = sig / sat
        s = sig * (1 + rng.normal(0, 0.003, sig.shape))
        c = np.where(level < 0.95, 10.0, 0.0)                               # saturated frames drop out
        runs.append({"key": key, "t_eff": t})
        small[key], small_c[key], small_l[key] = s.astype(np.float32), c.astype(np.float32), np.minimum(level, 1).astype(np.float32)
    return runs, small, small_c, small_l


def check_shutter_errors() -> None:
    """Shutter errors up to 12 %, no other problem: recovered within 1 %."""
    true_k = [1.0, 1.06, 0.95, 1.0, 1.12, 0.92, 1.04]
    runs, s, c, l_ = make_runs(true_k)
    ef = hdr.exposure_factors(runs, s, c, "04", l_)
    err = max(abs(ef["factor"][r["key"]] / true_k[i] * true_k[3] - 1) for i, r in enumerate(runs))
    print(f"shutter errors: largest factor error {err * 100:.2f} %")
    assert err < 0.01, ef["factor"]
    assert not ef["warnings"], ef["warnings"]


def check_one_bad_pair() -> None:
    """One pair's measured ratio is 20 % off (a local artefact in its overlap): a chain of neighbours
    carries that to every run beyond it; the joint solution keeps the others within 6 %, and the
    pair is reported."""
    runs, s, c, l_ = make_runs([1.0] * 7)
    t_bad = (runs[3]["t_eff"], runs[4]["t_eff"])
    plain = hdr._pair_ratio

    def bad(sa, sb, ca, cb, la, lb, ta, tb, max_level):
        r, n, how = plain(sa, sb, ca, cb, la, lb, ta, tb, max_level)
        return (r * 1.2 if (ta, tb) == t_bad else r), n, how
    hdr._pair_ratio = bad
    try:
        chain = hdr.exposure_factors(runs, s, c, "02", l_, reach=1)
        joint = hdr.exposure_factors(runs, s, c, "02", l_)
    finally:
        hdr._pair_ratio = plain

    def worst(ef):
        return max(abs(ef["factor"][r["key"]] - 1) for r in runs)
    print(f"one bad pair: largest factor error {worst(chain) * 100:.1f} % chained, "
          f"{worst(joint) * 100:.1f} % joint; warnings: {joint['warnings']}")
    assert worst(chain) > 0.15, chain["factor"]
    assert worst(joint) < 0.06, joint["factor"]
    assert any("04 and 05" in w for w in joint["warnings"]), joint["warnings"]


def check_cloud_in_the_health_report() -> None:
    """A run seen through thin cloud, 30 % dimmer than the others: the session health report names that run and
    its dimming (#1075), not the clear ones."""
    runs, s, c, l_ = make_runs([1.0, 1.0, 1.0, 0.7, 1.0, 1.0, 1.0])
    ef = hdr.exposure_factors(runs, s, c, "02", l_)
    t0 = dt.datetime(2024, 4, 8, 13, 40)
    rows = [{"path": f"f{i}_{j}.CR2", "cls": "totality", "iso": "100", "exposure_s": str(r["t_eff"]),
             "timestamp": (t0 + dt.timedelta(seconds=20 * i + 3 * j)).isoformat(), "t_rel_s": str(20 * i + 3 * j)}
            for i, r in enumerate(runs) for j in range(4)]
    with tempfile.TemporaryDirectory() as td:
        with open(Path(td) / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        found = health.eclipse_report(Path(td), "eclipseproc", "test",
                                      hdr.corona_runs(Path(td), {"exposure_factors": ef}))["findings"]
    print("health:", [f["message"] for f in found])
    assert len(found) == 1 and "30%" in found[0]["message"], found
    assert found[0]["start"] == "13:41:00" and found[0]["end"] == "13:41:09", found


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"exposure factor checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

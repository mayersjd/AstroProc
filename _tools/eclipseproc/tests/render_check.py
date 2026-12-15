"""Checks of the HDR corona's rendering helpers on small synthetic images with known answers.

Each check_* function is one check; main() runs them all. Fast (a few seconds).

Run from the tool's folder:  python tests/render_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import render  # noqa: E402


def check_dynamic_range() -> None:
    """Brightest over faintest corona above the noise; noise around zero doesn't count."""
    rng = np.random.default_rng(1)
    h, w = 400, 600
    lum = np.zeros((h, w), np.float32)
    lum[:, :200] = 1000.0                       # bright inner corona
    lum[:, 200:500] = 2.0                       # faint outer corona, 40 sigma per pixel
    lum += rng.normal(0, 0.05, (h, w)).astype(np.float32)   # the band beyond 500 is noise around 0
    valid = np.ones((h, w), bool)
    dyn = render.dynamic_range(lum, valid)
    print(f"dynamic range {dyn:.1f} (true 500); old formula "
          f"{np.percentile(lum, 99.9) / max(np.percentile(lum, 1), 1e-12):.3g}")
    assert abs(dyn / 500.0 - 1) < 0.02, dyn
    assert render.dynamic_range(lum, np.zeros_like(valid)) == 0.0
    noise_only = rng.normal(0, 0.05, (h, w)).astype(np.float32)
    assert render.dynamic_range(noise_only, valid) == 0.0     # nothing above the noise


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"render checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

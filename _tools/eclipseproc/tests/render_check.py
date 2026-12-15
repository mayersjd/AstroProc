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


def check_enhanced_limb() -> None:
    """A smooth corona with no structure: the enhanced look has no bright ring along the black disk."""
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    rng = np.random.default_rng(2)
    h, w, c, rm = 900, 900, (450.0, 450.0), 200.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    # steep power-law falloff; data reaches a little inside the disk, as near the contacts
    lum = 1000 * (np.maximum(r, 0.96 * rm) / rm) ** -4.0 * (1 + rng.normal(0, 0.002, (h, w)))
    rgb = np.repeat(lum[..., None], 3, -1).astype(np.float32)
    y = render.look_enhanced(rgb, r > 0.96 * rm, c, rm, hs).mean(axis=-1)

    def ring(a, b):
        return float(y[(r >= rm + a) & (r < rm + b)].mean())
    near, beyond = ring(0, 4), ring(10, 40)
    print(f"enhanced look of a smooth corona: {near:.3f} within 4 px of the disk, {beyond:.3f} at 10-40 px")
    assert abs(near - beyond) < 0.05, (near, beyond)


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"render checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""The stack's reference frame (astrocore.stack._reference_frame): sharp, and framed like the rest of the group."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import stack as S  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

H, W = 1000, 1500                 # full resolution
SS = DEFAULTS["stack"]
SKY = np.random.default_rng(5).uniform([-W, -H], [2 * W, 2 * H], (2500, 2))
FLUX = np.random.default_rng(6).pareto(1.2, len(SKY)) + 1


def frame(name, dx=0.0, dy=0.0, turn=0.0, scale=1.0, fwhm=4.0, seed=0, stars=150):
    """What measure() gives for a frame that sees the sky moved, turned (degrees) and scaled about the middle."""
    a, c = math.radians(turn), np.array([W / 2, H / 2])
    p = scale * (SKY - c) @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]]) + c + [dx, dy]
    p += np.random.default_rng(seed).normal(0, 0.1, p.shape)
    k = np.flatnonzero((p > 6).all(axis=1) & (p < [W - 6, H - 6]).all(axis=1))
    k = k[np.argsort(-FLUX[k])][:stars]
    st = {"x": (p[k, 0] - 0.5) / 2, "y": (p[k, 1] - 0.5) / 2, "flux": FLUX[k], "aflux": FLUX[k],
          "sat": np.zeros(len(k), bool), "count": len(k)}
    return {"path": f"/n/{name}.cr2", "stars": st, "fwhm": fwhm, "elong": 1.1, "shape": [H, W], "bg": [1.0] * 3,
            "noise": [1.0] * 3, "ok": True}


def name(m):
    return Path(m["path"]).stem


def test_a_steady_night_keeps_the_sharpest():
    ok = [frame(f"f{i}", dx=1.5 * i, dy=-0.8 * i, fwhm=4.0 + 0.1 * abs(i - 12), seed=i) for i in range(16)]
    ref, why = S._reference_frame(ok, SS)
    assert name(ref) == "f12" and why["sharpest"] == ref["path"] and why["coverage"] > 0.97


def test_the_sharpest_framed_elsewhere_is_not_the_reference():
    # three sharp frames, then the target was re-framed by 15 % of the height
    ok = [frame(f"early{i}", fwhm=3.5, seed=i) for i in range(3)]
    ok += [frame(f"late{i}", dy=-0.15 * H, dx=2.0 * i, fwhm=4.0 + 0.05 * i, seed=10 + i) for i in range(20)]
    ref, why = S._reference_frame(ok, SS)
    assert name(ref) == "late0", why
    assert why["coverage"] > 0.95 and why["sharpest_coverage"] < 0.90

    class Rep:
        said = []

        def info(self, t):
            self.said.append(t)
    S._report_reference("g", ref, why, Rep())
    assert "late0" in Rep.said[0] and "early" in Rep.said[0]


def _registered(ok):
    left = {}
    ref, _ = S._reference_frame(ok, SS)
    return S._register_group(left, ok, ref, (H, W), SS, None), left


def test_refocusing_loses_no_frame():
    # out of focus, with the image 3 % smaller, then refocused for the last frame
    ok = [frame(f"soft{i}", dx=0.7 * i, scale=0.968, fwhm=12.0, seed=i) for i in range(20)]
    ok += [frame("sharp", fwhm=4.3, seed=50)]
    frames, left = _registered(ok)
    assert len(frames) == 21 and not left


def test_half_the_night_elsewhere():
    """The sharpest frame shares no stars with most of the group: the larger part of the night is stacked."""
    ok = [frame(f"a{i}", dx=1.3 * W, seed=i, fwhm=3.0) for i in range(4)]
    ok += [frame(f"b{i}", dx=1.0 * i, seed=20 + i, fwhm=4.0 + 0.1 * i) for i in range(12)]
    ref, _ = S._reference_frame(ok, SS)
    assert name(ref) == "b0"
    frames, left = _registered(ok)
    assert len(frames) == 12 and len(left) == 4


def test_two_frames_or_unmatched_ones_fall_back_to_the_sharpest():
    two = [frame("a", fwhm=5.0), frame("b", fwhm=4.0, seed=1)]
    assert name(S._reference_frame(two, SS)[0]) == "b"
    apart = [frame(f"x{i}", dx=(i - 1) * 1.5 * W, fwhm=4.0 + i, seed=i) for i in range(3)]
    ref, why = S._reference_frame(apart, SS)
    assert name(ref) == "x0" and why["coverage"] is None


@pytest.mark.parametrize("n,warned", [(1, False), (4, True)])
def test_a_warning_names_the_commonest_reason(n, warned):
    class Rep:
        got = None

        def warning(self, text, items=None):
            self.got = text, items
    rep = Rep()
    left = {f"/n/f{i}.cr2": f"not aligned: scale 0.9{i} outside (0.95, 1.05)" for i in range(n)}
    S._warn_left_out("g", left, 30, rep)
    assert bool(rep.got) == warned
    if warned:
        assert "4 of 30 frames" in rep.got[0] and "4 of them" in rep.got[0] and len(rep.got[1]) == 4
        assert rep.got[1][0].startswith("f0.cr2: ")

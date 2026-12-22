"""The corona next to the black Moon where only one run's Moon rim has data. Seeing and the optics blur each
frame's dark Moon into the corona, so the corona reads low just past its Moon's edge. Where another run sees
that corona clear, the rim weight lets the merge take it from there (moon_rim_check); where none does, the
merge has only the blurred rim, and a dark ring hugs the black Moon (issue #558). The blur is fitted where the
two runs overlap and each frame is corrected for it. Fast (about 30 seconds).

The frames are made in memory and fed to the real code (hdr.fit_moon_edge, hdr._stack_run, hdr.merge), with
hdr.load_calibrated replaced by a function that returns them.

Run from the tool's folder:  python tests/moon_edge_check.py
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

H, W = 240, 400                 # a strip of the frame across the Moon's edge
RM = 1000.0                     # the Moon's radius (px)
SIGMA = 3.0                     # the blur's core (px)
WING, WING_PX = 0.08, 6.0       # and its wings: a fraction of the light spread out exponentially
EDGE = 2.0                      # the dark edge reaches this far past the fitted radius
CFA = [[0, 1], [3, 2]]          # RGGB
BLACK, WHITE = 2048.0, 16383.0
MARGIN = 4.0                    # hdr.moon_margin_px's default
RUNS = {"01": (1 / 4, 40.0), "02": (1.0, 130.0)}   # key: (exposure s, x of the Moon's edge in the frame)
FRAMES = 4

YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
TRUTH = 3000.0 * (np.maximum(np.hypot(XX - (RUNS["01"][1] - RM), YY - H / 2), 0.97 * RM) / RM) ** -3


def blur(a: np.ndarray) -> np.ndarray:
    """The blur: a Gaussian core plus exponential (Laplace) wings in each direction."""
    core = cv2.GaussianBlur(a, (0, 0), SIGMA, borderType=cv2.BORDER_REFLECT)
    k = np.exp(-np.abs(np.arange(-40, 41)) / WING_PX)
    k /= k.sum()
    wing = cv2.sepFilter2D(a, -1, k, k, borderType=cv2.BORDER_REFLECT)
    return (1 - WING) * core + WING * wing


def moon_of(edge_x: float, i: int) -> tuple:
    return (edge_x - RM + 0.5 * i, H / 2, RM)


def frame(te: float, edge_x: float, i: int) -> np.ndarray:
    mx, my, _ = moon_of(edge_x, i)
    sky = np.where(np.hypot(XX - mx, YY - my) < RM + EDGE, 0.0, TRUTH)
    return BLACK + blur(sky) * te


def fake_load(path, iso, exp, cal, split=False, level=False):
    key, i = path.split(":")
    te, edge_x = RUNS[key]
    raw = frame(te, edge_x, int(i)).astype(np.float32)
    meta = {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": (H, W)}
    sat = im.saturation_mosaic(raw, meta)
    return raw - BLACK, (sat, np.zeros_like(sat)), meta, im.raw_level(raw, meta)


def jobs(work: Path) -> list:
    out = []
    for key, (te, edge_x) in RUNS.items():
        items = [{"path": f"{key}:{i}", "iso": 100, "exp": te, "m": [[1, 0, 0], [0, 1, 0]],
                  "moon": moon_of(edge_x, i)} for i in range(FRAMES)]
        out.append((key, items, None, True, (H, W), 3.0, MARGIN, str(work), 8, (0.5, 0.85), (0.42, 8.0), 0.012))
    return out


def merged(work: Path, edge: dict | None) -> np.ndarray:
    for j in jobs(work):
        hdr._stack_run((*j, edge) if edge else j)
    runs = [{"key": k, "iso": 100, "t_eff": te} for k, (te, _) in RUNS.items()]
    rad, _ = hdr.merge(runs, work, {k: 1.0 for k in RUNS}, {100: 8.0}, 0.42, (H, W), feather_px=48.0)
    return im.luminance(rad)


def ring(lum: np.ndarray) -> float:
    """The worst error (%) against the corona blurred alone (the blur of the corona itself is not the
    Moon's doing), column by column, in the 10 px past the short run's margin, where no other run has data."""
    ref = blur(TRUTH)
    rows = slice(H // 2 - 30, H // 2 + 30)
    x0 = int(RUNS["01"][1] + MARGIN + 1)
    ratio = np.median(lum[rows, x0:x0 + 10] / ref[rows, x0:x0 + 10], axis=0)
    return float(np.max(np.abs(1 - ratio)) * 100)


def check_spread() -> None:
    """The edge spread: half the light lost at the (shifted) edge, none far out, nearly all deep inside."""
    p = {"sigma_px": 2.0, "shift_px": 1.0, "wing": 0.1, "wing_px": 5.0}
    assert abs(float(hdr.moon_edge_spread(1.0, p)) - 0.5) < 1e-9
    assert float(hdr.moon_edge_spread(60.0, p)) < 1e-4
    assert float(hdr.moon_edge_spread(-40.0, p)) > 0.999
    f = hdr.moon_edge_factor((50, 50), (-975.0, 25.0, 1000.0), p)
    assert f[25, 49] > 0.999 and f[25, 0] == hdr.MOON_EDGE_FLOOR
    print("edge spread: half at the edge, none far out")


def check_fit_and_ring() -> None:
    hdr.load_calibrated = fake_load
    with tempfile.TemporaryDirectory() as td:
        edge = hdr.fit_moon_edge(jobs(Path(td)), MARGIN)
    assert edge is not None and not edge.get("rejected"), edge
    print("fitted blur: " + ", ".join(f"{k} {v:.3g}" for k, v in edge.items() if k != "runs"))
    # the fitted spread matches the true one past the margin
    d = np.arange(MARGIN, 30.0, 0.5)
    true_loss = hdr.moon_edge_spread(d, {"sigma_px": SIGMA, "shift_px": EDGE, "wing": WING, "wing_px": WING_PX})
    err = np.max(np.abs(hdr.moon_edge_spread(d, edge) - true_loss))
    print(f"fitted loss past the margin within {err * 100:.2f}% of the true one")
    assert err < 0.02, err
    with tempfile.TemporaryDirectory() as td:
        old = ring(merged(Path(td), None))
    with tempfile.TemporaryDirectory() as td:
        new = ring(merged(Path(td), edge))
    print(f"the corona just past the black Moon, where only one run's rim has data: off by up to {old:.1f}% "
          f"uncorrected, {new:.1f}% corrected")
    assert old > 8.0, old
    assert new < 2.5, new


# Three runs whose Moon edges differ, as a real set's do: key: (exposure s, x of the Moon's edge, blur core
# px, how far the dark edge reaches past the fitted one). "b" is faint: about 15 ADU of corona under 8 ADU of
# read noise a pixel, and a black level off by 0.7 ADU. "c" only serves as a clear view of the others' rims.
DIFFER = {"a": (1.0, 40.0, 3.0, 0.8), "b": (1 / 180, 110.0, 5.0, 4.0), "c": (0.5, -30.0, 4.0, 1.0)}


def differing_load(path, iso, exp, cal, split=False, level=False):
    key, i = path.split(":")
    te, edge_x, sigma, past = DIFFER[key]
    mx, my, _ = moon_of(edge_x, int(i))
    sky = np.where(np.hypot(XX - mx, YY - my) < RM + past, 0.0, TRUTH)
    rng = np.random.default_rng([868, int(i), ord(key)])
    raw = BLACK + cv2.GaussianBlur(sky, (0, 0), sigma, borderType=cv2.BORDER_REFLECT) * te
    raw = (raw + 0.7 + rng.normal(0, 8.0, raw.shape)).astype(np.float32)
    meta = {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": (H, W)}
    sat = im.saturation_mosaic(raw, meta)
    return raw - BLACK, (sat, np.zeros_like(sat)), meta, im.raw_level(raw, meta)


def check_runs_differ() -> None:
    """Each run gets its own blur (#868): one for all corrects one run too little and another too much."""
    hdr.load_calibrated = differing_load
    js = [(key, [{"path": f"{key}:{i}", "iso": 100, "exp": te, "m": [[1, 0, 0], [0, 1, 0]],
                  "moon": moon_of(edge_x, i)} for i in range(FRAMES)], None, True, (H, W))
          for key, (te, edge_x, _, _) in DIFFER.items()]
    edge = hdr.fit_moon_edge(js, MARGIN)
    assert edge is not None and set(edge["runs"]) == {"a", "b"}, edge
    d = np.arange(MARGIN, 30.0, 0.5)
    worst = {"shared": 0.0, "own": 0.0}
    for key, own in edge["runs"].items():
        _, _, sigma, past = DIFFER[key]
        true = hdr.moon_edge_spread(d, {"sigma_px": sigma, "shift_px": past, "wing": 0.0, "wing_px": 1.0})
        off = {n: float(np.max(np.abs(hdr.moon_edge_spread(d, q) - true))) for n, q in (("shared", edge), ("own", own))}
        print(f"run {key}: blur {own['sigma_px']:.1f} px, shift {own['shift_px']:.1f} (true {sigma:.1f}, {past:.1f}); "
              f"the loss past the margin is off by up to {off['shared'] * 100:.1f}% with the shared blur, "
              f"{off['own'] * 100:.1f}% with its own")
        worst = {n: max(worst[n], off[n]) for n in worst}
    assert worst["shared"] > 0.08, worst            # one blur for all is wrong for some run
    assert worst["own"] < 0.05, worst
    text = hdr.moon_edge_message(edge)
    assert "by run: a " in text and "the others use the shared blur" in text, text


def check_saturated_at_the_edge() -> None:
    """A long exposure is saturated next to its Moon, so only its blur's tail is seen. Fitted freely, a wide
    core with the edge far inside passes for it; held loosely to the other runs' blur, the fit follows the
    data where there is some and stays sensible closer in."""
    far, true = 40.0, {"sigma_px": 4.5, "shift_px": 2.5, "wing": 0.0, "wing_px": 1.0}
    x = (np.arange(160) + 0.5) * hdr.MOON_EDGE_BIN
    rng = np.random.default_rng(8)
    units = [np.where(x < 9.0, np.nan, (1 - hdr.moon_edge_spread(x, true)) * (1 + 0.002 * np.sin(x / 9 + i))
                      + rng.normal(0, 0.004, x.size)) for i in range(12)]
    units = [u - 0.015 * np.exp(-((x - 16) / 8) ** 2) for u in units]       # a trace of haze, as on real frames
    free = hdr._fit_edge_profile(units, RM, far, MARGIN, (0.0, 1.0))
    held = hdr._fit_edge_profile(units, RM, far, MARGIN, (0.0, 1.0), (5.0, 3.0))
    d = np.arange(MARGIN, 30.0, 0.5)
    off = {n: float(np.max(np.abs(hdr.moon_edge_spread(d, q) - hdr.moon_edge_spread(d, true))))
           for n, q in (("free", free), ("held", held))}
    print(f"no data within 9 px: fitted freely, blur {free['sigma_px']:.1f} px, shift {free['shift_px']:.1f}, loss off by "
          f"up to {off['free'] * 100:.0f}%; held to the others', {held['sigma_px']:.1f} px, {held['shift_px']:.1f}, "
          f"{off['held'] * 100:.0f}%")
    assert off["free"] > 0.1 and off["held"] < 0.05, off


def check_no_overlap() -> None:
    """With one run there is nothing to fit against: no correction."""
    hdr.load_calibrated = fake_load
    with tempfile.TemporaryDirectory() as td:
        assert hdr.fit_moon_edge(jobs(Path(td))[:1], MARGIN) is None
    print("one run: no fit")


def check_message() -> None:
    """The log line gives the wings' share to one decimal place, and leaves the wings out when they carry
    under half a percent of the light."""
    base = {"sigma_px": 5.4, "wing_px": 20.4, "loss_at_margin": 0.34}
    faint = hdr.moon_edge_message({**base, "wing": 0.0039})
    assert "wings" not in faint and "5.4 px;" in faint, faint
    some = hdr.moon_edge_message({**base, "wing": 0.08})
    assert "8.0% of the light in wings reaching about 20 px" in some, some
    print("log line: wings under 0.5 % left out, otherwise one decimal")


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"moon edge checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

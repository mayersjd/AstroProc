"""Moon limb fits in the HDR stage that find something other than the limb: a short arc of chromosphere
fitted with a free radius, and frames of a run placed far off the run's drift. Fast (a few seconds).

Run from the tool's folder:  python tests/moon_radius_check.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import align, hdr  # noqa: E402

R, C = 100.0, (260.0, 200.0)


def contact_frame(seed: int, half_arc: float) -> np.ndarray:
    """A very short exposure at a contact, on the work grid: a dark sky, and only a thin arc of
    chromosphere (2 * half_arc degrees) just outside the Moon's limb (radius R, centre C), with a
    prominence near one end."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:400, :520]
    r = np.hypot(xx - C[0], yy - C[1])
    th = np.degrees(np.arctan2(yy - C[1], xx - C[0]))
    img = np.full(r.shape, 2.0, np.float32)
    ring = (r > R) & (r < R + 6) & (np.abs(th) < half_arc)
    img[ring] += 400 * np.exp(-(r[ring] - R) / 2.5)
    a = math.radians(0.6 * half_arc)
    img[np.hypot(xx - (C[0] + (R + 8) * math.cos(a)), yy - (C[1] + (R + 8) * math.sin(a))) < 7] += 300
    img += rng.normal(0, 1.0, img.shape).astype(np.float32)
    return np.maximum(img, 0.1)


def check_short_arcs() -> None:
    """Arcs of 70 to 100 degrees: a free circle fit is accepted with radii several percent off (as the
    old check allowed: anything within 15 % of the expected size). With the set's radius known, every
    accepted fit has that radius within 1 %, and its centre is within 1.5 px across the arc."""
    free, held = [], []
    for seed in range(6):
        for half in (50, 40, 35):
            f = contact_frame(seed, half)
            valid = np.ones(f.shape, bool)
            guess = [(C[0] - 5, C[1] - 2, R)]
            m0 = hdr.fit_moon_checked(f, valid, R, guesses=guess)
            m1 = hdr.fit_moon_checked(f, valid, R, guesses=guess, r_known=R)
            assert m0["ok"] and m1["ok"], (m0.get("reason"), m1.get("reason"))
            free.append((abs(m0["r"] - R) / R, abs(m0["cx"] - C[0])))
            held.append((abs(m1["r"] - R) / R, abs(m1["cx"] - C[0])))
    free, held = np.array(free), np.array(held)
    print(f"short arcs: free fits off by up to {free[:, 0].max():.1%} in radius and {free[:, 1].max():.1f} px "
          f"across the arc; with the known radius {held[:, 0].max():.1%} and {held[:, 1].max():.1f} px")
    assert free[:, 0].max() > hdr.MOON_RADIUS_TOL            # the problem is real
    assert held[:, 0].max() <= hdr.MOON_RADIUS_TOL
    assert held[:, 1].max() < 1.5 and held[:, 1].max() < 0.25 * free[:, 1].max()


def check_odd_radii() -> None:
    """The set's radius is the median of the good fits; fits more than 1 % off it are picked out."""
    radii = {f"f{i}": 255.0 + 0.3 * (i % 3) for i in range(20)}
    radii.update({"a": 217.5, "b": 233.0, "c": 251.5, "d": 257.0})
    r0, odd = hdr.odd_radius_fits(radii)
    assert abs(r0 - 255.3) < 0.3 and sorted(odd) == ["a", "b", "c"], (r0, odd)
    assert hdr.odd_radius_fits({}) == (None, [])
    print(f"odd radii: set radius {r0:.1f} px, rejected {sorted(odd)}")


def check_run_outliers() -> None:
    """A run of ten frames drifting 0.3 px/s, placed by their Moon fits with 0.3 px of noise, three of
    them off by 8, 15 and 30 px (fits that found something else): those three are placed from the
    others' drift, within 0.5 px of the truth; the rest keep their own placements."""
    rng = np.random.default_rng(5)
    ts = np.arange(10, dtype=float) * 1.5
    truth = np.stack([-12 + 0.3 * ts, 7 - 0.1 * ts], -1)
    pos = truth + rng.normal(0, 0.3, truth.shape)
    bad = {2: (8.0, 0.0), 5: (-10.0, 11.0), 7: (21.0, -21.0)}
    for i, d in bad.items():
        pos[i] += d
    frames, maps, method, byid = [], {}, {}, {}
    for i, (t, p) in enumerate(zip(ts, pos, strict=True)):
        f = {"id": f"f{i}", "run": "02", "t": float(t)}
        frames.append(f)
        byid[f["id"]] = f
        maps[f["id"]] = np.array([[1, 0, p[0]], [0, 1, p[1]], [0, 0, 1.0]])
        method[f["id"]] = "moon"
    before = dict(maps)
    out = align._run_outliers(frames, maps, method, byid, tol=3.0)
    assert sorted(out.get("02", [])) == sorted(f"f{i}" for i in bad), out
    err = max(float(np.hypot(maps[f"f{i}"][0, 2] - truth[i, 0], maps[f"f{i}"][1, 2] - truth[i, 1])) for i in bad)
    assert err < 0.5, err
    assert all(method[f"f{i}"] == "moon+run" for i in bad)
    assert all(maps[f"f{i}"] is before[f"f{i}"] for i in range(10) if i not in bad)
    worst = align._run_spread(frames, maps, method, byid, stat=np.max)["02"]
    print(f"run outliers: {len(bad)} frames placed from the run's drift, within {err:.2f} px of the truth; "
          f"the others' worst offset {worst:.2f} px")


def check_rejected_stays_listed() -> None:
    """A fit rejected for its radius and then refitted from its neighbours keeps its mark, so the
    report's moon_radius_rejected lists it."""
    f = contact_frame(1, 60)
    valid = np.ones(f.shape, bool)
    prepared = {f"n{i}": {"moon": {"ok": True, "cx": C[0], "cy": C[1], "r": R}} for i in range(3)}
    prepared["odd"] = {"moon": {"ok": False, "radius_rejected": True, "cx": C[0], "cy": C[1], "r": 0.87 * R,
                                "attempts": ["radius off the set's"]},
                       "work": (f, valid, f, valid), "noise": 1.0}
    tmap = {"n0": 0.0, "n1": 1.0, "n2": 2.0, "odd": 1.5}
    rescued = hdr._retry_failed_fits(prepared, ["n0", "n1", "n2"], tmap, R, R)
    m = prepared["odd"]["moon"]
    listed = sorted(i for i, p in prepared.items() if p["moon"].get("radius_rejected"))
    print(f"rejected fit refitted: ok {m['ok']}, radius {m['r']:.1f}, listed {listed}")
    assert rescued == 1 and m["ok"] and abs(m["r"] - R) <= hdr.MOON_RADIUS_TOL * R and listed == ["odd"]
    assert "work" not in prepared["odd"]


def main() -> None:
    check_short_arcs()
    check_odd_radii()
    check_run_outliers()
    check_rejected_stays_listed()
    print("moon radius check: all passed")


if __name__ == "__main__":
    main()

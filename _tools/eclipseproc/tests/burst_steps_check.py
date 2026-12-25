"""The short stacks that the stepping and smooth timelapses make of a burst use every photograph of their step (#1193).

A burst of 60 photographs makes 4 steps of 15. All 15 are stacked, not 6 spread over the step: they were taken between
the step's first and last, so the Moon moves as far in the stack, and the noise is lower.

  * the steps of a burst share out all its photographs, and one of more than max_frames_per_step takes that many,
    spread from its first to its last;
  * photographs taken at a steady pace are one burst for the whole partial phase: no step of it lasts longer than
    max_step_s, and every photograph is used (#1212). Bursts minutes apart are cut as before;
  * drawn frames with noise: the Sun's noise is that of 15 frames, and the Moon's edge is as sharp as with 6.

Run from the eclipseproc folder:  python tests/burst_steps_check.py
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import sunmoon as ephem  # noqa: E402
import sun_align_check as drawn  # noqa: E402
from eclipseproc import composite as C  # noqa: E402
from eclipseproc import hdr  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from eclipseproc.timelapse import _burst_jobs, _bursts  # noqa: E402

T0 = dt.datetime(2026, 8, 12, 16, 50)


def steps(n: int, every_s: float, **settings) -> list[list[int]]:
    """The photographs (their numbers) in each step of a burst of n."""
    ts = {**load_config()["timelapse"], **settings}
    rows = [{"path": f"IMG_{i:04d}.CR2", "_cam": T0 + dt.timedelta(seconds=every_s * i), "n": i} for i in range(n)]
    return cut(rows, ts)


def cut(rows: list[dict], ts: dict) -> list[list[int]]:
    jobs = _burst_jobs(_bursts(rows, float(ts["burst_gap_s"])), ts, None, None, None, None, 300.0, 336)
    return [[r["n"] for r in job[1]] for job in jobs]


def check_steps() -> None:
    got = steps(60, 1.5)
    print(f"a burst of 60: steps of {[len(g) for g in got]}")
    assert [len(g) for g in got] == [15] * 4 and sorted(sum(got, [])) == list(range(60)), got
    assert [len(g) for g in steps(7, 3.0)] == [3, 4], "a short burst is cut as before"
    long = steps(400, 0.2)
    assert [len(g) for g in long] == [25] * 4, [len(g) for g in long]
    assert [(g[0], g[-1]) for g in long] == [(0, 99), (100, 199), (200, 299), (300, 399)], long
    assert [len(g) for g in steps(60, 1.5, max_frames_per_step=6)] == [6] * 4
    assert [len(g) for g in steps(60, 1.5, max_frames_per_step=1)] == [1] * 4


def check_steady_pace() -> None:
    for every_s, n in ((20, 180), (10, 360), (2, 1800), (29, 124)):               # an hour each
        got = steps(n, every_s, max_frames_per_step=100)
        last = max(g[-1] - g[0] for g in got) * every_s
        print(f"a photograph every {every_s} s for an hour: {len(got)} steps of up to {last} s")
        assert last <= 30 and sorted(sum(got, [])) == list(range(n)), (every_s, last)
        assert len(got) <= 3600 / 30 and min(len(g) for g in got[:-1]) >= 2, (every_s, [len(g) for g in got])
    # how far the Moon moves meanwhile: the partial eclipse of 2026-08-12 at Greenwich, every 5 minutes
    at = [ephem.circumstances(T0.replace(tzinfo=dt.timezone.utc) + dt.timedelta(minutes=35, seconds=300 * k + s),
                              51.4779, -0.0015, 46.0) for k in range(20) for s in (0, 30)]
    xy = [c["sep_deg"] / c["sd_sun_deg"] * np.array([math.cos(math.radians(c["pa_deg"])), math.sin(math.radians(c["pa_deg"]))])
          for c in at]
    far = max(float(np.hypot(*(xy[2 * k + 1] - xy[2 * k]))) for k in range(20))
    print(f"in 30 s the Moon moves at most {100 * far:.1f} % of the Sun's radius")
    assert far < 0.02, far
    # 40 s bursts of 11 photographs every 5 minutes: three steps each, as before
    ts = load_config()["timelapse"]
    rows = [{"path": f"{i}", "_cam": T0 + dt.timedelta(seconds=300 * (i // 11) + 4 * (i % 11)), "n": i} for i in range(33)]
    assert [len(g) for g in cut(rows, ts)] == [3, 4, 4] * 3, cut(rows, ts)
    assert len(steps(180, 20, max_step_s=3600)) == 4, "a longer limit leaves the burst's own steps"


def edge_width(stack: np.ndarray, moon) -> float:
    """How far (px) the Sun's light takes to rise from 25 % to 75 % across the Moon's edge, along its motion."""
    hh = stack.shape[0] / 2
    y, x = np.indices(stack.shape[:2], dtype=np.float32)
    ang = np.arctan2(y - hh - moon[1], x - hh - moon[0])
    sel = np.abs(np.cos(ang - math.atan2(0.6, 0.8))) > 0.8
    sel &= np.hypot(x - hh, y - hh) < 0.85 * moon[2]
    d = (np.hypot(x - hh - moon[0], y - hh - moon[1]) - moon[2])[sel]
    k = np.round(2 * d).astype(int)
    lum = stack.sum(-1)[sel]
    line = np.array([np.median(lum[k == j]) for j in range(-60, 61)])
    lo, hi = line[:20].mean(), line[-20:].mean()
    rise = np.maximum.accumulate((line - lo) / (hi - lo))
    return float(np.interp(0.75, rise, np.arange(121)) - np.interp(0.25, rise, np.arange(121))) / 2


def check_noise() -> None:
    hdr.load_calibrated = drawn.load
    r, n = 200.0, 15
    rows, moons, _suns = drawn.build(0.8, r, 0.2, n=n)
    half = int(math.ceil(1.12 * r))
    some = [int(j * (n - 1) / 5) for j in range(6)]
    out = {}
    for name, pick in (("all 15", range(n)), ("6 of them", some)):
        res = C._stack_phase((0, [rows[i] for i in pick], None, r, 1.04, half, [moons[i] for i in pick]))
        assert res["ok"] and len(res["frames"]) == len(pick), res.get("notes")
        lum = res["stack"].sum(-1)
        y, x = np.indices(lum.shape, dtype=np.float32)
        sky = np.hypot(x - half, y - half) > 1.06 * r
        moon = np.mean([moons[i] for i in pick], axis=0)
        out[name] = (1.4826 * float(np.median(np.abs(lum[sky] - np.median(lum[sky])))), edge_width(res["stack"], moon))
        print(f"{name}: noise {out[name][0]:.0f}, the Moon's edge {out[name][1]:.1f} px wide")
    (n15, w15), (n6, w6) = out["all 15"], out["6 of them"]
    assert abs(n15 / n6 / math.sqrt(6 / 15) - 1) < 0.1, (n15, n6)
    assert w15 < w6 + 0.5, (w15, w6)


def main() -> int:
    check_steps()
    check_steady_pace()
    check_noise()
    print("burst steps check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

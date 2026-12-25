#!/usr/bin/env python3
"""How many rows pass 2's outlier test should work on at a time, on this computer (#1200).

    python _tools/dev/pass2_rows.py                  # 8, 16, 32, 64 and 256 rows, as many at once as cores
    python _tools/dev/pass2_rows.py --at-once 2 --rows 16,32

astrocore.stack._pass2_add tests a frame against the other frames' sums a few rows at a time
(stack.PASS2_ROWS), so its arrays stay in a core's own cache. The best number depends on the frame's width
and the computer: this times one 8-megapixel frame (made up, from a fixed seed) for each number of rows, with
several copies running at once as a stack's workers do, and prints the slowest copy's time for each. The
result is the same for any number of rows (astrocore/tests/test_pass2_rows.py), only the time changes.

Run it with a Python that has NumPy and astrocore, such as astrocore's or deepskyproc's .venv.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ASTROCORE = Path(__file__).resolve().parents[1] / "astrocore"
SIZES = {"8mp": (2318, 3474), "small": (64, 96)}


def one(rows: int, size: str, repeat: int) -> float:
    """The fastest of `repeat` passes over one frame, in seconds."""
    sys.path.insert(0, str(ASTROCORE))
    import numpy as np
    from astrocore import stack
    h, w = SIZES[size]
    rng = np.random.default_rng(1)
    f = {"rgb": rng.normal(100, 5, (h, w, 3)).astype(np.float32), "good": rng.random((h, w)) > 0.05}
    p = (np.full((h, w), 8.0), rng.normal(800, 5, (h, w, 3)), rng.normal(80000, 50, (h, w, 3)), np.full((h, w), 8.0))
    sums = {"sw": np.zeros((h, w)), "swx": np.zeros((h, w, 3)), "nrej": np.zeros((h, w), np.int32)}
    t_table = stack._t_thresholds(3.0)
    best = float("inf")
    for _ in range(repeat):
        t0 = time.perf_counter()
        stack._pass2_add(sums, f, {"noise_norm": 2.0}, np.float32(1), {"min_clip_frames": 5}, p, t_table, rows=rows)
        best = min(best, time.perf_counter() - t0)
    return best


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rows", default="8,16,32,64,256", help="numbers of rows to try, comma-separated")
    ap.add_argument("--at-once", type=int, default=os.cpu_count() or 1, help="copies running at once (default: "
                    "the number of cores)")
    ap.add_argument("--repeat", type=int, default=3, help="passes timed in each copy; the fastest counts")
    ap.add_argument("--size", choices=sorted(SIZES), default="8mp", help=argparse.SUPPRESS)
    ap.add_argument("--one", type=int, help=argparse.SUPPRESS)          # a copy, started by this script
    args = ap.parse_args(argv)
    if args.one is not None:
        print(f"{one(args.one, args.size, args.repeat):.4f}")
        return 0
    sys.path.insert(0, str(ASTROCORE))
    from astrocore import stack
    print(f"stack.PASS2_ROWS is {stack.PASS2_ROWS}; {args.at_once} at once, {args.size} frames, seconds a frame "
          "(the slowest copy):")
    for rows in [int(r) for r in args.rows.split(",") if r.strip()]:
        procs = [subprocess.Popen([sys.executable, __file__, "--one", str(rows), "--size", args.size,
                                   "--repeat", str(args.repeat)], stdout=subprocess.PIPE, text=True)
                 for _ in range(max(1, args.at_once))]
        times = [float(p.communicate()[0].strip() or "nan") for p in procs]
        print(f"  {rows:>4} rows  {max(times):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

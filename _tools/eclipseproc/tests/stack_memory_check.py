"""Memory of the HDR stage's stacking (#900).

    python tests/stack_memory_check.py

- A run stacked in blocks of rows gives the same files, bit for bit, whatever the block size.
- The arrays held at once while a run is stacked stay under a limit per pixel, so that a change that brings
  back a full-frame temporary for each step is noticed.
- The number of workers follows the free memory, and the log says so.
- A worker the system stops (Linux, macOS) or refuses memory (Windows) gives an error that says what to do.
"""
from __future__ import annotations

import os
import sys
import tempfile
import tracemalloc
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _testenv  # noqa: E402,F401  (no shared gear file)
from _spawn import start_method  # noqa: E402

from eclipseproc import hdr, imaging as im, workers  # noqa: E402

CFA = np.array([[0, 1], [3, 2]])
BLACK, WHITE = 512.0, 15300.0
H, W = 700, 1000
RM = 180.0
ARRAYS_LIMIT = 150            # bytes per pixel held at once by _stack_run on this scene; whole-frame temporaries took 235


@lru_cache(None)
def raw_frame(i: int) -> np.ndarray:
    """A corona falling away from a Moon that moves 0.7 px a frame, brighter and dimmer by up to 6 % with thin
    cloud, partly saturated next to the Moon, with photon and read noise: every branch of the stacking is used."""
    rng = np.random.default_rng(900 + i)
    yy, xx = np.indices((H, W), dtype=np.float32)
    rr = np.hypot(xx - W / 2, yy - H / 2) / RM
    e = 40000.0 * (1 + 0.06 * np.sin(1.7 * i)) / np.maximum(rr, 0.9) ** 6
    e[np.hypot(xx - W / 2 - 0.7 * i, yy - H / 2) < RM] = 0
    return np.clip(BLACK + 0.42 * (rng.poisson(e) + rng.normal(0, 19, e.shape)), 0, WHITE).astype(np.uint16)


yy, xx = np.ogrid[:H, :W]
OUTSIDE = (xx - W / 2) ** 2 + (yy - H / 2) ** 2 > (0.49 * W) ** 2                # past the image circle


def fake_load(path, iso, exp, cal, split=False, level=False):
    raw = raw_frame(int(path))
    meta = {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": (H, W)}
    return raw.astype(np.float32) - np.float32(BLACK), (im.saturation_mosaic(raw, meta), OUTSIDE), meta, \
        im.raw_level(raw, meta)


def stack(work: Path, frames: int, rows: int) -> dict:
    """One run of `frames` frames stacked by the real code, `rows` rows at a time: the files it writes."""
    hdr.load_calibrated = fake_load
    hdr.STACK_ROWS = rows
    a = 0.0004
    items = [{"path": str(i), "iso": 100, "exp": 0.1, "m": [[1, -a * i, 0.3 * i], [a * i, 1, -0.2 * i]],
              "moon": (W / 2 + 0.7 * i, H / 2, RM)} for i in range(frames)]
    edge = {"sigma_px": 2.0, "shift_px": 1.0, "wing": 0.05, "wing_px": 5.0}
    hdr._stack_run(("01", items, None, True, (H, W), 2.5, 4.0, str(work), 8, (0.5, 0.85), (0.42, 8.0), 0.012, edge))
    return {p.name: np.load(p) for p in sorted(work.glob("run_01_*.npy"))}


def check_blocks() -> None:
    for frames in (3, 6):                                      # without and with the clipping pass
        made = []
        for rows in (H, 64, 7):
            with tempfile.TemporaryDirectory() as td:
                made.append(stack(Path(td), frames, rows))
        assert len(made[0]) == 7, sorted(made[0])
        for other in made[1:]:
            for name, a in made[0].items():
                assert a.dtype == other[name].dtype and np.array_equal(a, other[name], equal_nan=True), (frames, name)
        cover = float((made[0]["run_01_count.npy"] > 0).mean())
        assert 0.3 < cover < 0.9, cover                         # some of the frame is masked, most isn't
    print("a run stacked 700, 64 or 7 rows at a time: the same 7 files, bit for bit")


def check_arrays() -> None:
    peaks = {}
    for rows in (H, 64):
        with tempfile.TemporaryDirectory() as td:
            tracemalloc.start()
            stack(Path(td), 6, rows)
            peaks[rows] = tracemalloc.get_traced_memory()[1] / (H * W)
            tracemalloc.stop()
    print(f"arrays held at once: {peaks[64]:.0f} bytes per pixel ({peaks[H]:.0f} with the whole frame as one block)")
    assert peaks[64] < ARRAYS_LIMIT, peaks


class Log:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(("info", text))

    def warning(self, text):
        self.lines.append(("warning", text))


def check_workers() -> None:
    from astrocore import resources as R
    px, gb = 18_000_000, 1e9
    real = os.cpu_count, R.total_ram
    os.cpu_count, R.total_ram = (lambda: 8), (lambda: 32 * gb)          # each run needs 2.8 GB; 4 GB is left free
    try:
        for avail, requested, runs, want, level, words in (
                (28, 0, 12, 7, None, ""),                         # 7 of 8 threads
                (28, 0, 3, 3, None, ""),                          # no more than the runs
                (16, 0, 12, 4, "info", "4 runs at a time"),
                (4, 0, 12, 1, "info", "one run at a time"),
                (2, 0, 12, 1, "warning", "hdr.resolution"),
                (4, 2, 12, 2, "warning", "fewer workers"),        # the setting is kept, with a warning
                (12, 3, 12, 3, None, "")):
            log = Log()
            n = hdr.stack_workers(requested, px, True, log, avail * gb, runs)
            assert n == want, (avail, requested, runs, n)
            assert [x[0] for x in log.lines] == ([level] if level else []), (avail, requested, log.lines)
            assert all(words in x[1] for x in log.lines), log.lines
        assert hdr.stack_workers(0, px, False, None, 8 * gb) > hdr.stack_workers(0, px, True, None, 8 * gb), \
            "half resolution needs less"
        os.cpu_count = lambda: 2
        assert hdr.stack_workers(0, px, True, None, 64 * gb) == 1, "one processor is left free"
    finally:
        os.cpu_count, R.total_ram = real
    print("workers for the runs: 7 of 8 threads with memory to spare, 4 with 16 GB free, 1 with 4 GB, 1 and a "
          "warning with 2 GB; a number set is kept")


def no_memory(kind: str) -> None:
    """Fail in a worker as NumPy or OpenCV does when the system refuses memory, as on Windows."""
    if kind == "numpy":
        np.ones(2 ** 58, np.uint8)
    raise RuntimeError("OpenCV(4.10.0) alloc.cpp:73: error: (-4:Insufficient memory) Failed to allocate 216280800 bytes")


def check_out_of_memory() -> None:
    for what, work, arg in (("a worker the system stops", os._exit, 1), ("NumPy refused memory", no_memory, "numpy"),
                            ("OpenCV refused memory", no_memory, "opencv")):
        try:
            with workers.pool(max_workers=2, advice=hdr.HALF_ADVICE) as pool:
                list(pool.map(work, [arg]))
        except workers.OutOfMemory as e:
            assert "memory" in str(e) and "--workers 1" in str(e) and "hdr.resolution" in str(e), (what, str(e))
        else:
            raise AssertionError(f"{what}: unnoticed")
    try:
        with workers.pool(max_workers=1) as pool:
            list(pool.map(int, ["x"]))                          # an error of the work's own stays what it is
    except ValueError:
        pass
    print("a worker that is stopped, or refused memory: the error says so and what to do; others pass as they are")


def main() -> int:
    start_method()
    check_blocks()
    check_arrays()
    check_workers()
    check_out_of_memory()
    print("stack memory check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

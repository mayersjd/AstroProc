"""How many workers each step starts (#948, #967).

    python tests/workers_check.py

- Every step uses all processor threads but one in eight, and as many workers as fit in the free memory with an
  eighth of the computer's memory left; never more than it has work for.
- `--workers N` reaches every stage, and hdr.workers every step of the HDR stage.
- The earthshine stack is the same for any number of workers.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import Future
from contextlib import contextmanager
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _testenv  # noqa: E402,F401  (no shared gear file)

from eclipseproc import cli, hdr, render, workers  # noqa: E402
from astrocore import resources as R  # noqa: E402

GB = 1e9
CFA = np.array([[0, 1], [3, 2]])


class Log:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(text)

    warning = info

    def progress(self, *a, **k):
        pass


@contextmanager
def computer(threads: int, total: float, free: float):
    """A computer with so many processor threads, and so much memory (bytes), some of it free."""
    real = os.cpu_count, R.total_ram, R.available_ram
    os.cpu_count, R.total_ram, R.available_ram = (lambda: threads), (lambda: total), (lambda: free)
    try:
        yield
    finally:
        os.cpu_count, R.total_ram, R.available_ram = real


def check_counts() -> None:
    px = 18_000_000
    assert set(workers.LABELS) == set(workers.BYTES_PER_PX)
    for step, per_px in workers.BYTES_PER_PX.items():
        each = R.OVERHEAD + per_px * px
        with computer(32, 64 * GB, 60 * GB):
            assert workers.count(step, 1_000_000) == 28, step              # small frames: 28 of 32 threads
            assert workers.count(step, 1_000_000, jobs=5) == 5, step       # no more than there is work for
            assert workers.count(step, px, requested=3) == 3, step         # a setting is kept
        with computer(32, 16 * GB, 10 * GB):
            log = Log()
            n = workers.count(step, px, rep=log)
            assert 1 <= n < 28 and n * each <= 8 * GB, (step, n)           # 2 of 16 GB left free
            assert (n + 1) * each > 8 * GB, (step, n)                      # and no fewer than fit
            assert workers.LABELS[step] in log.lines[0], log.lines
            assert workers.count(step, px, extra=3 * GB) < n, step
        with computer(2, 8 * GB, 6 * GB):
            assert workers.count(step, px) == 1, step
        with computer(256, 1024 * GB, 1000 * GB):
            assert workers.count(step, px) == 60, step                     # Windows' limit is 61
    print("each step: 28 of 32 threads with memory to spare, fewer with 10 GB free, 1 of 2 threads, 60 at most")


def check_option() -> None:
    args = cli.build_parser().parse_args(["run", "--root", ".", "--workers", "3"])
    s = cli._settings(args)
    with_setting = [k for k, v in s.items() if isinstance(v, dict) and "workers" in v]
    assert len(with_setting) == 5 and all(s[k]["workers"] == 3 for k in with_setting), \
        {k: s[k]["workers"] for k in with_setting}
    s = cli._settings(cli.build_parser().parse_args(["run", "--root", "."]))
    assert all(s[k]["workers"] == 0 for k in with_setting)
    print("--workers reaches every stage:", ", ".join(with_setting))


class Started(Exception):
    pass


def check_hdr_setting() -> None:
    """Finding the Moon in each frame starts hdr.workers workers, or as many as fit."""
    raw = np.zeros((200, 300), np.float32)
    real = hdr.load_calibrated, hdr.worker_pool
    seen = []

    def pool(max_workers=None, **_k):
        seen.append(max_workers)
        raise Started

    hdr.load_calibrated = lambda *a, **k: (raw, raw > 0, {"cfa": CFA})
    hdr.worker_pool = pool
    rows = {"01": [{"path": f"{i}.CR2", "iso": "100", "exposure_s": "0.1", "t_rel_s": str(i)} for i in range(40)]}
    try:
        with computer(16, 64 * GB, 60 * GB):
            for requested in (1, 5, 0):
                try:
                    hdr._prepare_frames(None, True, Log(), rows, {}, requested=requested)
                except Started:
                    pass
    finally:
        hdr.load_calibrated, hdr.worker_pool = real
    assert seen == [1, 5, 14], seen
    print("finding the Moon: 1 and 5 workers when set, 14 of 16 threads when not")


class Here:
    """A pool that works in this process."""

    def submit(self, fn, *args) -> Future:
        f = Future()
        f.set_result(fn(*args))
        return f


def check_earthshine() -> None:
    h, w, r = 240, 320, 60.0
    yy, xx = np.indices((h, w), dtype=np.float32)
    face = 40 + 8 * np.sin(xx / 9) * np.cos(yy / 7)

    def load(path, iso, exp, cal, split=False, level=False):
        rng = np.random.default_rng(int(Path(path).stem))
        img = (face * rng.uniform(0.9, 1.1) + rng.normal(0, 3, (h, w))).astype(np.float32)
        no = np.zeros((h, w), bool)
        return img, (no, no), {"cfa": CFA}, np.full((h, w), 0.1, np.float32)

    @contextmanager
    def pool(max_workers=None, **_k):
        started.append(max_workers)
        yield Here()

    rows = [{"path": f"{i}.CR2", "width": w, "height": h} for i in range(23)]
    src = {"run_meta": [{"key": "01", "t_eff": 1.0, "iso": 100, "exp": 1.0}], "runs": {"01": rows}, "cal_dir": None,
           "full": True, "pt_out": (1.0, 0.0),
           "prepared": {x["path"]: {"moon": {"ok": True, "cx": w / 2 + 0.3 * i, "cy": h / 2}} for i, x in enumerate(rows)}}
    hs = {"earthshine_runs": 2, "saturation_taper": (0.5, 0.85), "earthshine_levels": (0.02, 0.22)}
    real, started, made = (hdr.load_calibrated, render.worker_pool), [], []
    hdr.load_calibrated, render.worker_pool = load, pool
    try:
        for n in (1, 2, 5):
            made.append(render.earthshine_layer(src, {"r_moon": r}, {**hs, "workers": n}))
    finally:
        hdr.load_calibrated, render.worker_pool = real
    assert started == [1, 2, 5] and made[0]["frames"] == 23, (started, made[0]["frames"])
    for other in made[1:]:
        assert np.array_equal(made[0]["raw"], other["raw"]) and made[0]["snr"] == other["snr"]
    print("earthshine: 23 frames give the same stack, bit for bit, with 1, 2 and 5 workers")


def main() -> int:
    check_counts()
    check_option()
    check_hdr_setting()
    check_earthshine()
    print("workers check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

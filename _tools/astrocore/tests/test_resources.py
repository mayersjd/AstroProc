"""Worker counts and sum precision from free memory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import resources as R  # noqa: E402


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(("info", m))

    def warning(self, m):
        self.msgs.append(("warning", m))


def test_available_ram_is_sane():
    a = R.available_ram()
    assert a is None or a > 50e6


def test_plan_fits_memory(monkeypatch):
    monkeypatch.setattr(R.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(R, "total_ram", lambda: None)
    px = 18_000_000
    per = R.OVERHEAD + R.BYTES_PER_PX["stack_double"] * px          # ~2.8 GB
    assert R.plan("stack_double", px, avail=64e9) == 14               # the processor: one thread in eight left free
    assert R.plan("stack_double", px, avail=64e9, cap=3) == 3         # only three parts to work on
    rep = Rep()
    assert R.plan("stack_double", px, avail=2.5 * per / 0.85, reporter=rep) == 2
    assert rep.msgs and rep.msgs[0][0] == "info"
    rep = Rep()
    assert R.plan("stack_double", px, avail=0.5 * per, reporter=rep) == 1
    assert rep.msgs[0][0] == "warning"
    rep = Rep()
    assert R.plan("stack_double", px, requested=4, avail=per, reporter=rep) == 4
    assert rep.msgs[0][0] == "warning"
    assert R.plan("locate", px, avail=None) >= 1


def test_precision():
    px = 18_000_000
    assert R.sum_precision("double", px, 3, avail=1e9) == "double"
    assert R.sum_precision("auto", px, 1, avail=64e9) == "double"
    assert R.sum_precision("auto", px, 1, avail=4e9) == "single"


def test_workers_for_is_at_least_one():
    from astrocore.resources import workers_for
    assert workers_for(1000.0, 4) == 1
    assert 1 <= workers_for(0.1, 3) <= 3


def test_some_of_the_processor_is_left(monkeypatch):
    for threads, use in ((1, 1), (2, 1), (4, 3), (8, 7), (16, 14), (32, 28), (None, 1), (128, 60)):
        monkeypatch.setattr(R.os, "cpu_count", lambda t=threads: t)
        assert R.cores_to_use() == use                                 # 60: Windows allows 61 workers in a pool


def test_some_of_the_memory_is_left(monkeypatch):
    for total, free, use in ((32, 24, 20), (32, 32, 28), (64, 60, 52), (16, 10, 8), (8, 5, 4), (8, 2, 1.4), (256, 30, 21)):
        monkeypatch.setattr(R, "total_ram", lambda t=total: t * 1e9)
        assert abs(R.memory_to_use(free * 1e9) / 1e9 - use) < 1e-6
    monkeypatch.setattr(R, "total_ram", lambda: None)
    assert R.memory_to_use(10e9) == 8.5e9


def test_total_ram_is_sane():
    total, free = R.total_ram(), R.available_ram()
    assert total and total > 500e6 and (free is None or free <= total)


def test_waiting_results_count_as_memory(monkeypatch):
    """A stack's parts are added up in order, so all workers' sums but one may be waiting in the main process."""
    monkeypatch.setattr(R.os, "cpu_count", lambda: 32)
    monkeypatch.setattr(R, "total_ram", lambda: 32e9)
    px, res = 8_270_000, 64 * 8_270_000
    per = R.OVERHEAD + R.BYTES_PER_PX["stack_double"] * px
    parent = R.PARENT_PER_PX["stack_double"] * px
    n = R.plan("stack_double", px, cap=16, avail=24e9, parent_bytes=parent, result_bytes=res)
    assert 8 <= n < 16
    assert parent + n * per + (n - 1) * res <= 20e9 < parent + (n + 1) * per + n * res

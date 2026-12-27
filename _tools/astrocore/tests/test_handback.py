"""Stacking workers hand their sums back through shared memory, and one pool serves every group (#1201): the same
arrays come back, nothing is left in shared memory (after a result is taken, after a run that stops, and when the
main process ends without taking one), it falls back to the pipe when shared memory can't be had, and one_pool()
makes one pool for many stacks."""
import os
import subprocess
import sys
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from astrocore import handback as HB  # noqa: E402
from astrocore import stack as S  # noqa: E402
import test_rejection as TR  # noqa: E402

LINUX = sys.platform.startswith("linux")
pytestmark = pytest.mark.skipif(not HB.USE, reason="platform: Windows hands results back through the pipe")


def _left(names) -> list[str]:
    """The blocks still in shared memory (Linux keeps them in /dev/shm)."""
    return [n for n in names if os.path.exists(f"/dev/shm/{n.lstrip('/')}")] if LINUX else []


def sums(job):
    """A part's sums, as a worker would hand them back."""
    rng = np.random.default_rng(job)
    return {"sw": rng.random((600, 500)).astype(np.float32), "swx": rng.random((600, 500, 3)),
            "ncount": np.arange(5, dtype=np.int32), "anim": {"b0": (np.ones(3), np.zeros(3))}, "label": "x"}


def _names(r) -> list[str]:
    return [v.name for v in r.values() if isinstance(v, HB.Shared)]


def test_the_same_arrays_come_back_and_nothing_is_left():
    want = sums(1)
    shared = HB.hand_over(sums(1))
    names = _names(shared)
    assert len(names) == 2 and not isinstance(shared["ncount"], HB.Shared), "only the large arrays"
    got = HB.receive(shared)
    for k in ("sw", "swx", "ncount"):
        assert got[k].dtype == want[k].dtype and got[k].tobytes() == want[k].tobytes()
    assert got["anim"]["b0"][0].tolist() == [1, 1, 1] and got["label"] == "x"
    assert _left(names) == []


def test_through_a_real_pool_of_spawned_workers():
    from astrocore import workers
    with workers.pool(max_workers=2) as pool:
        results = [pool.submit(HB.call, sums, j).result() for j in (3, 4)]
    names = [n for r in results for n in _names(r)]
    assert len(names) == 4
    for j, r in zip((3, 4), results, strict=True):
        assert HB.receive(r)["swx"].tobytes() == sums(j)["swx"].tobytes()
    assert _left(names) == []


def test_without_shared_memory_the_arrays_go_the_old_way(monkeypatch):
    made = []
    real = HB._share

    def fails_second(v, into):
        if made:
            raise OSError("no space left on device")
        made.append(real(v, into).name)
        return made[-1]
    monkeypatch.setattr(HB, "_share", fails_second)
    r = HB.hand_over(sums(5))
    assert isinstance(r["swx"], np.ndarray) and r["swx"].tobytes() == sums(5)["swx"].tobytes()
    assert _left(made) == [], "the block made before it failed is freed"


def test_a_run_that_stops_frees_what_it_didnt_take(monkeypatch):
    names = []
    real = HB._share

    def noting(v, into):
        s = real(v, into)
        names.append(s.name)
        return s
    monkeypatch.setattr(HB, "_share", noting)

    def take(r):
        if r["label"] == "x" and len(names) >= 6:
            raise KeyboardInterrupt                          # stopped while later parts are done or under way
    with ThreadPoolExecutor(2) as pool, pytest.raises(KeyboardInterrupt):
        S.in_order(pool, sums, [1, 2, 3, 4], 3, take, shared=True)
    assert names and _left(names) == []


@pytest.mark.skipif(not LINUX, reason="platform: /dev/shm is Linux's")
def test_a_result_never_taken_is_freed_when_the_main_process_ends(tmp_path):
    script = tmp_path / "never.py"
    script.write_text(textwrap.dedent(f"""
        import sys
        sys.path[:0] = [{str(Path(__file__).resolve().parents[1])!r}, {str(Path(__file__).resolve().parent)!r}]
        from astrocore import handback, workers
        import test_handback
        if __name__ == "__main__":
            with workers.pool(max_workers=1) as pool:
                r = pool.submit(handback.call, test_handback.sums, 7).result()
            print(" ".join(v.name for v in r.values() if isinstance(v, handback.Shared)))
    """), encoding="utf-8")
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    names = out.stdout.split()
    assert len(names) == 2 and _left(names) == [], (names, out.stderr)


def test_one_pool_serves_every_stack(monkeypatch, tmp_path):
    made = []

    class Counting(TR._Threads):
        def __init__(self, max_workers, threads=None):
            made.append(max_workers)
            super().__init__(max_workers)

    def stack(bands=1):         # one band: the made-up frames are small
        monkeypatch.setattr(S._workers, "pool", Counting)
        return S.two_pass(S.accumulate, S.split_frames(TR._frames(8)), _job(), (TR.H, TR.W), bands, tmp_path,
                          TR._Rep(), "g", keep=("sw", "ncount"), workers=2)

    def _job():
        return {"group": "g", "cal_dir": "/x", "shape": [TR.H, TR.W], "ref_bg": [0.0] * 3, "sat_level": 0.99,
                "interp": "linear", "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False,
                "small_maps": False, "rejection": "sigma"}
    monkeypatch.setattr(S, "_load_calibrated", TR._fake_load)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: None)
    monkeypatch.setattr(S, "demosaic", lambda img, cfa: np.repeat(img.astype(np.float32)[..., None], 3, axis=2))
    alone = stack()
    stack()
    assert made == [2, 2], "without one_pool, a pool for each stack"
    made.clear()
    with S.one_pool():
        a, b = stack(), stack()
        assert made == [2], "with one_pool, one pool for both stacks"
    assert S._HELD is None
    assert all(np.array_equal(alone[k], a[k]) for k in alone) and np.array_equal(a["stack"], b["stack"])


def test_one_pool_closes_its_pool_when_a_stack_fails(monkeypatch):
    shut = []

    class Pool(ThreadPoolExecutor):
        def __init__(self, max_workers, threads=None):
            super().__init__(max_workers)

        def shutdown(self, *a, **k):
            shut.append(1)
            super().shutdown(*a, **k)
    monkeypatch.setattr(S._workers, "pool", Pool)
    with pytest.raises(RuntimeError), S.one_pool(), S._band_pool(2):
        raise RuntimeError("a stack failed")
    assert shut and S._HELD is None

"""Captures processed side by side (lucky.sidebyside, #948): how many at a time, what each one says and gives back,
and a process that is stopped."""
import os
import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import resources as R  # noqa: E402
from astrocore.lucky import calib, events, sidebyside as S, stack  # noqa: E402

GB = 1e9
PLANET, MOON = S.Size(480, 3), S.Size(3300, 3)


class Rep(events.Kept):
    def progress(self, *a, **k):
        pass


@pytest.fixture
def computer(monkeypatch):
    def set_(threads, total, free):
        monkeypatch.setattr(R.os, "cpu_count", lambda: threads)
        monkeypatch.setattr(R, "total_ram", lambda: total * GB)
        monkeypatch.setattr(R, "available_ram", lambda: free * GB)
    return set_


def test_captures_at_a_time_and_the_threads_they_measure_with(computer):
    computer(32, 32, 24)                                         # 28 threads to use
    assert S.plan(0, [PLANET] * 20) == (8, 3)
    assert S.plan(0, [PLANET] * 3) == (3, 9)
    assert S.plan(None, [PLANET]) == (1, 28)
    assert S.plan(2, [PLANET] * 20) == (2, 14)                   # the setting, and the threads shared out
    assert S.plan(28, [PLANET] * 40) == (28, 1)
    computer(2, 8, 6)
    assert S.plan(0, [PLANET] * 20) == (1, 1)                    # two threads: one is left for other programs


def test_large_captures_follow_the_free_memory(computer):
    computer(32, 32, 24)
    each = S.capture_bytes(MOON)
    assert 8 * GB < each < 10 * GB
    rep = Rep()
    captures, measuring = S.plan(0, [PLANET, MOON, MOON, MOON], rep)
    assert (captures, measuring) == (2, 1) and captures * each <= 20 * GB            # 4 of 32 GB left free
    assert "2 captures at a time" in rep.said[0][1]
    assert S.plan(0, [PLANET, MOON, MOON])[0] == 3               # the planet fits beside the two
    assert S.capture_bytes(MOON._replace(drizzle=1.5)) > 2 * each and S.capture_bytes(MOON._replace(colours=1)) < each
    computer(32, 64, 40)
    captures, measuring = S.plan(0, [MOON, MOON])                 # what is left goes to measuring
    assert captures == 2 and 2 * (each + measuring * stack.measure_bytes(MOON.side)) <= 32 * GB and 2 <= measuring < 14
    computer(32, 16, 6)
    rep = Rep()
    assert S.plan(0, [MOON] * 5, rep)[0] == 1 and "1 capture at a time" in rep.said[0][1]
    rep = Rep()
    assert S.plan(4, [MOON] * 5, rep)[0] == 4 and rep.said[0][0] == "warning"      # the setting is kept


def test_one_large_capture_does_not_hold_back_small_ones(computer):
    """9 GB free of 32: what counts is the largest captures together, not the largest one times their number."""
    computer(32, 32, 9)
    small, wide = S.Size(300, 3, frame_px=3840 * 2160), S.Size(1200, 3, frame_px=3840 * 2160)
    assert S.plan(0, [small] * 20)[0] == 8
    assert S.plan(0, [wide] * 20)[0] == 4
    assert S.plan(0, [small] * 20 + [wide])[0] == 8
    captures, measuring = S.plan(0, [small] * 20 + [wide] * 2)
    together = 2 * S.capture_bytes(wide) + (captures - 2) * S.capture_bytes(small)
    assert captures > 4 and together + captures * measuring * stack.measure_bytes(300) <= R.memory_to_use(9 * GB)


def test_a_small_planet_in_a_large_frame_needs_what_reading_it_takes():
    px = 3840 * 2160
    assert S.capture_bytes(S.Size(200, 3, frame_px=px)) == R.OVERHEAD + S.READING_PER_PX * px
    assert S.capture_bytes(S.Size(1200, 3, frame_px=px)) == S.capture_bytes(S.Size(1200, 3))


def test_the_longest_capture_comes_first(tmp_path):
    """One at a time, they are finished in the order they were started."""
    recs = [{"n_frames": 10, "width": 100, "height": 50}, {"n_frames": 10, "width": 200, "height": 50}, {},
            {"n_frames": 40, "width": 100, "height": 50}]
    jobs = [(f"c{i}", str(tmp_path)) for i in range(4)]
    got = list(S.run(work, jobs, 1, 1, Rep(), [S.work_of(r) for r in recs]))
    assert [i for i, _r, _s in got] == [3, 1, 0, 2] and all(r["id"] == f"c{i}" for i, r, _s in got)
    assert [i for i, _r, _s in S.run(work, jobs, 1, 1, Rep())] == [0, 1, 2, 3]


def test_drizzle_of():
    assert [S.drizzle_of({"stack": {"drizzle": v}}) for v in ("auto", None, 1.5, 2)] == [1.0, 1.0, 1.5, 2.0]


def work(prog, name, folder):
    """A capture's work in the test below: what it does follows its name."""
    seen = Path(folder) / f"{name}.seen"
    again = seen.exists()
    seen.write_text("x", encoding="utf-8")
    prog.log(f"{name} starts")
    if name == "slow":                                                          # until "quick" is at work, and a while longer:
        limit = time.monotonic() + 120                                          # a worker can take seconds to start (#1369)
        while not (Path(folder) / "quick.seen").exists() and time.monotonic() < limit:
            time.sleep(0.05)
        time.sleep(1.0)
    if name == "raises":
        raise ValueError("a fault")
    if name == "stopped once" and not again or name == "always stopped":
        time.sleep(0.5)
        os._exit(1)
    prog.warning(f"{name} warns")
    return {"id": name, "again": again, "measuring": stack.measure_workers("auto", 5000), "pid": os.getpid()}


def test_results_come_as_they_finish_with_what_was_said(tmp_path):
    names = ["slow", "raises", "quick"]
    got = list(S.run(work, [(n, str(tmp_path)) for n in names], 2, 3, Rep()))
    assert sorted(i for i, _r, _s in got) == [0, 1, 2] and got[-1][0] == 0          # the slow one last
    by = {i: (r, s) for i, r, s in got}
    assert by[2][0]["id"] == "quick" and by[2][1] == [("info", "quick starts"), ("warning", "quick warns")]
    assert isinstance(by[1][0], ValueError) and "a fault" in S.crashed(by[1][0])
    assert by[0][0]["measuring"] == 3 and by[0][0]["pid"] != os.getpid()            # its share of the threads


def test_a_stopped_process_loses_no_other_capture(tmp_path):
    names = ["quick", "stopped once", "slow", "always stopped"]
    rep = Rep()
    got = {i: r for i, r, _s in S.run(work, [(n, str(tmp_path)) for n in names], 2, 1, rep)}
    assert [got[i]["id"] for i in range(3)] == names[:3] and got[1]["again"]
    assert "stopped by the system" in S.crashed(got[3])
    assert len(rep.said) == 1 and rep.said[0][0] == "warning" and "one at a time" in rep.said[0][1]


def test_what_was_kept_is_reported_as_if_said_there(capsys):
    kept = events.Kept("planetproc")
    kept.log("  a line")
    kept.warning("careful", ["one", "two"])
    kept.progress(1, 2, "not kept")
    rep = events.Reporter("planetproc", json_mode=True)
    rep.replay(kept.said)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and '"a line"' in lines[0] and '"warning"' in lines[1] and "one" in lines[1]


def test_a_master_is_in_the_cache_whole_or_not_at_all(tmp_path, monkeypatch):
    a = np.arange(12, dtype=np.float32).reshape(3, 4)
    out = tmp_path / "master_dark_x.npy"
    calib._keep_master(out, a)
    assert np.array_equal(np.load(out), a) and [p.name for p in tmp_path.iterdir()] == [out.name]

    def in_use(self, target):                                    # Windows, while another process reads it
        raise PermissionError(13, "in use")
    monkeypatch.setattr(Path, "replace", in_use)
    calib._keep_master(out, a + 1)
    assert np.array_equal(np.load(out), a) and [p.name for p in tmp_path.iterdir()] == [out.name]
    out.unlink()
    with pytest.raises(PermissionError):
        calib._keep_master(out, a)

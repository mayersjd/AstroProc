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
    captures, measuring = S.plan(0, [PLANET, MOON, MOON], rep)
    assert (captures, measuring) == (2, 1) and captures * each <= 20 * GB            # 4 of 32 GB left free
    assert "2 captures at a time" in rep.said[0][1]
    assert S.capture_bytes(MOON._replace(drizzle=1.5)) > 2 * each and S.capture_bytes(MOON._replace(colours=1)) < each
    computer(32, 64, 40)
    captures, measuring = S.plan(0, [MOON, MOON])                 # what is left goes to measuring
    assert captures == 2 and 2 * (each + measuring * stack.measure_bytes(MOON.side)) <= 32 * GB and 2 <= measuring < 14
    computer(32, 16, 6)
    rep = Rep()
    assert S.plan(0, [MOON] * 5, rep)[0] == 1 and "1 capture at a time" in rep.said[0][1]
    rep = Rep()
    assert S.plan(4, [MOON] * 5, rep)[0] == 4 and rep.said[0][0] == "warning"      # the setting is kept


def test_drizzle_of():
    assert [S.drizzle_of({"stack": {"drizzle": v}}) for v in ("auto", None, 1.5, 2)] == [1.0, 1.0, 1.5, 2.0]


def work(prog, name, folder):
    """A capture's work in the test below: what it does follows its name."""
    seen = Path(folder) / f"{name}.seen"
    again = seen.exists()
    seen.write_text("x", encoding="utf-8")
    prog.log(f"{name} starts")
    if name == "slow":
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

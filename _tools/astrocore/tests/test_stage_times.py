"""Stage times (#236): each stage's time in its stage_done event and in the run folder's stage_times.json."""
import io
import json

import pytest

from astrocore import events
from astrocore.events import Reporter, duration_text, read_stage_times
from astrocore.lucky.events import Reporter as LuckyReporter

RUN = "2024-01-10_processed-20260101-2130_v1.0.0"


class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    c = _Clock()
    monkeypatch.setattr(events.time, "monotonic", c)
    return c


def _rep(cls, json_mode=True):
    out, err = io.StringIO(), io.StringIO()
    return cls("t", json_mode=json_mode, stream_human=err, stream_json=out), out, err


@pytest.mark.parametrize("cls", [Reporter, LuckyReporter])
def test_the_time_is_in_the_event_and_the_run_folder(cls, clock, tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    rep, out, _ = _rep(cls)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    rep.stage_start("calibrate", 4)
    clock.t += 12.34
    rep.stage_done({"frames": 4})
    rep.stage_start("stack", 4)
    clock.t += 185
    rep.stage_done()
    done = [json.loads(ln) for ln in out.getvalue().splitlines() if '"stage_done"' in ln]
    assert [d["seconds"] for d in done] == [12.3, 185.0]
    rec = read_stage_times(run)
    assert [(s["stage"], s["seconds"]) for s in rec["stages"]] == [("calibrate", 12.3), ("stack", 185.0)]
    assert rec["total_seconds"] == 197.3 and rec["tool"] == "t" and rec["session"] == "night"
    assert all(s["started"] for s in rec["stages"])
    # the next session starts its own list
    run2 = tmp_path / RUN.replace("2130", "2131")
    run2.mkdir()
    rep.session_start("night 2", tmp_path, run2, "2024-01-11")
    rep.stage_start("calibrate")
    clock.t += 1
    rep.stage_done()
    assert [s["stage"] for s in read_stage_times(run2)["stages"]] == ["calibrate"]
    assert len(read_stage_times(run)["stages"]) == 2


def test_a_time_measured_elsewhere(clock, tmp_path):
    """A capture processed in a worker reports its stage only when it comes back: its own time counts."""
    run = tmp_path / RUN
    run.mkdir()
    rep, out, _ = _rep(LuckyReporter)
    rep.session_start("cap", tmp_path, run, None)
    rep.stage_start("process")
    rep.stage_done({}, {}, seconds=61.25)
    assert json.loads(out.getvalue().splitlines()[-1])["seconds"] == 61.2
    assert read_stage_times(run)["stages"][0]["seconds"] == 61.2
    rep.stage_start("process")                              # #1051: and when it began there
    rep.stage_done({}, {}, seconds=30, started=events.began_at(1.7e9))
    assert read_stage_times(run)["stages"][0]["started"] == events.began_at(1.7e9)


def test_only_run_folders_get_the_file(clock, tmp_path):
    """A session whose output is not a stamped run folder (a comet's light curve, a plain --out
    folder) and a stage outside any session get the time in the event but no file."""
    rep, out, _ = _rep(Reporter)
    rep.session_start("light curve", tmp_path, tmp_path, None)
    rep.stage_start("lightcurve")
    clock.t += 2
    rep.stage_done()
    rep.session_done("ok", tmp_path)
    rep.stage_start("scan")
    rep.stage_done()
    assert not list(tmp_path.rglob("stage_times.json"))
    assert [json.loads(ln).get("seconds") for ln in out.getvalue().splitlines()
            if '"stage_done"' in ln] == [2.0, 0.0]


def test_a_missing_run_folder_or_a_quiet_reporter_writes_nothing(clock, tmp_path):
    rep, _, _ = _rep(Reporter)
    rep.session_start("night", tmp_path, tmp_path / RUN, "2024-01-10")    # not made yet
    rep.stage_start("inventory")
    rep.stage_done()
    assert not (tmp_path / RUN).exists()
    (tmp_path / RUN).mkdir()
    q = Reporter("t", quiet=True)
    q.session_start("night", tmp_path, tmp_path / RUN, "2024-01-10")
    q.stage_start("inventory")
    q.stage_done()
    assert read_stage_times(tmp_path / RUN) is None


def test_the_readable_line(clock, tmp_path):
    rep, _, err = _rep(Reporter, json_mode=False)
    rep.stage_start("stack")
    clock.t += 185
    rep.stage_done()
    rep.stage_start("finish")
    clock.t += 0.4
    rep.stage_done()
    lines = err.getvalue().splitlines()
    assert "   (stack took 3 min 05 s)" in lines
    assert not any("finish took" in ln for ln in lines)      # under a second: not worth a line


def test_duration_text():
    assert duration_text(4.21) == "4.2 s"
    assert duration_text(185) == "3 min 05 s"
    assert duration_text(3725) == "1 h 02 min"


def test_read_stage_times_never_raises(tmp_path):
    assert read_stage_times(tmp_path) is None
    (tmp_path / "stage_times.json").write_text("{broken")
    assert read_stage_times(tmp_path) is None


def test_a_run_that_carries_on_in_its_folder_keeps_the_times(clock, tmp_path):
    """Resuming after --review continues in the same folder: the stages already timed stay, and a
    stage run again (--overwrite) gets its new time in its place."""
    run = tmp_path / RUN
    run.mkdir()
    rep, _, _ = _rep(Reporter)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    for st, sec in (("inventory", 5), ("calibrate", 50)):
        rep.stage_start(st)
        clock.t += sec
        rep.stage_done()
    rep2, _, _ = _rep(Reporter)
    rep2.session_start("night", tmp_path, run, "2024-01-10")
    for st, sec in (("calibrate", 40), ("stack", 100)):
        rep2.stage_start(st)
        clock.t += sec
        rep2.stage_done()
    rec = read_stage_times(run)
    assert [(s["stage"], s["seconds"]) for s in rec["stages"]] == [("inventory", 5.0), ("calibrate", 40.0), ("stack", 100.0)]
    assert rec["total_seconds"] == 145.0

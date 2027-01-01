"""Crash capture (#241): an unexpected error's stack trace in its error event and in the run folder's crash.txt."""
import io
import json

import pytest

from astrocore import clitools
from astrocore.events import CRASH_FILE, Reporter, write_crash
from astrocore.lucky.events import Reporter as LuckyReporter

RUN = "2024-01-10_processed-20260101-2130_v1.0.0"


def _rep(cls, json_mode=True):
    out, err = io.StringIO(), io.StringIO()
    return cls("t", json_mode=json_mode, stream_human=err, stream_json=out), out, err


def _events(out):
    return [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]


def _boom():
    raise ValueError("no stars found")


@pytest.mark.parametrize("cls", [Reporter, LuckyReporter])
def test_a_crash_saves_its_trace_in_the_event_and_the_run_folder(cls, tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    rep, out, _ = _rep(cls)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    rep.stage_start("register", 4)
    try:
        _boom()
    except ValueError as e:
        saved = rep.crash(e)
    err = [ev for ev in _events(out) if ev["event"] == "error"][-1]
    assert err["message"] == "ValueError: no stars found"
    assert err["stage"] == "register"
    assert "Traceback (most recent call last)" in err["traceback"] and "_boom" in err["traceback"]
    assert saved == run / "details" / CRASH_FILE and err["crash_file"] == str(saved)
    text = saved.read_text(encoding="utf-8")
    assert "tool: t" in text and "session: night" in text and "stage: register" in text
    assert "error: ValueError: no stars found" in text and "_boom" in text


def test_the_message_can_say_where(tmp_path):
    rep, out, _ = _rep(Reporter)
    try:
        _boom()
    except ValueError as e:
        rep.crash(e, "stack failed: ValueError: no stars found")
    assert _events(out)[-1]["message"] == "stack failed: ValueError: no stars found"


def test_no_run_folder_no_file_but_the_trace_is_still_reported(tmp_path):
    rep, out, _ = _rep(Reporter)
    rep.session_start("comet", tmp_path, tmp_path, None)      # a target's folder, not a run folder
    try:
        _boom()
    except ValueError as e:
        assert rep.crash(e) is None
    err = _events(out)[-1]
    assert "traceback" in err and "crash_file" not in err
    assert not (tmp_path / CRASH_FILE).exists()


def test_after_the_session_a_crash_is_not_saved_in_it(tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    rep, _, _ = _rep(Reporter)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    rep.session_done("ok", run)
    try:
        _boom()
    except ValueError as e:
        assert rep.crash(e) is None
    assert not (run / "details" / CRASH_FILE).exists()


def test_a_trace_from_a_worker(tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    rep, out, _ = _rep(Reporter)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    saved = rep.crashed("cap_001: failed", "Traceback (most recent call last):\n  ...\nKeyError: 'x'\n")
    assert "KeyError" in saved.read_text(encoding="utf-8")
    assert _events(out)[-1]["traceback"].endswith("KeyError: 'x'\n")


def test_the_readable_output_prints_the_trace_and_where_it_is(tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    rep, _, err = _rep(Reporter, json_mode=False)
    rep.session_start("night", tmp_path, run, "2024-01-10")
    try:
        _boom()
    except ValueError as e:
        rep.crash(e)
    text = err.getvalue()
    assert "ERROR: ValueError: no stars found" in text
    assert "Traceback (most recent call last)" in text and f"(saved in {run / 'details' / CRASH_FILE})" in text


def test_failed_reports_a_crash_and_ends_the_run(tmp_path):
    rep, out, _ = _rep(Reporter)
    try:
        _boom()
    except ValueError as e:
        code = clitools.failed(rep, e, {})
    evs = _events(out)
    assert code == clitools.EXIT_FAILED
    assert evs[-2]["event"] == "error" and "traceback" in evs[-2]
    assert evs[-1] == {**evs[-1], "event": "run_done", "status": "error"}


def test_write_crash_never_raises(tmp_path):
    assert write_crash(tmp_path / "gone", "t", None, None, "x", "trace") is None
    f = tmp_path / "file"
    f.write_text("")
    assert write_crash(f, "t", None, None, "x", "trace") is None

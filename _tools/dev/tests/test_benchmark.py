"""dev/benchmark.py (#1232): stage times read from a run's events, and a step flagged only when it is slower by
more than the runs' own spread. The real runs are measured by hand (the pull request has the tables)."""
import json
import sys
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV))
import benchmark as B  # noqa: E402


def test_stage_times_from_the_events():
    ev = "\n".join([
        "Some text the tool printed",
        json.dumps({"event": "stage_done", "stage": "scan", "seconds": 1.5}),
        json.dumps({"event": "stage_done", "stage": "process", "session": "a", "seconds": 10.0}),
        json.dumps({"event": "stage_done", "stage": "process", "session": "b", "seconds": 12.5}),
        json.dumps({"event": "stage_done", "stage": "finish"}),                 # no time: left out
        json.dumps({"event": "progress", "stage": "process", "seconds": 99}),
        "{not json",
    ])
    assert B.stage_times(ev) == {"scan": 1.5, "process": 22.5}


def test_the_same_code_flags_nothing():
    a = {"stack": [10.0, 10.4, 9.9], "finish": [5.0, 5.2, 5.1], B.WHOLE: [16.0, 16.5, 15.8]}
    b = {"stack": [10.2, 9.8, 10.5], "finish": [5.3, 5.0, 5.1], B.WHOLE: [16.2, 15.9, 16.6]}
    assert not any(r["slower"] for r in B.compare(a, b))


def test_a_delay_in_one_step_is_flagged_there():
    a = {"stack": [10.0, 10.4, 9.9], "finish": [5.0, 5.2, 5.1]}
    b = {"stack": [13.1, 13.4, 12.9], "finish": [5.1, 5.0, 5.2]}
    rows = {r["step"]: r for r in B.compare(a, b)}
    assert rows["stack"]["slower"] and not rows["finish"]["slower"]
    assert rows["stack"]["change_s"] == 3.1 and rows["stack"]["change_pct"] == 31.0


def test_a_change_within_the_spread_or_too_small_is_not_flagged():
    noisy = B.compare({"s": [10.0, 14.0, 12.0]}, {"s": [13.0, 13.5, 13.2]})
    tiny = B.compare({"s": [0.10, 0.10, 0.11]}, {"s": [0.40, 0.41, 0.40]})
    assert not noisy[0]["slower"] and not tiny[0]["slower"]


def test_a_step_at_one_version_only():
    rows = B.compare({"scan": [1.0]}, {"scan": [1.0], "new": [2.0]})
    assert {"step": "new", "note": "only at b"} in rows


def test_the_table_and_the_computer():
    text = B.table("planet", B.compare({"scan": [1.0, 1.1]}, {"scan": [9.0, 9.2]}))
    assert "SLOWER" in text and "scan" in text
    m = B.machine(2)
    assert m["workers"] == 2 and m["cores"] and "system" in m


def test_bad_input_is_exit_2():
    assert B.main(["--a", "HEAD", "--only", "nothing"]) == 2


def test_graphics_times_one_version_with_the_setting_off_and_on(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(B, "run_once", lambda co, tool, lib, gear, workers, timeout, more=None: ran.append((co.label, more)) or {"stack": 1.0})
    a = B._parser().parse_args(["--graphics", "--repeat", "1"])
    B.time_both([type("C", (), {"label": x})() for x in "ab"], "deep-sky", "deepskyproc", None, None, a)
    assert {x: m for x, m in ran} == {"a": ["--set", "stack.graphics_card=off"], "b": ["--set", "stack.graphics_card=auto"]}
    assert B.main(["--graphics", "--a", "v1.9.0"]) == 2 and B.main(["--graphics", "--only", "planet"]) == 2 and B.main([]) == 2
    assert "--graphics" in capsys.readouterr().out

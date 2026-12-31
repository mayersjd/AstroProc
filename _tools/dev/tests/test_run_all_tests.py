"""The test runner's own output (run_all_tests.py)."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    import run_all_tests

    return run_all_tests


def test_a_failed_check_is_named_however_far_up_it_is(runner, tmp_path, capsys):
    """A script that fails its third check of a hundred: the step's output names that check, once, and still ends
    with the script's last lines (#1111)."""
    script = tmp_path / "long_check.py"
    script.write_text(
        "for i in range(100):\n    print(('FAIL ' if i == 2 else 'ok   ') + f'check {i}')\n"
        "print('FAILED: 1')\nraise SystemExit(1)\n", encoding="utf-8")
    result = runner._run_one("dev", "long", [sys.executable], [str(script)], tmp_path, tmp_path / "log.txt", None)
    out = [ln.strip() for ln in capsys.readouterr().out.splitlines()]
    assert result[2] == "FAILED"
    assert out.count("FAIL check 2") == 1 and out[-1] == "FAILED: 1"
    assert "ok   check 99" in out and "ok   check 50" not in out


def test_only_lines_that_name_a_failure_are_added(runner):
    ok = [f"ok   check {i}" for i in range(40)]
    lines = ["  FAIL  indented", "FAILED tests/test_a.py::test_b - boom", "FAILURES are listed below", *ok]
    assert runner.failure_lines("\n".join(lines)) == [*lines[:2], "...", *ok[-25:]]
    assert runner.failure_lines("\n".join(ok)) == ok[-25:]                      # nothing named: the end alone
    assert runner.failure_lines("FAIL a\nFAILED: 1") == ["FAIL a", "FAILED: 1"]    # short: each line once


def test_a_character_the_output_cannot_show_does_not_stop_the_run(tmp_path):
    """As on Windows with the output in a file: cp1252 has no arrow (#1116)."""
    (tmp_path / "dev").mkdir()
    script = tmp_path / "arrow_check.py"
    script.write_text("print('FAIL a \\u2192 b')\nraise SystemExit(1)\n", encoding="utf-8")
    code = (f"import sys; sys.path.insert(0, {str(TOOLS)!r}); import run_all_tests as r; from pathlib import Path\n"
            f"r.HERE = Path({str(tmp_path)!r})                      # (its logs)\n"
            f"r.SUITES[:] = [('dev', 'dev', [('arrow', [{str(script)!r}], False, False)])]\n"
            f"r.main(['--python', sys.executable])\n")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, cwd=tmp_path,
                       env=dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0"))
    assert b"FAIL a ? b" in p.stdout and b"did not pass" in p.stdout, (p.stdout, p.stderr)


def test_a_test_for_another_system_is_not_a_missing_part(runner):
    """Skips whose reason starts "platform:" don't count; every other skip still does (#1429)."""
    platform = ("SKIPPED [6] tests\\test_handback.py:23: platform: Windows hands results back through the pipe\n"
                "SKIPPED [1] tests/test_uninstall.py:115: platform: a symbolic link\n")
    assert runner.skips_in(platform + "120 passed, 7 skipped in 3.0s\n") == []
    assert runner.skips_in("ok   a\nSKIP: platform: only different on Linux\nALL OK\n") == []          # a check script's (#1600)
    assert runner.skips_in("SKIP: PySide6 is not installed\nSKIP: platform: Linux\n") == ["PySide6 is not installed"]
    other = "SKIPPED [2] tests/test_x.py:9: could not import 'rawpy': No module named 'rawpy'\n"
    assert runner.skips_in(platform + other + "120 passed, 9 skipped in 3.0s\n") == [
        "2 pytest tests skipped (pytest -rs says why)"]


HANGS = """import subprocess, sys, time
print("ok   the first part")
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)  # helper"])
open(sys.argv[1], "w").write(str(p.pid))
time.sleep(120)
"""


def _runs(runner, pid):
    return any(r[0] == pid and "<defunct>" not in r[3] for r in runner._processes())


def test_a_step_that_does_not_end_is_stopped(runner, tmp_path, capsys, monkeypatch):
    """It fails, what it had printed is kept, what was running is named, and nothing of it goes on (#1590)."""
    monkeypatch.setenv("COLUMNS", "30")                 # ps cuts its lines to this if it may
    script, pid = tmp_path / "hang_check.py", tmp_path / "pid.txt"
    script.write_text(HANGS, encoding="utf-8")
    t0 = time.time()
    result = runner._run_one("dev", "hangs", [sys.executable], [str(script), str(pid)], tmp_path, tmp_path / "log.txt", None, 0.1)
    assert time.time() - t0 < 100
    assert result[2] == "FAILED" and result[3].startswith("FAIL  not ended after 0.1 minutes")
    log = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert "ok   the first part" in log and "# helper" in log and log.rstrip().endswith("[exit 1]")
    assert "ok   the first part" in capsys.readouterr().out
    assert not _runs(runner, int(pid.read_text()))


def test_a_step_ends_with_itself_not_with_what_it_left_running(runner, tmp_path):
    """A helper left behind keeps the step's output open: that is no reason to wait for it (#1590)."""
    script = tmp_path / "leaves_check.py"
    script.write_text("import subprocess, sys\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                      "print('ALL OK')\n", encoding="utf-8")
    code, out, secs = runner.run_step([sys.executable], [str(script)], tmp_path, tmp_path / "log.txt", None, 1.0)
    assert code == 0 and out == "ALL OK\n" and secs < 50


def test_each_steps_output_is_its_own(runner, tmp_path):
    """Steps share a suite's log, and each reads only what it wrote."""
    log = tmp_path / "log.txt"
    said = [runner.run_step([sys.executable], ["-c", f"print('step {i} \u2192')"], tmp_path, log,
                            dict(os.environ, PYTHONUTF8="1"))[1] for i in (1, 2)]
    assert said == ["step 1 \u2192\n", "step 2 \u2192\n"]
    text = log.read_text(encoding="utf-8")
    assert text.count("[exit 0]") == 2 and text.index("step 1 \u2192") < text.index("[exit 0]") < text.rindex("step 2 \u2192")


def test_a_number_given_out_again_is_nobodys_child(runner, monkeypatch):
    """On Windows a program whose parent has ended keeps that parent's number, which a test may have now."""
    monkeypatch.setattr(runner, "_processes", lambda: [
        (10, 1, 500.0, "python hang_check.py"), (11, 10, 501.0, "python helper"), (12, 11, 502.0, "python helper's"),
        (20, 10, 30.0, "somebody else's program"), (21, 20, 40.0, "and what that started")])
    assert [r[0] for r in runner._family(10)] == [10, 11, 12]
    assert runner._family(99) == []

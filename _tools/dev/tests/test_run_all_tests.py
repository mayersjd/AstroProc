"""The test runner's own output (run_all_tests.py)."""

import os
import subprocess
import sys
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

"""The test runner's own output (run_all_tests.py)."""

import os
import re
import stat
import subprocess
import sys
import tempfile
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


@pytest.mark.skipif(os.name == "nt", reason="platform: Windows ends a program with an exit code, not with a signal")
def test_a_step_that_the_system_ended_says_so(runner, tmp_path, capsys):
    """Its own last line reads like a result: a check that the memory ran out for looked like one that failed (#1777)."""
    script = tmp_path / "large_check.py"
    script.write_text("import os, signal\nprint('ring: 3 frames stacked', flush=True)\nos.kill(os.getpid(), signal.SIGKILL)\n", encoding="utf-8")
    *_, status, detail, _secs = runner._run_one("dev", "x", [sys.executable], [str(script)], tmp_path, tmp_path / "x.log", None)
    assert status == "FAILED" and "SIGKILL" in detail and "out of memory" in detail
    assert "ring: 3 frames stacked" in capsys.readouterr().out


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


LEAVES = """import os, stat, sys, tempfile
d = tempfile.mkdtemp(prefix="left_")
p = os.path.join(d, "read only.txt")
open(p, "w").write("x")
os.chmod(p, stat.S_IREAD)
open(sys.argv[1], "w").write(d)
sys.exit(int(sys.argv[2]))
"""


@pytest.mark.parametrize("code", [0, 1])
def test_a_steps_temporary_files_go_when_it_passed(runner, tmp_path, monkeypatch, capsys, code):
    """What a test leaves in the temporary folder is removed, read-only files too, and kept when it failed (#1601)."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    script, where = tmp_path / "leaves_check.py", tmp_path / "where.txt"
    script.write_text(LEAVES, encoding="utf-8")
    runner._run_one("dev", "leaves", [sys.executable], [str(script), str(where), str(code)], tmp_path, tmp_path / "log.txt", None)
    left = Path(where.read_text())
    assert left.parent.parent == tmp_path and left.parent.name.startswith(runner.TEMP_PREFIX)
    assert left.exists() == left.parent.exists() == bool(code)
    assert (f"kept for a week: {left.parent}" in capsys.readouterr().out) == bool(code)
    assert runner._remove(left.parent) and not left.parent.exists()


def test_removing_a_folder_leaves_what_its_links_lead_to(runner, tmp_path):
    outside, folder = tmp_path / "outside", tmp_path / "t"
    outside.mkdir()
    (outside / "mine.txt").write_text("mine", encoding="utf-8")
    (folder / "sub").mkdir(parents=True)
    os.chmod(outside / "mine.txt", stat.S_IREAD)
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "sub" / "link"), str(outside)], check=True, capture_output=True)
    else:
        (folder / "sub" / "link").symlink_to(outside, target_is_directory=True)
        (folder / "sub" / "file").symlink_to(outside / "mine.txt")
        os.chmod(folder / "sub", 0o500)                                  # nothing can be removed from it as it is
    assert runner._remove(folder)
    assert (outside / "mine.txt").read_text(encoding="utf-8") == "mine"
    assert not os.stat(outside / "mine.txt").st_mode & stat.S_IWRITE


def test_only_old_folders_of_steps_go_at_the_start(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, new, other = (tmp_path / n for n in (runner.TEMP_PREFIX + "old", runner.TEMP_PREFIX + "new", "somebody else's"))
    for f in (old, new, other):
        f.mkdir()
    for f in (old, other):
        os.utime(f, (time.time() - 8 * 86400,) * 2)
    runner.remove_old_folders()
    assert not old.exists() and new.exists() and other.exists()


ASKS = """import sys, time, urllib.request
def ask(url):
    try:
        return urllib.request.urlopen(url, timeout=30).status
    except OSError as e:
        return "failed"
t = time.time()
print(ask("http://example.com/"), ask("https://example.com/"), ask(sys.argv[1]), "quick" if time.time() - t < 20 else "slow")
"""


def test_a_step_reaches_this_computer_and_no_website(runner, tmp_path, monkeypatch):
    """Whatever proxy this computer has: a request to a website fails at once, one to a test's own server doesn't (#1631)."""
    import http.server
    import threading
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = tmp_path / "asks_check.py"
        script.write_text(ASKS, encoding="utf-8")
        code, out, _ = runner.run_step([sys.executable], [str(script), f"http://127.0.0.1:{server.server_port}/"], tmp_path,
                                       tmp_path / "log.txt", runner._test_env(tmp_path, quick=True), 2.0)
    finally:
        server.shutdown()
    assert code == 0 and out.splitlines()[-1] == "failed failed 200 quick", out


SAYS = """import os, sys, time
where, name, secs = sys.argv[1:4]
print("this is", name)
open(os.path.join(where, name + ".began"), "w").write(str(time.time()))
time.sleep(float(secs))
open(os.path.join(where, name + ".ended"), "w").write(str(time.time()))
print("processors", os.cpu_count())
"""


def _suites(runner, monkeypatch, tmp_path, *steps):
    """The runner with one made-up suite, whose steps are (label, seconds, slow)."""
    (tmp_path / "dev").mkdir()
    script = tmp_path / "says_check.py"
    script.write_text(SAYS, encoding="utf-8")
    monkeypatch.setattr(runner, "HERE", tmp_path)
    monkeypatch.setattr(runner, "SUITES", [("dev", "dev", [
        (label, [str(script), str(tmp_path), label, str(secs)], False, slow) for label, secs, slow in steps])])
    monkeypatch.setattr(runner, "SECONDS", {("dev", label): secs for label, secs, _ in steps})
    monkeypatch.setattr(runner, "_step_back", lambda: None)             # (this process goes on testing)


def _time(tmp_path, what):
    return float((tmp_path / what).read_text())


def test_steps_run_side_by_side(runner, tmp_path, monkeypatch, capsys):
    """Three at a time: the longest first, the results in the listed order, each output whole in the suite's log."""
    _suites(runner, monkeypatch, tmp_path, ("a", 0.1, False), ("b", 4, False), ("c", 3, False), ("d", 2, False))
    monkeypatch.setattr(runner, "_this_computer", lambda: (3, 100.0))
    assert runner.main(["--python", sys.executable]) == 0
    began, ended = ({n: _time(tmp_path, f"{n}.{w}") for n in "abcd"} for w in ("began", "ended"))
    assert max(began[n] for n in "bcd") < min(ended[n] for n in "bcd"), "the three longest at the same time"
    assert began["a"] > min(ended[n] for n in "bcd"), "the shortest waits for a free thread"
    table = capsys.readouterr().out.split("-" * 72)[1]
    assert re.findall(r"^dev +(\w) +(\w+)", table, re.M) == [(n, "passed") for n in "abcd"]
    logs = list((tmp_path / "_test_logs").rglob("*.log"))
    assert [f.name for f in logs] == ["dev.log"]
    parts = logs[0].read_text(encoding="utf-8").split("[exit 0]")
    assert sorted(re.search(r"^this is (\w)$", p, re.M)[1] for p in parts[:-1]) == list("abcd")
    if sys.version_info >= (3, 13):
        assert all("\nprocessors 2\n" in p for p in parts[:-1]), "a step's tools don't take the whole computer"


def test_one_step_at_a_time_when_asked(runner, tmp_path, monkeypatch, capsys):
    _suites(runner, monkeypatch, tmp_path, ("a", 0.1, False), ("b", 0.5, False), ("c", 0.3, False))
    assert runner.main(["--python", sys.executable, "--jobs", "1"]) == 0
    assert _time(tmp_path, "a.ended") <= _time(tmp_path, "b.began") and _time(tmp_path, "b.ended") <= _time(tmp_path, "c.began")
    assert "side by side" not in capsys.readouterr().out


def test_slow_steps_wait_for_memory(runner, tmp_path, monkeypatch):
    """Threads for all, memory for one slow step: they take turns, and the quick one runs beside them."""
    _suites(runner, monkeypatch, tmp_path, ("a", 1.5, True), ("b", 1.4, True), ("c", 1, False))
    monkeypatch.setattr(runner, "_this_computer", lambda: (16, 5.0))
    assert runner.main(["--python", sys.executable]) == 0
    assert _time(tmp_path, "b.began") >= _time(tmp_path, "a.ended") and _time(tmp_path, "c.began") < _time(tmp_path, "a.ended")


def test_a_step_larger_than_the_computer_runs_alone(runner):
    room = runner._Room(2, 1.0)
    assert room.take(1, 9.0) and not room.take(1, 0.1)
    room.give(1, 9.0)
    assert room.take(2, 0.1) and not room.take(1, 0.1)


@pytest.mark.parametrize("cores", [1, 2, 4, 28, 60])
def test_pytest_leaves_threads_for_other_steps(runner, cores):
    step = runner.Step(0, "dev", "x", [], [], Path(), False, True)
    n, memory = runner.need(step, cores)
    assert 1 <= n <= 8 and (n <= cores // 2 or cores == 1) and memory > 0


@pytest.mark.skipif(os.name == "nt", reason="platform: Windows has no way to send Ctrl+C to one program alone")
def test_ctrl_c_ends_every_step(runner, tmp_path):
    import signal
    (tmp_path / "dev").mkdir()
    script = tmp_path / "says_check.py"
    script.write_text(SAYS, encoding="utf-8")
    code = (f"import sys; sys.path.insert(0, {str(TOOLS)!r}); import run_all_tests as r; from pathlib import Path\n"
            f"r.HERE = Path({str(tmp_path)!r}); r._this_computer = lambda: (2, 9.0)\n"
            f"r.SUITES[:] = [('dev', 'dev', [(n, [{str(script)!r}, {str(tmp_path)!r}, n, '60'], False, False) for n in 'ab'])]\n"
            f"r.main(['--python', sys.executable])\n")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while not all((tmp_path / f"{n}.began").exists() for n in "ab"):
        assert time.time() - t0 < 60 and p.poll() is None
        time.sleep(0.1)
    p.send_signal(signal.SIGINT)
    assert p.wait(timeout=30) != 0
    assert not [r for r in runner._processes() if str(script) in r[3] and "<defunct>" not in r[3]]


@pytest.mark.parametrize("options, ran", [(["--quick"], "a"), (["--quick", "--thorough"], "ab"), ([], "abc")])
def test_how_much_runs(runner, tmp_path, monkeypatch, options, ran):
    """--quick leaves out the slow steps and those in THOROUGH, --thorough takes the latter in again."""
    _suites(runner, monkeypatch, tmp_path, ("a", 0, False), ("b", 0, False), ("c", 0, True))
    monkeypatch.setattr(runner, "THOROUGH", {("dev", "b")})
    assert runner.main(["--python", sys.executable, *options]) == 0
    assert "".join(n for n in "abc" if (tmp_path / f"{n}.ended").exists()) == ran


@pytest.mark.parametrize("options, count", [(["--quick"], 1), (["--quick", "--thorough"], 2), ([], 2)])
def test_marked_tests_wait_for_thorough(runner, tmp_path, monkeypatch, capsys, options, count):
    (tmp_path / "dev" / "tests").mkdir(parents=True)
    (tmp_path / "dev" / "tests" / "test_x.py").write_text(
        "import pytest\ndef test_a(): pass\n@pytest.mark.thorough\ndef test_b(): pass\n", encoding="utf-8")
    monkeypatch.setattr(runner, "HERE", tmp_path)
    monkeypatch.setattr(runner, "SUITES", [("dev", "dev", [("tests", ["-m", "pytest", "-q", "tests"], True, False)])])
    monkeypatch.setattr(runner, "_step_back", lambda: None)
    assert runner.main(["--python", sys.executable, *options]) == 0             # (left out isn't INCOMPLETE)
    assert f"{count} passed" in capsys.readouterr().out


def test_every_thorough_step_exists(runner):
    assert runner.THOROUGH <= {(name, st[0]) for name, _, steps in runner.SUITES for st in steps if not st[3]}

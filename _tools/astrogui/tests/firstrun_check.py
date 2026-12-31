"""The first-run check (`AstroProc --first-run-check`, #1274), with real Qt (offscreen) and a fake tool: it sets the
tools up with the one-click setup, takes the tour with a screenshot of each step, runs the sample from the tour's
last step, keeps the logs and a screenshot of each tab, and fails on a warning that the expected list doesn't
have, or on a tool that isn't ready.

    python tests/firstrun_check.py

The real check runs on GitHub's Windows runner (.github/workflows/first-run.yml) with the seven real tools.
Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError as e:
    print("SKIP: PySide6 is not installed (%s)" % e)
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)

from astrogui import firstrun  # noqa: E402
from astrogui.core import realsample  # noqa: E402
from astrogui.core import tour as tour_core  # noqa: E402

# -- the warnings in a run's log
log = "\n".join([
    "== stack",
    "@ " + json.dumps({"event": "message", "level": "warning", "message": "no flats", "items": ["night 1"]}),
    "@ " + json.dumps({"event": "message", "level": "info", "message": "a warning-free line"}),
    "! C:\\x\\stack.py:12: RuntimeWarning: invalid value encountered in divide",
    "! nothing to see",
    "not a warning: the word warning alone outside stderr",
])
w = firstrun.log_warnings(log)
check(w == ["no flats - night 1", "C:\\x\\stack.py:12: RuntimeWarning: invalid value encountered in divide"],
      f"a run's warnings: the tools' warning events with their items, and Python's on stderr ({w})")
exp_file = Path(tempfile.mkdtemp()) / "expected.txt"
exp_file.write_text("# a comment\n\n^no flats\n", encoding="utf-8")
exp = firstrun.read_expected(exp_file)
check(len(exp) == 1 and firstrun.unexpected(w, exp) == [w[1]], "a warning on the expected list passes, others don't")
check(firstrun.read_expected(exp_file.with_name("none.txt")) == [], "no list: no warning is expected")

# -- a tools folder as a download has it: a fake tool, the one-click setup, and the sample's maker
lib = Path(tempfile.mkdtemp(prefix="dl_")) / "AstroProc download"
tools = lib / "_tools"
tools.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc")
(tools / "setup_all.py").write_text("# the real one sets up every tool\n")
venv_bin = "Scripts" if os.name == "nt" else "bin"
(tools / "setup_uv.sh").write_text(
    "#!/bin/sh\necho 'setting up fakeproc'\n"
    f"mkdir -p fakeproc/.venv/{venv_bin}\n"
    f"ln -sf '{sys.executable}' fakeproc/.venv/{venv_bin}/python\n")
sample = tools / "sample_data"
sample.mkdir()
(sample / tour_core.MAKER).write_text(
    "import sys, pathlib\nout = pathlib.Path(sys.argv[sys.argv.index('--out') + 1])\n"
    "(out / 'Fake' / 'Lights').mkdir(parents=True, exist_ok=True)\nprint('made the sample')\n")
(sample / "sample_gear.json").write_text("{}")
(sample / "sample_site.json").write_text("{}")
# and one set of real photos (#1540), with a stand-in for its download
(sample / "real_samples.json").write_text(json.dumps({"sets": [{
    "id": "fake-1", "title": "A fake", "tool": "fakeproc", "about": "Nothing.", "url": realsample.R.FROM + "sample-photos-1/fake-1.zip", "size": 9,
    "sha256": "0" * 64, "unpacked": 9, "results": 9, "minutes": 1, "credit": "Ann Example", "licence": "CC BY 4.0", "licence_url": "https://x"}]}))


def fake_get(s, base, *a):
    out = realsample.library(base, s)
    (out / "Fake" / "Lights").mkdir(parents=True, exist_ok=True)
    return out


realsample.get = fake_get
(tools / "dev").mkdir()
(Path(tools / firstrun.EXPECTED_FILE)).write_text("# nothing expected yet\n", encoding="utf-8")

home = Path(tempfile.mkdtemp(prefix="astroproc_home_"))
os.environ["ASTROPROC_HOME"] = str(home)
(home / "settings.json").write_text(json.dumps({"tools_dir": str(tools)}))
firstrun.EXPECTED_TOOLS = ("fakeproc",)
tour_core.SAMPLE_TOOLS = ("fakeproc",)
firstrun.SETUP_MINUTES = 2
firstrun.SAMPLE_MINUTES = 2
firstrun.READY_MINUTES = 0.1          # the missing-tool case waits this long for nothing
firstrun.SETTLE_S = 0.05

# as in a download: the window asks at its start whether to set the tools up (a modal question); the check must
# not wait for a click on it
import astrogui.ui.main_window as _mw  # noqa: E402

_mw.offer_setup_all = lambda tools, tools_dir, frozen=None: _mw.jobs_mod.tools_without_venv(tools)

if os.name == "nt":
    print("SKIP the whole run on Windows: the fake one-click setup is a shell script")
else:
    out = Path(tempfile.mkdtemp(prefix="firstrun_")) / "out"
    rc = firstrun.run(["--first-run-check", str(out)])
    report = (out / "report.txt").read_text(encoding="utf-8") if (out / "report.txt").exists() else ""
    print("     " + report.replace("\n", "\n     ").rstrip())
    check("set up: done" in report and "ready: all 1 tools" in report, "Set up all tools ran and left the tool ready")
    check((tools / "fakeproc" / ".venv").is_dir(), "with the one-click setup")
    check("sample: done" in report, "the tour's Try the sample ran the synthetic sample")
    check("real: done" in report and "real warnings" in report, "and before it the first set of real photos")
    check(rc == 1 and "FAIL: a warning not known to be expected: no flats" in report,
          "a warning the list doesn't have fails the check")
    shots = sorted(p.name for p in (out / "screenshots").glob("*.png"))
    check(len([s for s in shots if s.startswith("tour-")]) == len(tour_core.STEPS), f"a screenshot of each tour step ({shots})")
    check({"01-first-start.png", "02-after-setup.png", "03-after-sample.png"} <= set(shots)
          and {"try-real.png", "03-after-real.png", "try-sample.png"} <= set(shots)
          and len([s for s in shots if s.startswith("tab-")]) == 8, "and of the start, the set-up, the sample and each tab")
    check((out / "logs" / "setup-all.txt").read_text(encoding="utf-8").count("setting up fakeproc") == 1
          and "no flats" in (out / "logs" / "sample.txt").read_text(encoding="utf-8"), "every run's log is kept")

    # the warning on the list, and the tools already set up: it passes
    (tools / firstrun.EXPECTED_FILE).write_text("# the fake tool always says this\n^no flats\n", encoding="utf-8")
    out2 = out.with_name("out2")
    rc = firstrun.run(["--first-run-check", str(out2)])
    report = (out2 / "report.txt").read_text(encoding="utf-8")
    check(rc == 0 and "first-run check ok" in report and "every tool was set up already" in report,
          f"with the warning on the list it passes (exit code {rc})")

    # a tool that can't list the folder fails it: Guide me goes on without the list, so nothing else would show it (#1585)
    main = tools / "fakeproc" / "fakeproc" / "__main__.py"
    code = main.read_text(encoding="utf-8")
    main.write_text(code.replace('if a.command == "list":', 'if a.command == "list":\n        raise SystemExit("no list today")', 1), encoding="utf-8")
    out5 = out.with_name("out5")
    rc = firstrun.run(["--first-run-check", str(out5)])
    report = (out5 / "report.txt").read_text(encoding="utf-8")
    main.write_text(code, encoding="utf-8")
    check(rc == 1 and "it didn't say what is in the sample's folder" in report, "a list that fails, in Guide me, fails it")

    # a tool that isn't ready fails it
    firstrun.EXPECTED_TOOLS = ("fakeproc", "ghostproc")
    out3 = out.with_name("out3")
    rc = firstrun.run(["--first-run-check", str(out3)])
    report = (out3 / "report.txt").read_text(encoding="utf-8")
    check(rc == 1 and "not ready after Set up all tools: ghostproc" in report, "a tool missing after the set-up fails it")

    # a question the window asks that the check doesn't know is noted and answered with its default button
    from PySide6.QtCore import QTimer  # noqa: E402
    from PySide6.QtWidgets import QMessageBox as _QMB  # noqa: E402
    firstrun.EXPECTED_TOOLS = ("fakeproc",)
    asked = []

    def ask_something():
        box = _QMB(_QMB.Icon.Question, "Something new", "Shall I?", _QMB.StandardButton.Yes | _QMB.StandardButton.No)
        box.setDefaultButton(_QMB.StandardButton.No)
        asked.append(box)
        box.exec()
    QTimer.singleShot(1500, ask_something)
    out4 = out.with_name("out4")
    rc = firstrun.run(["--first-run-check", str(out4)])
    for _ in range(20):
        app.processEvents()
    report = (out4 / "report.txt").read_text(encoding="utf-8")
    noted = "a question: Something new: 'Shall I?', answered No" in report
    print(f"      asked: {len(asked)}, noted: {noted}, still open: {[b.isVisible() for b in asked]}, exit code: {rc}")
    check(bool(asked) and noted and not any(b.isVisible() for b in asked) and rc == 0,
          "a question nobody expected is noted, answered with its default button, and the check goes on")

print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)

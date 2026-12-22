#!/usr/bin/env python3
"""CPU and memory use of the running tool and its workers, in the status bar (#227).

    python tests/usage_check.py

The meter on a process tree of this test's own (Qt-free), then the whole window with real Qt (offscreen):
the fake tool runs a slow stage with two busy worker processes, the status bar shows their CPU and memory
while it runs, and nothing once it has finished. Prints SKIP and exits 0 when PySide6 or psutil isn't
installed.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    import psutil  # noqa: F401
except ImportError:
    print("SKIP: psutil is not installed")
    sys.exit(0)
try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import jobs, usage  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- the meter (Qt-free)
BUSY = "import time\nend = time.time() + 4\nwhile time.time() < end:\n    pass"
parent = subprocess.Popen([sys.executable, "-c", "import subprocess, sys\n"
                           f"ps = [subprocess.Popen([sys.executable, '-c', {BUSY!r}]) for _ in range(2)]\n"
                           "[p.wait() for p in ps]"])
meter = usage.UsageMeter()
check(usage.available(), "psutil is there")
check(meter.sample(None) is None, "no running tool: nothing to show")
time.sleep(1.0)
meter.sample(parent.pid)            # the first look starts the clock
time.sleep(1.0)
u = meter.sample(parent.pid)
check(u is not None and u.processes == 3, f"the tool and both its workers are counted ({u})")
check(u is not None and u.cpu * u.cores / 100 > 0.6, f"two busy workers' CPU is counted ({u and u.cpu:.0f} % of "
                                                    f"{u and u.cores} cores)")
check(u is not None and 0 <= u.cpu <= 100, "CPU is a share of the whole computer, at most 100 %")
check(u is not None and u.memory > 3 << 20, f"their memory is added up ({u and u.memory})")
check(u is not None and u.text().startswith("CPU ") and "Memory " in u.text(), f"the status bar's text ({u and u.text()})")
check(u is not None and "2 worker processes" in u.tooltip() and f"{u.cores} cores" in u.tooltip(),
      f"the tooltip names the workers and the cores ({u and u.tooltip()})")
parent.wait()
check(meter.sample(parent.pid) is None, "the process has ended: nothing to show")
one = usage.Usage(cpu=12.0, memory=1 << 30, processes=1, cores=8, total_memory=16 << 30)
check(one.tooltip().startswith("The running tool: 12 %") and "1.0 GB of its 16.0 GB" in one.tooltip(),
      f"a tool with no workers ({one.tooltip()})")
venv = Path(tempfile.mkdtemp(prefix="venv_")) / ".venv"
(venv / "Scripts").mkdir(parents=True)
(venv / "pyvenv.cfg").write_text("home = C:\\Python313\n")
launcher = str(venv / "Scripts" / "python.exe")
check(usage.is_helper("py.exe", "", 1) and not usage.is_helper("py.exe", "", 0),
      "Windows' Python launcher starting the tool isn't counted either")
check(usage.is_helper("conhost.exe") and usage.is_helper("python.exe", launcher, 1),
      "Windows' console host and a .venv's python.exe starting the real one aren't counted as workers")
check(not usage.is_helper("python.exe", launcher, 0) and not usage.is_helper("python.exe", launcher, 2)
      and not usage.is_helper("python.exe", r"C:\Python313\python.exe", 1) and not usage.is_helper("python3", "", 0),
      "a Python doing the work is")
real = [r"C:\Python313\python.exe", "-m", "fakeproc", "stack", "--root", "L"]
check(usage.is_helper("python.exe", r"C:\tools\python.exe", 1, [r"C:\tools\python.exe", *real[1:]], real)
      and usage.is_helper("py.exe", "", 1, ["py", "-3.13", *real[1:]], real),
      "a launcher starting the real Python with its own arguments isn't counted, wherever it lives (#850)")
check(not usage.is_helper("python.exe", r"C:\Python313\python.exe", 1, real,
                          [r"C:\Python313\python.exe", "-c", "import time"])
      and not usage.is_helper("python.exe", "", 1, real, [r"C:\Python313\python.exe"]),
      "a tool with one worker of its own is")
saved, usage.psutil = usage.psutil, None
check(not usage.available() and usage.UsageMeter().sample(os.getpid()) is None,
      "without psutil (an older setup) nothing is shown and nothing fails")
usage.psutil = saved

# ---------------------------------------------------------------- the window (real Qt)
app = QApplication.instance() or QApplication(sys.argv)


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


home = Path(os.environ["ASTROGUI_HOME"])
base = Path(tempfile.mkdtemp(prefix="usage_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
lib = base / "Library"
(lib / "night1").mkdir(parents=True)
(lib / "night1" / "a.raw").write_bytes(b"x" * 100)
(home / "settings.json").write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))
for n in ("question", "critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))

from astrogui.ui import main_window  # noqa: E402

main_window.USAGE_EVERY_MS = 300            # the test's run takes a few seconds
w = main_window.MainWindow()
w.show()
check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")
check(w.usage_label.isHidden(), "before a run the status bar shows no use")

job = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "stack=4", "FAKEPROC_WORKERS": "2"})
w._run_requested(job, True)
check(wait(lambda: w.queue.running_job is job, 30), "the run starts")
seen = []
trees = []
ended = []           # the runs whose end the window has dealt with, a moment after running_job clears (#881)
w.queue.job_finished.connect(ended.append)


def busy_shown():
    if w.usage_label.isVisible() and "worker process" in w.usage_label.toolTip() and not trees:
        trees.append(tree_names())       # what was running when the use was first shown, if the check fails
    if (w.usage_label.isVisible() and "2 worker processes" in w.usage_label.toolTip()
            and not w.usage_label.text().startswith("CPU 0 %")):
        seen.append((w.usage_label.text(), w.usage_label.toolTip()))
        return True
    return False


def tree_names() -> str:
    """The running tool's processes, to say what was counted when the check fails."""
    try:
        import psutil
        root = psutil.Process(w._running_pid())
        return ", ".join(f"{p.name()} {p.cmdline()[1:3]}" for p in [root, *root.children(recursive=True)])
    except Exception as e:   # noqa: BLE001
        return f"? {e}"


check(wait(busy_shown, 30), f"during the slow stage the status bar shows the CPU and memory of the tool and its 2 workers "
                            f"({seen[-1] if seen else w.usage_label.toolTip() + '; ' + (trees[0] if trees else tree_names())})")
check(bool(seen) and seen[-1][0].startswith("CPU ") and "Memory" in seen[-1][0], "as CPU and memory")
check(w.usage_timer.isActive() and w.usage_timer.interval() == 300, "updated every few seconds")
check(wait(lambda: job in ended, 60) and job.status == "done",
      f"the run finishes ({job.status})")
check(wait(lambda: w.usage_label.isHidden(), 5), "after the run the use is gone from the status bar")
check(not w.usage_timer.isActive(), "and nothing is measured between runs")

w.close()
if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nALL CHECKS PASSED")

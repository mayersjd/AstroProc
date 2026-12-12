#!/usr/bin/env python3
"""The duplicate-run guard: a run with the same inputs, settings and versions as an earlier one asks first (#224).

    python tests/duplicate_check.py

With real Qt (offscreen) and the fake tool: a run is fingerprinted when it starts, what changes the fingerprint
and what doesn't, and the "Same run again?" question when the same run is queued again (No queues nothing and
shows the earlier results; Yes queues it). Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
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
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


from astrogui.core import bundle, fingerprint, jobs  # noqa: E402

home = Path(os.environ["ASTROGUI_HOME"])
base = Path(tempfile.mkdtemp(prefix="dup_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
lib = base / "Library"
(lib / "night1").mkdir(parents=True)
(lib / "night1" / "a.raw").write_bytes(b"x" * 100)
(home / "settings.json").write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

ASKED = []
ANSWER = {"r": QMessageBox.StandardButton.No}
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append((a[1], a[2])) or ANSWER["r"])
for n in ("critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from astrogui.ui.main_window import MainWindow  # noqa: E402


def asked():
    return [t for title, t in ASKED if title == "Same run again?"]


def job(**kw):
    kw.setdefault("config", {"stack": {"sigma": 2.5}})
    return jobs.Job(tool="fakeproc", root=str(lib), **kw)


w = MainWindow()
w.show()
check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")
tool = w.tools["fakeproc"]
core = bundle.astrocore_version(Path(tool.folder).parent)


def run(j):
    """Queue it through the window (the guard asks first) and run it to the end."""
    w._run_requested(j, True)
    wait(lambda: w.queue.running_job is None and j.status not in ("queued", "running"), 60)
    return j


# ---------------------------------------------------------------- the first run: fingerprinted, nothing asked
first = run(job())
folder = fingerprint._folder(first)
check(first.status == "done" and first.run_key and first.fingerprint, "a run is fingerprinted when it starts")
check(not asked(), "a first run isn't asked about")
check(folder is not None, f"the fake run has a results folder ({first.sessions} {first.outputs})")


def saved():
    """The first run as queue.json has it (saved when the run's end reaches the window, a moment after its
    status changes)."""
    try:
        return {d["id"]: d for d in json.loads((home / "queue.json").read_text())}.get(first.id, {})
    except (OSError, ValueError):
        return {}


check(wait(lambda: saved().get("fingerprint") == first.fingerprint and saved().get("run_key") == first.run_key, 30),
      "the fingerprint is kept with the run in the queue's history")
again = first.again()
check(not again.fingerprint and not again.run_key, "Run again starts with no fingerprint (it is made when it starts)")


# ---------------------------------------------------------------- what matches (Qt-free core)
def match(j, earlier=None, version=None, core_version=None):
    return fingerprint.earlier_match(j, [first] if earlier is None else earlier,
                                     tool.version if version is None else version,
                                     core if core_version is None else core_version)


hit = match(job())
check(hit is not None and hit[0] is first and hit[1] == folder,
      "the same inputs, settings and versions match the earlier run, with its folder")
check(match(job(workers=3, review=True, profile="Other", title="x")) is not None,
      "choices that don't change results (workers, review, the profile's name, the title) still match")
check(match(job(config={"stack": {"sigma": 3.0}})) is None, "another setting: no match")
check(match(job(options={"--only": "M31"})) is None, "another option: no match")
check(match(job(start_stage="stack")) is None, "another start stage: no match")
check(match(job(), version="99.0") is None, "another tool version: no match")
check(match(job(), core_version="0.0.1") is None, "another astrocore version: no match")
(lib / "night1" / "b.raw").write_bytes(b"y" * 10)
check(match(job()) is None, "a new file in the folder: no match")
(lib / "night1" / "b.raw").unlink()
check(match(job()) is not None, "the folder as it was again: a match")
a = lib / "night1" / "a.raw"
old_t = a.stat().st_mtime
os.utime(a, (old_t + 100, old_t + 100))
check(match(job()) is None, "a file changed since (newer): no match")
os.utime(a, (old_t, old_t))
failed = jobs.Job.from_dict({**first.to_dict(), "status": "failed"})
check(match(job(), [failed]) is None, "only a finished run counts, not a failed one")
check(fingerprint.fingerprint(job(), tool.version, core, None) == "", "a folder that couldn't be measured: no fingerprint")

# ---------------------------------------------------------------- the question
ASKED.clear()
ANSWER["r"] = QMessageBox.StandardButton.No
before = list(w.queue.jobs)
w._run_requested(job(), False)
text = asked()[0] if asked() else ""
check("same inputs, settings and versions" in text and folder in text and "No: nothing is queued" in text,
      f"queuing the same run again asks first, and names the earlier run's folder ({text!r})")
check(w.queue.jobs == before, "No: nothing is queued")
check(w.tabs.currentWidget() is w.results_panel and w.results_panel.folder is not None
      and str(w.results_panel.folder) == folder, "and the Results tab shows the earlier run")

ASKED.clear()
ANSWER["r"] = QMessageBox.StandardButton.Yes
second = job()
w._run_requested(second, False)
check(asked() and second in w.queue.queued(), "Yes: it is queued all the same")
w.queue.remove(second) if hasattr(w.queue, "remove") else w.queue.jobs.remove(second)

ASKED.clear()
w._run_requested(job(config={"stack": {"sigma": 1.5}}), False)
check(not asked(), "a run with other settings isn't asked about")
ASKED.clear()
w._run_requested(job(overwrite=True), False)
check(not asked(), "nor one with Overwrite, which means to run it again")

shutil.rmtree(folder)
ASKED.clear()
w._run_requested(job(), False)
check(not asked(), "nor one whose earlier results are gone")

w.queue.jobs = [j for j in w.queue.jobs if j.status != "queued"]
w.close()

if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nALL OK")

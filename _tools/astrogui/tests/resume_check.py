#!/usr/bin/env python3
"""After quitting mid-run, the next start offers to run the stopped run again and carry on with the queue (#217).

    python tests/resume_check.py

With real Qt (offscreen) and the fake tool: a queue is quit while a run is running, the window is opened again,
and the offer is answered No, then Yes. Also a run found still running at a start (AstroProc stopped without
quitting), and a quit with nothing running. Prints SKIP and exits 0 when PySide6 isn't installed.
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


from astrogui.core import jobs  # noqa: E402
from astrogui.core.state import AppSettings, QueueStore  # noqa: E402

home = Path(os.environ["ASTROGUI_HOME"])
base = Path(tempfile.mkdtemp(prefix="resume_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
lib = base / "Library"
lib.mkdir()
(home / "settings.json").write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

ASKED = []
ANSWER = {"r": QMessageBox.StandardButton.Yes}
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append((a[1], a[2])) or ANSWER["r"])
for n in ("critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from astrogui.ui import main_window as main_window_mod  # noqa: E402
from astrogui.ui.main_window import MainWindow  # noqa: E402

# the offer's own buttons ("Run again" / "Not now", #486) come through common.ask_choice
main_window_mod.ask_choice = lambda _p, title, text, yes, no: (ASKED.append((title, text)) or ANSWER["r"]) == \
    QMessageBox.StandardButton.Yes and (yes, no) == ("Run again", "Not now")


def window():
    w = MainWindow()
    w.show()
    check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")
    return w


def offers():
    return [t for title, t in ASKED if title == "Pick up where you left off"]


# ---------------------------------------------------------------- quit while the queue runs
w = window()
check(not offers(), "a first start offers nothing")
slow = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "stack=30"})
rest = [jobs.Job(tool="fakeproc", root=str(lib)) for _ in range(2)]
for j in [slow] + rest:
    w.queue.add(j)
w.queue.start_queue()
check(wait(lambda: w.queue.running_job is slow, 30), "the queue runs its first run")
ASKED.clear()
w.close()
quit_q = [t for title, t in ASKED if title == "Quit AstroProc"]
check(quit_q and "offers to run it again" in quit_q[0], "quitting mid-run asks first, and says the run is offered again")
# the stopped run's end reaches the window only after it closed: it must not start the next one (#941)
wait(lambda: False, 3)
saved = AppSettings().get("resume_queue")
check(saved == {"job": slow.id, "queue": True}, f"the stopped run and the running queue are kept for the next start ({saved})")
st = {j.id: j.status for j in QueueStore().load()}
check(st[slow.id] == "cancelled" and all(st[j.id] == "queued" for j in rest),
      f"the stopped run is cancelled and the waiting runs stay queued ({st})")

# ---------------------------------------------------------------- the next start: Not now
ANSWER["r"] = QMessageBox.StandardButton.No
ASKED.clear()
w = window()
check(wait(lambda: offers(), 10), "the next start offers to pick up where it stopped")
text = offers()[0] if offers() else ""
check("Fake processing" in text and "2 more runs waiting" in text and "Run it again from the start" in text
      and "Not now: nothing starts" in text and "Run again in the Queue tab" in text, f"the offer names the stopped run and the waiting runs ({text!r})")
app.processEvents()
check(w.queue.running_job is None and not w.queue.auto and len(w.queue.queued()) == 2,
      "Not now: nothing runs, and the waiting runs stay queued")
check(AppSettings().get("resume_queue") is None, "the offer is made once, whatever the answer")
ASKED.clear()
check(not w.offer_resume() and not offers(), "asked once: not offered again")

# ---------------------------------------------------------------- Yes
w.app_settings.set("resume_queue", {"job": slow.id, "queue": True})
ANSWER["r"] = QMessageBox.StandardButton.Yes
check(w.offer_resume(), "Yes picks up where it stopped")
# (it is the current run a moment before it counts as running and no longer as waiting, #1646)
wait(lambda: w.queue.running_job is not None and w.queue.running_job.status == "running", 30)
again = w.queue.running_job
check(again is not None and len(w.queue.queued()) == 2 and again.id != slow.id and again.env == slow.env and w.queue.auto,
      "the stopped run runs again first, as a new run with the same choices, and the queue runs "
      f"({again and (again.id, again.env)}, it was {slow.id}; {len(w.queue.queued())} waiting)")
wait(lambda: getattr(w.queue.current, "proc", None) is not None, 30)   # a cancel before the tool starts is lost (#487)
w.queue.cancel_current()
check(wait(lambda: w.queue.running_job not in (None, again), 30), "then the queue carries on with the waiting runs")
check(wait(lambda: w.queue.running_job is None and not w.queue.queued(), 60), "and runs them all")
check(w.queue.resume_point() is None, "with nothing running, quitting leaves nothing to offer")
w.close()
check(AppSettings().get("resume_queue") is None, "so nothing is kept for the next start")

# ---------------------------------------------------------------- a run found running at a start (no quit)
q = json.loads((home / "queue.json").read_text())
lone = jobs.Job(tool="fakeproc", root=str(lib), status="running")
q.append(lone.to_dict())
(home / "queue.json").write_text(json.dumps(q))
ANSWER["r"] = QMessageBox.StandardButton.No
ASKED.clear()
w = window()
check(wait(lambda: offers(), 10), "a run left running (AstroProc stopped without quitting) is offered too")
text = offers()[0] if offers() else ""
check("was running." in text and "queue" not in text.split("\n\n")[1] and "waiting runs" not in text,
      f"on its own: the queue's state isn't known ({text!r})")
check(w.queue.job(lone.id).status == "cancelled" and w.queue.running_job is None, "and nothing runs on No")
w.close()

if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nALL OK")

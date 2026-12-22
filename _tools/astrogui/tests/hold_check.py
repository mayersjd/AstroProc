"""Pause and resume a running run, drag to reorder the queue, and start the queue at a set time (#235).

    python tests/hold_check.py

The clock arithmetic and the runner with a fake tool (paused part-way through a stage); the queue, the Queue
tab and the run's panel with real Qt (offscreen), skipped when PySide6 isn't installed.
"""
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import discovery, jobs, queuetime, runner, stagewatch  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- the start time
now = datetime(2026, 12, 13, 21, 0, 30)
check(queuetime.next_at(22, 30, now) == datetime(2026, 12, 13, 22, 30), "a time later today is today")
check(queuetime.next_at(6, 0, now) == datetime(2026, 12, 14, 6, 0), "a time already gone is tomorrow")
check(queuetime.next_at(21, 0, now) == datetime(2026, 12, 14, 21, 0), "this very minute, already begun: tomorrow")
check(queuetime.when_text(datetime(2026, 12, 13, 22, 30), now) == "today at 22:30"
      and queuetime.when_text(datetime(2026, 12, 14, 6, 0), now) == "tomorrow at 06:00"
      and queuetime.when_text(datetime(2026, 12, 20, 6, 0), now) == "2026-12-20 at 06:00", "the time in words")
check(not queuetime.due(None, now) and not queuetime.due(datetime(2026, 12, 13, 22, 30), now)
      and queuetime.due(datetime(2026, 12, 13, 20, 0), now), "due once the time has come (or gone, after a sleep)")
check(runner.held_text(40) == "40 s" and runner.held_text(720) == "12 min" and runner.held_text(3900) == "1 h 5 min"
      and runner.held_text(7200) == "2 h", "how long a pause was, in words")

# ---------------------------------------------------------------- pause a running run
base = Path(tempfile.mkdtemp(prefix="hold_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
fake = {t.name: t for t in discovery.discover(tools_dir, force=True)}["fakeproc"]
lib = base / "Library"
lib.mkdir()

HOLD = 1.2
job = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "stack=0.3"})
events, stamps = [], []
paused = threading.Event()


def on_event(ev):
    events.append(ev)
    stamps.append(time.monotonic())
    if ev.get("event") == "stage_start" and ev.get("stage") == "stack" and not paused.is_set():
        paused.set()
        check(jp.pause(), "Pause: the tool stops where it is")
        check(not jp.pause(), "a second Pause does nothing")


jp = runner.JobProcess(job, fake, on_event=on_event)
check(not jp.pause() and not jp.resume(), "nothing to pause before the run starts")
jp.start()
check(paused.wait(30), "the run reaches the stack stage")
n0, t0 = len(events), time.monotonic()
time.sleep(HOLD)
quiet = len(events) == n0
check(quiet and jp.held, f"while it is paused the tool sends nothing ({len(events) - n0} events)")
if runner.psutil is not None:
    try:
        st = runner.psutil.Process(jp.proc.pid).status()
        check(st == runner.psutil.STATUS_STOPPED, f"the tool's process is stopped ({st})")
    except runner.psutil.NoSuchProcess:
        check(False, "the tool's process is still there while paused")
check(jp.resume(), "Resume: it carries on")
check(jp.wait(60) and job.status == "done", f"and finishes as usual ({job.status})")
log = Path(job.log_path).read_text(encoding="utf-8")
check("Paused by you" in log and "Resumed after a pause of" in log, "the pause and the resume are in the log")
secs = job.stage_seconds.get("stack", [0])[0]
check(0 < secs < HOLD, f"the stage's time leaves out the pause ({secs} s, paused {HOLD} s)")
check(jp.held_seconds >= HOLD - 0.05 and not jp.held, f"the run knows how long it was paused ({jp.held_seconds:.2f} s)")
check(not jp.pause(), "a finished run can't be paused")

# cancelled while paused
job2 = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "calibrate=5"})
jp2 = runner.JobProcess(job2, fake)
jp2.start()
for _ in range(300):
    if jp2.tracker.stage == "calibrate":
        break
    time.sleep(0.02)
check(jp2.pause(), "a second run is paused")
t = time.monotonic()
jp2.cancel()
check(jp2.wait(30) and job2.status == "cancelled" and time.monotonic() - t < 10,
      f"Cancel while paused stops it at once ({job2.status})")

# the stage watch doesn't count a pause
stagewatch.MIN_SECONDS = 0.3
job3 = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "stack=0.1"})
ev3 = []
held3 = threading.Event()


def on_event3(ev):
    ev3.append(ev)
    if ev.get("event") == "stage_start" and ev.get("stage") == "stack" and not held3.is_set():
        held3.set()
        jp3.pause()


jp3 = runner.JobProcess(job3, fake, on_event=on_event3, usual={"stack": 0.1}, stop_long=True, watch_every=0.05)
jp3.start()
held3.wait(30)
time.sleep(1.0)
jp3.resume()
jp3.wait(60)
check(job3.status == "done" and not any("times its usual" in (e.get("message") or "") for e in ev3),
      f"a long pause isn't a slow stage: not flagged, not stopped ({job3.status})")

# ---------------------------------------------------------------- the queue, the Queue tab, the run's panel
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the queue and the panels)")
else:
    from astrogui.ui.progress_panel import ProgressPanel
    from astrogui.ui.queue import QueueController
    from astrogui.ui.queue_panel import HELD_TEXT, QueuePanel, StartTimeDialog

    app = QApplication.instance() or QApplication(sys.argv)

    def pump(until, secs=30):
        end = time.monotonic() + secs
        while time.monotonic() < end and not until():
            app.processEvents()
            time.sleep(0.02)
        return until()

    q = QueueController()
    q.set_tools({"fakeproc": fake})
    a, b, c, d = (jobs.Job(tool="fakeproc", root=str(lib), profile=n) for n in "abcd")
    for j in (a, b, c, d):
        q.add(j)
    panel = QueuePanel(q)
    check(q.move_to(d, a) and [j.profile for j in q.queued()] == ["d", "a", "b", "c"], "drag d above a")
    check(q.move_to(d, c, after=True) and [j.profile for j in q.queued()] == ["a", "b", "c", "d"], "drag d below c")
    panel._dropped(c.id, a.id, False)
    check([j.profile for j in q.queued()] == ["c", "a", "b", "d"], "a drop in the Queue tab reorders the queue")
    done = jobs.Job(tool="fakeproc", root=str(lib), status=jobs.STATUS_DONE)
    q.jobs.append(done)
    check(not q.move_to(done, a) and not q.move_to(a, done) and not q.move_to(a, a), "only queued runs move")
    from PySide6.QtCore import Qt
    panel.refresh()
    # a run's log from the Queue tab, by right-click: Open log, Copy log path, Show log in folder (#221)
    a.log_path = str(lib / "a_log.txt")
    panel.refresh()
    row = next(panel.tree.topLevelItem(i) for i in range(panel.tree.topLevelItemCount())
               if panel.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == a.id)
    panel.tree.setCurrentItem(row)
    lm = panel.log_menu()
    check(lm is not None and [x.text() for x in lm.actions()] == ["Open log", "Copy log path", "Show log in folder"],
          "a run's right-click menu offers its log, its path and its folder")
    lm.actions()[1].trigger()
    check(app.clipboard().text() == a.log_path, "Copy log path puts the log's path on the clipboard")
    panel.tree.clearSelection()
    check(panel.log_menu() is None, "with no run picked there is no menu")
    flags = {}
    for i in range(panel.tree.topLevelItemCount()):
        it = panel.tree.topLevelItem(i)
        flags[q.job(it.data(0, Qt.ItemDataRole.UserRole)).status] = bool(it.flags() & Qt.ItemFlag.ItemIsDragEnabled)
    check(flags.get("queued") and not flags.get("done"), f"queued rows can be dragged, finished ones can't ({flags})")
    q.jobs.remove(done)

    # start time
    at = datetime(2026, 12, 13, 22, 30)
    q.set_start_time(at)
    check(panel.at_label.isVisibleTo(panel) and "22:30" in panel.at_label.text() and q._clock.isActive(),
          f"the Queue tab says when it starts ({panel.at_label.text()})")
    q.tick(datetime(2026, 12, 13, 22, 0))
    check(not q.auto and q.start_time == at, "nothing starts before the time")
    q.stop_queue()
    dlg = StartTimeDialog(at)
    dlg._off()
    check(dlg.chosen() is None and dlg.off_btn.isEnabled(), "the dialog can turn the start time off")
    dlg2 = StartTimeDialog(None)
    from PySide6.QtCore import QTime
    dlg2.time.setTime(QTime(6, 15))
    check(dlg2.chosen(datetime(2026, 12, 13, 21, 0)) == datetime(2026, 12, 14, 6, 15)
          and not dlg2.off_btn.isEnabled(), "the dialog's time is the next 06:15")

    # pause through the queue, with the panels
    for j in (a, b, d):
        q.remove(j)
    c.env = {"FAKEPROC_SLOW": "stack=0.5"}
    prog = ProgressPanel()
    held_seen = []
    q.job_held.connect(lambda j, h: held_seen.append(h))
    q.job_started.connect(lambda j: prog.show_job(j, q.tracker()))
    ended = []                    # a run's status changes a moment before the queue counts it as over (#881)
    q.job_finished.connect(ended.append)
    q.tick(datetime(2026, 12, 13, 22, 31))
    check(q.auto and q.start_time is None and not q._clock.isActive(), "at the time, the queue starts by itself")
    check(pump(lambda: q.running_job is c and q.tracker() and q.tracker().stage == "stack"), "c is running")
    panel.refresh()
    check(panel.hold_btn.text() == "Pause" and panel.hold_btn.isEnabled(),
          "the Queue tab offers Pause while a run is going")
    panel._hold()
    check(q.held(c) and held_seen == [True], "Pause in the Queue tab pauses it")
    prog.set_held(q.held(c))
    status = [panel.tree.topLevelItem(i).text(1) for i in range(panel.tree.topLevelItemCount())]
    check(HELD_TEXT in status and panel.hold_btn.text() == "Resume" and prog.hold_btn.text() == "Resume run",
          f"both panels show it paused ({status}, {prog.hold_btn.text()})")
    time.sleep(0.5)
    check(q.running_job is c, "the queue waits with it")
    q.resume_current()
    check(held_seen == [True, False] and not q.held(), "Resume carries on")
    check(pump(lambda: c in ended) and c.status == "done", f"and the run finishes ({c.status})")
    panel.refresh()
    check(not panel.hold_btn.isEnabled(), "with nothing going, Pause doesn't apply")

    # pressing Start queue clears a start time
    q.set_start_time(at)
    q.start_queue()
    check(q.start_time is None and not panel.at_label.isVisibleTo(panel), "Start queue now clears the start time")
    q.shutdown()

shutil.rmtree(base, ignore_errors=True)
print(("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)

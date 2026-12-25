"""A notice when a run ends, and the queue's time estimates (#1228).

    python tests/runnotice_check.py

The rules in core/runnotice.py; then, with real Qt (offscreen, skipped when PySide6 isn't installed), the
Queue's estimates and the settings box's switch.
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import runnotice as rn  # noqa: E402
from astrogui.core.jobs import Job  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def done(tool="deepskyproc", secs=600.0, size=0, **kw):
    j = Job(tool=tool, root="/photos/M 42/2026-01-02", status=kw.pop("status", "done"), input_bytes=size, **kw)
    j.stage_seconds = {"calibrate": [secs * 0.3], "stack": [secs * 0.5], "finish": [secs * 0.2]}
    return j


# ---------------------------------------------------------------- the notice
j = done(status="done")
n = rn.notice(j, enabled=True, in_front=False, queue_goes_on=False)
check(n and n["title"] == "Run finished" and "M 42, 2026-01-02" in n["text"] and "/photos" not in n["text"],
      f"a finished run: the tool and the target, no path ({n})")
check(rn.notice(j, enabled=True, in_front=True, queue_goes_on=False) is None, "none while AstroProc is in front")
check(rn.notice(j, enabled=False, in_front=False, queue_goes_on=False) is None, "none when the setting is off")
check(rn.notice(j, enabled=True, in_front=False, queue_goes_on=True) is None,
      "none for a run in the middle of a queue that runs by itself")
end = rn.notice(j, enabled=True, in_front=False, queue_goes_on=False, finished_in_queue=3)
check(end and end["title"] == "The queue has finished" and "3 runs" in end["text"], f"one at the queue's end ({end})")
for st, title in (("paused", "Paused for review"), ("failed", "A run failed")):
    n = rn.notice(done(status=st), enabled=True, in_front=False, queue_goes_on=True)
    check(n and n["title"] == title, f"always one for a {st} run, even in a running queue ({n})")
check(rn.notice(done(status="cancelled"), enabled=True, in_front=False, queue_goes_on=False) is None,
      "none for a run the person cancelled")
check("found nothing" in rn.notice(done(status="nothing"), enabled=True, in_front=False, queue_goes_on=False)["text"],
      "a run that found nothing says so")

# ---------------------------------------------------------------- the estimate
new = Job(tool="deepskyproc", root="/photos/M 31")
check(rn.estimate(new, []) is None, "no earlier run: no estimate")
check(rn.estimate(new, [done(tool="planetproc")]) is None, "other tools' runs don't count")
bad = [done(status=s) for s in ("cancelled", "failed", "paused", "resumed")] + [done(continues="x"), done(start_stage="finish")]
check(rn.estimate(new, bad) is None, "cancelled, failed, paused, continued or partial runs don't count")
check(rn.estimate(new, [done(secs=600)]) == 600, "one run, sizes unknown: its time")
check(abs(rn.estimate(new, [done(secs=600, size=10 * 2 ** 30)], input_bytes=20 * 2 ** 30) - 1200) < 1e-6,
      "one run: in proportion to the input's size")
# very different sizes: 60 s of fixed work plus 30 s a GB
hist = [done(secs=60 + 30 * g, size=g * 2 ** 30) for g in (2, 8, 30, 4)]
e = rn.estimate(new, hist, input_bytes=50 * 2 ** 30)
check(abs(e - (60 + 30 * 50)) < 1, f"runs of very different sizes: a fixed part and a part per byte ({e:.0f} s)")
same = [done(secs=s, size=10 * 2 ** 30) for s in (500, 600, 700)]
check(rn.estimate(new, same, input_bytes=10 * 2 ** 30) == 600, "runs of about one size: the median")
paused = done(secs=600)
paused.stage_seconds["stack"].append(0)
check(rn.run_seconds(paused) == 600, "a run's time is its stages' (pauses already left out)")
check(rn.estimate(Job(tool="deepskyproc", start_stage="finish"), [done()]) is None, "a run from a later stage: none")
check(rn.left(600, 150) == 450 and rn.left(600, 700) == 0 and rn.left(None, 5) is None, "what is left of it")

# ---------------------------------------------------------------- words
check([rn.about(s) for s in (30, 400, 2410, 4800, 7190)] ==
      ["about a minute", "about 7 min", "about 40 min", "about 1 h 20 min", "about 2 h"],
      "rough times, never precise ones")
now = datetime(2026, 12, 25, 21, 0)
at = rn.queue_end(1800, [600, 1200], now)
check(at == datetime(2026, 12, 25, 22, 0) and rn.end_text(at, now) == "about 22:00", "the queue's end")
check(rn.queue_end(1800, [600, None], now) is None, "unknown when one run has no estimate")
check(rn.end_text(datetime(2026, 12, 26, 1, 12), now) == "about 01:10 tomorrow", "past midnight: tomorrow")

# ---------------------------------------------------------------- the window (real Qt, offscreen)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("skip the window: PySide6 isn't installed")
else:
    from astrogui.ui.dialogs import AppSettingsDialog
    from astrogui.ui.queue import QueueController
    from astrogui.ui.queue_panel import QueuePanel
    app = QApplication.instance() or QApplication([])
    lib = Path(tempfile.mkdtemp(prefix="lib_"))
    (lib / "M 31").mkdir()
    (lib / "M 31" / "light.fits").write_bytes(b"x" * 4096)
    q = QueueController()
    q.jobs = [done(secs=1800, size=4096), done(secs=2400, size=4096),
              Job(tool="deepskyproc", root=str(lib / "M 31")), Job(tool="planetproc", root=str(lib / "M 31"))]
    q.auto = True
    panel = QueuePanel(q)
    queued = [panel.tree.topLevelItem(i).text(1) for i in range(panel.tree.topLevelItemCount())
              if panel.tree.topLevelItem(i).text(1).startswith("Queued")]
    check(any("about 35 min" in s for s in queued), f"a queued run shows its estimate ({queued})")
    check(any(s == "Queued" for s in queued), "a run with no earlier run of its tool shows none")
    check("should end" not in panel.hint.text(), "no end time while a run in the queue has no estimate")
    q.jobs = q.jobs[:3]
    panel.refresh()
    check("The queue should end about" in panel.hint.text(), f"and one once every run has ({panel.hint.text()})")
    dlg = AppSettingsDialog("", "", [], {}, notices=False)
    check(not dlg.notices_on(), "the settings box: the notice can be turned off")
    dlg2 = AppSettingsDialog("", "", [], {})
    check(dlg2.notices_on(), "and is on by default")

    import json
    from astrogui.ui.main_window import MainWindow
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"library": str(lib), "tour_seen": True, "tools_dir": str(lib / "no tools")}), encoding="utf-8")
    w = MainWindow()
    shown = []

    class Tray:                       # stands in for the notification area, which offscreen Qt doesn't have
        def show(self):
            pass

        def icon(self):
            return None

        def showMessage(self, title, text, icon, ms):
            shown.append((title, text))

    w._notice_icon = lambda: Tray()
    w.isActiveWindow = lambda: False
    w.queue.auto = True
    w.queue.jobs = [Job(tool="deepskyproc", root=str(lib / "M 31"))]
    w._notify(done(status="done"))
    w._notify(done(status="paused"))
    check(len(shown) == 1 and shown[0][0] == "Paused for review",
          f"the window: no notice mid-queue for a finished run, one for a pause ({shown})")
    w.queue.jobs = []
    w._notify(done(status="done"))
    check(len(shown) == 2 and shown[1][0] == "The queue has finished" and "2 runs" in shown[1][1],
          f"one at the queue's end, counting the runs it finished ({shown[-1]})")
    w.run_notices = False
    w._notify(done(status="failed"))
    check(len(shown) == 2, "none with the setting off")
    w._notice_icon = MainWindow._notice_icon.__get__(w)
    w.run_notices = True
    w._notify(done(status="failed"))          # a desktop with no notification area: no error, the flag only
    check(True, "a desktop with no notification area: nothing fails")
    w.close()

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)

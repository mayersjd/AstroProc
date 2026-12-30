"""What opens when a run that you finish yourself has ended (#1543), with real Qt (offscreen), the real window and made-up runs:

* the Finish tab with the picture, or the run's linear files, as chosen in Guide me;
* never over another run, a queue that goes on, or a picture that is open in the Finish tab: the run says Ready to finish, in the
  Queue and in the run's panel, whose button opens it;
* several targets in one run: the Finish tab's list, or all their linear files;
* a run that failed or paused opens nothing, and one that continues a paused run still ends as chosen.

    python tests/ending_check.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
home = Path(tempfile.mkdtemp(prefix="astrogui_home_"))
os.environ["ASTROGUI_HOME"] = str(home)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import guide  # noqa: E402
from astrogui.core.discovery import Launcher, Tool  # noqa: E402
from astrogui.core.jobs import Job  # noqa: E402
from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.ui.main_window import MainWindow  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


tmp = Path(tempfile.mkdtemp(prefix="endingcheck_"))
library = tmp / "Photos"
processed = library / "_processed"
INFO = {"title": "Deep-sky processing", "version": "1.0.0", "stages": ["stack", "finish"],
        "interactive": {"command": "adjust", "protocol": "adjust/1"},
        "linear_files": [{"kind": "untouched", "of": "All nights together", "files": ["*/combined.fits"], "done": "Stacked", "left": "The finish"}]}


def run(target: str, n: int, kept: bool = True) -> Path:
    p = processed / target / f"combined_processed-2026120{n}-2000_v1.0.0"
    (p / "300mm" / "finished").mkdir(parents=True)
    (p / "session.json").write_text(json.dumps({"tool": "deepskyproc"}), encoding="utf-8")
    (p / "300mm" / "combined.fits").write_bytes(b"0" * 100)
    if kept:
        (p / "300mm" / "finished" / "adjust.npz").write_bytes(b"x")
    return p


m42, m31 = run("M42", 1), run("M31", 2)
night = processed / "M42" / "2026-12-01_processed-20261201-2000_v1.0.0"
night.mkdir()
(home / "settings.json").write_text(json.dumps({"library": str(library), "tour_seen": 99, "tools_dir": str(tmp / "no tools")}), encoding="utf-8")
app = QApplication.instance() or QApplication([])
apply_dark_theme(app)
w = MainWindow()
w.show()


def settle(seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


settle()
tool = Tool("deepskyproc", tmp, None, Launcher([sys.executable, "-c", "pass"], "python", ""), INFO, commands=["run", "adjust"])
w.tools = w.results_panel.tools = w.finish_panel.tools = {"deepskyproc": tool}


def ended(ending: str, *folders: Path, status: str = "done") -> Job:
    """A run that has just ended, as the queue tells the window."""
    w.finish_panel.close_page(tell=False)
    w.tabs.setCurrentWidget(w.run_panel)
    if w.results_panel.linear_dialog is not None:
        w.results_panel.linear_dialog.close()
    j = Job(tool="deepskyproc", root=str(library), status=status, ending=ending,
            sessions={"M42 2026-12-01": str(night), **{f"{f.parent.name} combined": str(f) for f in folders}})
    w.queue.jobs.append(j)
    w._job_selected(j)
    return j


def tell(j: Job) -> None:
    w._job_finished(j)
    settle()


def dialog():
    d = w.results_panel.linear_dialog
    return d if d is not None and d.isVisible() else None


def shown_status(j: Job) -> str:
    w.queue_panel.refresh()
    tree = w.queue_panel.tree
    return next(tree.topLevelItem(i).text(1) for i in range(tree.topLevelItemCount()) if tree.topLevelItem(i).data(0, 0x0100) == j.id)


j = ended(guide.HERE, m42)
tell(j)
check(w.tabs.currentWidget() is w.finish_panel and w.finish_panel.is_open() and j.ending_shown, "I'll finish it in AstroProc: its picture opens in the Finish tab")
j = ended(guide.ELSEWHERE, m42)
tell(j)
check(dialog() is not None and w.tabs.currentWidget() is w.results_panel and dialog().list.count() == 1, "I'll finish it in another program: its linear file")
j = ended("", m42)
tell(j)
check(dialog() is None and w.tabs.currentWidget() is w.run_panel, "Do it for me: nothing opens")

j = ended(guide.ELSEWHERE, m42)
w.queue.auto, waiting = True, Job(tool="deepskyproc", root=str(library))
w.queue.jobs.append(waiting)
tell(j)
check(dialog() is None and not j.ending_shown and "ready to finish" in w.statusBar().currentMessage(), "never while the queue goes on: it says Ready to finish")
check(shown_status(j) == "Ready to finish", f"in the Queue too ({shown_status(j)})")
w.queue.auto = False
w.queue.jobs.remove(waiting)
check(w.progress.ready_banner.isVisible() and w.progress.finish_btn.text() == "Show the linear file", "and in the run's panel, with a button")
w.progress.finish_btn.click()
settle()
check(dialog() is not None and shown_status(j) == "Done", "the button opens it, and the run no longer waits")

w.finish_panel.set_root(processed)
j = ended(guide.HERE, m42)
w.finish_panel.open_run(m31)
tell(j)
check(not j.ending_shown and w.finish_panel.is_open() and "M31" in str(w.finish_panel.page.run_folder), "a picture that is open in the Finish tab stays")
j = ended(guide.HERE, m42, m31)
tell(j)
check(w.tabs.currentWidget() is w.finish_panel and not w.finish_panel.is_open() and w.finish_panel.list.count() == 2, "two targets: the Finish tab's list")
j = ended(guide.ELSEWHERE, m42, m31)
tell(j)
check(dialog() is not None and dialog().list.count() == 2 and "M31" in dialog().list.item(1).text(), "two targets: both linear files, by name")
for status in ("failed", "paused", "cancelled"):
    j = ended(guide.HERE, m42, status=status)
    tell(j)
    check(w.tabs.currentWidget() is w.run_panel and not w.progress.ready_banner.isVisible(), f"a run that {status} opens nothing")
paused = Job(tool="deepskyproc", ending=guide.HERE, status="paused", resume_from="finish")
check(paused.continuation().ending == guide.HERE and paused.again().ending == guide.HERE, "a paused run, continued or run again, still ends as chosen")
w.finish_panel.close_page(tell=False)
w.close()
shutil.rmtree(tmp, ignore_errors=True)
print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)

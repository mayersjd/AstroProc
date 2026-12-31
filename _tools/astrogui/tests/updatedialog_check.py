"""Update AstroProc… in the window (#1280): what it says for each kind of copy, its progress and Cancel, not during a run,
closing and going back, and what the start after it shows.

    python tests/updatedialog_check.py [--shot FOLDER]

Real Qt (offscreen); skipped when PySide6 isn't installed. No internet: GitHub's answer is made up.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "dev"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)
import release_files  # noqa: E402

from astrogui.core import releaseupdate as R  # noqa: E402
from astrogui.core import updating as U  # noqa: E402
from astrogui.core.jobs import Job  # noqa: E402
from astrogui.ui import app as gui_app  # noqa: E402
from astrogui.ui import main_window, update_dialog  # noqa: E402
from astrogui.ui.common import OPENED, apply_dark_theme  # noqa: E402

fails = []
SHOTS = Path(sys.argv[sys.argv.index("--shot") + 1]) if "--shot" in sys.argv else None


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
apply_dark_theme(app)


def wait(pred, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


SYSTEM = U.this_system()
tmp = Path(tempfile.mkdtemp(prefix="updatedialog_"))
root = tmp / "AstroProc"
tools = root / "_tools"
tools.mkdir(parents=True)
(tools / "VERSION").write_text("1.7.0\n", encoding="utf-8")
(root / "README.md").write_text("old\n", encoding="utf-8")
program = R.program_inside(root, SYSTEM)
program.parent.mkdir(parents=True, exist_ok=True)
program.write_bytes(b"1.7.0")
release_files.write(root, SYSTEM)
name = R.asset_name("1.8.0", SYSTEM)
RELEASE = {"version": "1.8.0", "url": "https://github.com/mayersjd/AstroProc/releases/tag/v1.8.0"}
FOUND = {"release": RELEASE, "answer": {"tag_name": "v1.8.0", "assets": [
    {"name": name, "size": 73_000_000, "digest": "sha256:" + "0" * 64, "browser_download_url": R.FROM + "v1.8.0/" + name}]}}
download = U.look(tools)
clone = U.Copy(U.CLONE, root, "1.7.0+dev")
by_hand = U.Copy(U.BY_HAND, root, "1.7.0", "Files of this clone were changed: a.py.", "Commit, stash or undo the changes, then try again.")
calls = []


def dialog(copy, found, busy=False, prepare=None):
    d = update_dialog.UpdateDialog(tools, busy=lambda: busy, clone_job=lambda: calls.append("clone"),
                                   restart=lambda: calls.append("restart"), ask=lambda: found, look=lambda: copy,
                                   prepare=prepare or (lambda *a, **k: None))
    d.show()
    check(not d.update_btn.isEnabled(), "nothing to press while it looks") if not calls and not fails else None
    wait(lambda: d.copy is not None)
    return d


def whole(d):
    """Every line of its text shows."""
    app.processEvents()
    return all(w.height() >= w.heightForWidth(w.width()) for w in (d.head, d.text, d.step) if w.isVisible())


def shot(d, what):
    check(whole(d), f"{what}: no text is cut off")
    if SHOTS:
        app.processEvents()
        d.grab().save(str(SHOTS / f"{what}.png"))


# ---------------------------------------------------------------- what it says
d = dialog(download, FOUND)
check(d.update_btn.isEnabled() and "1.8.0 is out (you have 1.7.0)" in d.head.text() and "73 MB" in d.text.text()
      and "What's new" in d.links.text() and d.back_btn.isHidden(), "a download: what it does, before anything is done")
shot(d, "download")
d.close()
d = dialog(clone, FOUND)
check(d.update_btn.isEnabled() and "git pull --ff-only" in d.text.text(), "a clone: git pull, then setup")
shot(d, "clone")
d.update_btn.click()
check(calls == ["clone"] and not d.isVisible(), "a clone's update goes to the queue")
d = dialog(clone, {})
check(d.update_btn.isEnabled() and "newest code" in d.head.text(), "a clone can always get the newest code")
d.close()
d = dialog(by_hand, FOUND)
check(not d.update_btn.isEnabled() and "a.py" in d.text.text() and "stash" in d.text.text() and "Install guide" in d.links.text()
      and "a.py" in d.update_btn.toolTip(), "a copy that can't: why, and what to do")
shot(d, "by hand")
d.close()
d = dialog(download, {})
check(not d.update_btn.isEnabled() and "didn't answer" in d.head.text(), "no internet: said, and nothing to press")
d.close()
d = dialog(U.Copy(U.RELEASE, root, "1.8.0", release=download.release), FOUND)
check(not d.update_btn.isEnabled() and "newest version" in d.head.text(), "nothing newer")
d.close()
d = dialog(download, {"release": RELEASE, "answer": {"tag_name": "v1.8.0", "assets": []}})
check(not d.update_btn.isEnabled() and "no download for this system" in d.text.text(), "no file for this system")
d.close()
d = dialog(download, FOUND, busy=True)
check(not d.update_btn.isEnabled() and "queue" in d.update_btn.toolTip(), "not while a run is going or waiting")
d.close()

# ---------------------------------------------------------------- the download, Cancel, a failure
gate = {"go": False}


def slow(copy, asset, progress, stopped, say):
    say("Downloading")
    progress(30_000_000, 73_000_000)
    while not stopped() and not gate["go"]:
        time.sleep(0.01)
    if stopped():
        raise R.Stopped("Stopped. Nothing was changed.")
    return {"phase": R.READY, "from": "1.7.0", "to": "1.8.0", "system": SYSTEM}


d = dialog(download, FOUND, prepare=slow)
d.update_btn.click()
check(wait(lambda: "30 of 73 MB" in d.step.text()) and d.bar.isVisible() and d.close_btn.text() == "Cancel"
      and not d.update_btn.isEnabled(), "its progress, with Cancel")
shot(d, "progress")
d.close_btn.click()
check(wait(lambda: "Nothing was changed" in d.step.text()) and d.isVisible() and d.update_btn.isEnabled() and d.close_btn.text() == "Close",
      "Cancel stops it, and it can be tried again")
gate["go"] = True
d.update_btn.click()
check(wait(lambda: "is ready" in d.head.text()) and d.update_btn.text() == "Restart now" and d.close_btn.text() == "At the next start",
      "ready: now, or at the next start")
shot(d, "ready")
calls.clear()
d.update_btn.click()
check(calls == ["restart"] and not d.isVisible(), "Restart now hands over")


def broken(*a, **k):
    raise R.UpdateError("The download didn't come through whole.")


d = dialog(download, FOUND, prepare=broken)
d.update_btn.click()
check(wait(lambda: "come through whole" in d.step.text()) and d.update_btn.isEnabled(), "a failure is said, and it can be tried again")
d.close()
d = dialog(download, FOUND, prepare=lambda *a, **k: 1 / 0)
d.update_btn.click()
check(wait(lambda: "ZeroDivisionError" in d.step.text()), "an unexpected one too")
d.close()

# ---------------------------------------------------------------- the main window
win = main_window.MainWindow()
win.tools_dir = tools
win.show()
app.processEvents()
menu = next(a.menu() for a in win.menuBar().actions() if "Help" in a.text())
check(any(a.text() == "Update AstroProc…" for a in menu.actions()), "it is in the Help menu")
win._update = {"version": "1.8.0", "text": "", "whats_new": "https://x", "how_to_update": "https://y"}
opened = []
win.update_astroproc, was = (lambda: opened.append(1)), win.update_astroproc
win._update_link("update")
check(opened == [1], "and beside the notice")
win.update_astroproc = was
check(win._queue_busy() is False, "an empty queue isn't busy")
win.queue.jobs.append(Job(tool="fakeproc", command="run", root=str(tmp)))
check(win._queue_busy() is True, "a waiting run is")
win.queue.jobs.clear()

told = []
win._tell = lambda title, text, icon: told.append((text, icon))
queued = []
win.queue.add = lambda job, **k: queued.append(job)
win.show_update_result()
check(not told and not queued, "a start without an update says nothing")
R._write(tools, {"phase": R.DONE, "from": "1.6.0", "to": "1.7.0", "system": SYSTEM, "changed": ["README.md"], "set_up": ["cometproc"]})
win.show_update_result()
check("AstroProc 1.7.0 now" in told[0][0] and "README.md" in told[0][0] and "old" in told[0][0] and [j.command for j in queued] == ["setup-all"],
      "the first start after one: the new version, your changed files, and the tools set up again")
win.show_update_result()
check(len(told) == 1 and R.read_state(tools)["phase"] == R.KEPT, "said once")
R._write(tools, {"phase": R.FAILED, "from": "1.7.0", "to": "1.8.0", "system": SYSTEM, "why": "c.py can't be written."})
win.show_update_result()
check("still 1.7.0" in told[1][0] and "c.py" in told[1][0] and told[1][1] == QMessageBox.Icon.Warning and len(queued) == 1, "one that failed: why")

# a clone's end
U_changed = main_window.updating.window_changed
job = Job(tool="setup-all", command="setup-all", root=str(tools), title="Update AstroProc")
job.status = "done"
asked = []
main_window.ask_choice = lambda parent, title, text, yes, no: (asked.append((text, yes)), False)[1]
main_window.updating.window_changed = lambda *a, **k: False
win._clone_updated(job)
check(not asked, "a clone whose window didn't change: nothing to restart")
main_window.updating.window_changed = lambda *a, **k: True
(root / "Windows").mkdir()
(root / "Windows" / "setup.bat").write_text("", encoding="utf-8")
(tools / "setup_uv.sh").write_text("", encoding="utf-8")
(tools / "setup_all.py").write_text("", encoding="utf-8")
win._clone_updated(job)
check(len(asked) == 1 and asked[0][1] == ("Restart now" if SYSTEM == "linux" else "Close and finish"), f"one whose window changed: {asked[0][1]}")
main_window.updating.window_changed = U_changed

# closing for a ready update
R._write(tools, {"phase": R.READY, "from": "1.7.0", "to": "1.8.0", "system": SYSTEM})
OPENED.clear()
win._finish_update()
check(not win.isVisible() and OPENED and R.FINISH in OPENED[0] and str(os.getpid()) in OPENED[0], "Restart now closes the window and starts the new program's part")

# ---------------------------------------------------------------- left for the next start
started = []
gui_app.start_detached = lambda argv, **k: started.append(argv)
check(gui_app.finish_waiting_update() is False, "run from source, a start never hands over")
gui_app.is_frozen = lambda: True
settings = gui_app.app_dir() / "settings.json"
win.app_settings.set("tools_dir", str(tools))
win.app_settings.save()
check(settings.is_file() and gui_app.finish_waiting_update() is True and started and R.FINISH in started[0], "the next start hands over")
check(gui_app.finish_waiting_update() is True and R.read_state(tools)["phase"] == R.READY and len(started) == 1,
      "opened twice: the second start closes again, and leaves it to the first")
at_it = R.work_dir(tools) / R.AT_IT
other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
at_it.write_text(str(other.pid), encoding="utf-8")
state = R._write(tools, {**R.read_state(tools), "phase": R.SWAPPING, "aside": [], "place": []})
check(gui_app.finish_waiting_update() is True and R.read_state(tools) == state and len(started) == 1,
      "opened while the files are being swapped: it closes again, and puts nothing back")
other.communicate(b"\n")
R._write(tools, {"phase": R.READY, "from": "1.7.0", "to": "1.8.0", "system": SYSTEM, "tried": time.time() - 60})
check(gui_app.finish_waiting_update() is False and R.read_state(tools)["phase"] == R.FAILED and len(started) == 1,
      "but not for ever: one that comes back unfinished is given up")

# going back
R.tidy(tools)
old = R.work_dir(tools) / "old"
old.mkdir(parents=True, exist_ok=True)
old_program = R.program_inside(old, SYSTEM)
old_program.parent.mkdir(parents=True, exist_ok=True)
old_program.write_bytes(b"1.6.0")
(old / "_tools").mkdir()
(old / "_tools" / "VERSION").write_text("1.6.0\n", encoding="utf-8")
(old / "README.md").write_text("older\n", encoding="utf-8")
release_files.write(old, SYSTEM)
R._write(tools, {"phase": R.KEPT, "from": "1.6.0", "to": "1.7.0", "system": SYSTEM})
d = dialog(download, FOUND)
check(d.back_btn.isVisible() and d.back_btn.text() == "Go back to 1.6.0…", "the kept version is offered")
answers = [False, True]
update_dialog.ask_choice = lambda *a: answers.pop(0)
d.back_btn.click()
check(R.read_state(tools)["phase"] == R.KEPT and "is ready" not in d.head.text(), "Not now changes nothing")
d.back_btn.click()
check(R.read_state(tools)["phase"] == R.READY and "1.6.0 is ready" in d.head.text(), "going back is got ready, then closes like an update")
d.close()
check(R.swap(tools)["phase"] == R.DONE and program.read_bytes() == b"1.6.0", "and it goes back")

# The window still asks the tools what they can do, in the background: wait for that, and end as every program does. Cut
# off in the middle of it (os._exit), this process sometimes never ended on Windows, one time in seven (#1590)
wait(lambda: not win._loading, 120)
print("\nALL OK" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""The library overview (#1248) on a made-up library: never processed, processed, made by an older version,
failed or paused, and moved; which changelog sections count; what Process what is new queues; and the dialog
in the window, with real Qt (offscreen), which asks before it queues anything.

    python tests/overview_check.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

from astrogui.core import overview as O  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


TOOL_LOG = """# Changelog

## 1.3.0

- A new option.

Results are unchanged.

## 1.2.0

- **Results change:** stars are rounder. Run again from the stack.

## 1.1.0

- Faster.

Results are unchanged.

## 1.0.0

- An old release that doesn't say.
"""
CORE_LOG = """# Changelog

## 2.1.0

- **Results change:** the background is flatter. Run again from the finish.

## 2.0.0

Results are unchanged.
"""

# ---------------------------------------------------------------- the changelog
ch = O.changes_since(TOOL_LOG, "1.1.0", "1.3.0")
check(ch.changed == ["1.2.0"] and ch.unknown == [], f"after 1.1.0: 1.2.0 changes results ({ch})")
ch = O.changes_since(TOOL_LOG, "1.2.0", "1.3.0")
check(ch.changed == [] and ch.unknown == [], "after 1.2.0: nothing")
ch = O.changes_since(TOOL_LOG, "0.9.0", "1.3.0")
check(ch.unknown == ["1.0.0"] and ch.changed == ["1.2.0"], "a section that doesn't say is named, not guessed")
check(O.changes_since(TOOL_LOG, "1.1.0+dev", "1.1.0").changed == [], "a +dev version counts as its release")
check(O.changes_since(TOOL_LOG, "1.1.0", "1.1.5").changed == [], "nothing past the version running now")


# ---------------------------------------------------------------- a made-up library
def run_folder(processed, obj, night, stamp, version, tool="deepskyproc", core="2.1.0", cover=True, source=None):
    d = processed / obj / f"{night}_processed-{stamp}_v{version}"
    d.mkdir(parents=True)
    info = {"tool": tool, "version": version, "object": obj, "date": night,
            "source": str(source or (lib / obj / night))}
    if core:
        info["astrocore"] = core
    (d / "session.json").write_text(json.dumps(info), encoding="utf-8")
    if cover:
        (d / "cover.json").write_text("{}", encoding="utf-8")
    return d


tmp = Path(tempfile.mkdtemp(prefix="overview_"))
lib = tmp / "Photos"
processed = lib / "_processed"
for obj, nights in (("M42", ("2026-01-10", "2026-01-11", "2026-01-12", "2026-01-13")),
                    ("M31", ("2026-02-01", "2026-02-02", "2026-02-03"))):
    for n in nights:
        (lib / obj / n).mkdir(parents=True)
cur = run_folder(processed, "M42", "2026-01-10", "20260115-2100", "1.3.0")              # processed now
old = run_folder(processed, "M42", "2026-01-11", "20260115-2101", "1.1.0")              # before 1.2.0
old_core = run_folder(processed, "M42", "2026-01-12", "20260115-2102", "1.3.0", core="2.0.0")
run_folder(processed, "M42", "2026-01-13", "20260115-2103", "1.3.0", cover=False)      # failed or paused
moved = run_folder(processed, "M31", "2026-02-02", "20260115-2104", "1.2.0", core=None,
                   source=lib / "M31 old name" / "2026-02-02")                         # moved since
link = lib / "Results"
try:
    os.symlink(processed, link)                                                         # #1189: not followed
except OSError:
    pass

items = {"deepskyproc": [
    {"id": "M42", "parent": None, "label": "M42", "done": None},
    {"id": "M42/2026-01-10", "parent": "M42", "label": "2026-01-10", "done": cur.name},
    {"id": "M42/2026-01-11", "parent": "M42", "label": "2026-01-11", "done": old.name},
    {"id": "M42/2026-01-12", "parent": "M42", "label": "2026-01-12", "done": old_core.name},
    {"id": "M42/2026-01-13", "parent": "M42", "label": "2026-01-13", "done": None},
    {"id": "M31", "parent": None, "label": "M31", "done": None},
    {"id": "M31/2026-02-01", "parent": "M31", "label": "2026-02-01", "done": None},
    {"id": "M31/2026-02-02", "parent": "M31", "label": "2026-02-02", "done": None},
    {"id": "M31/2026-02-03", "parent": "M31", "label": "2026-02-03", "done": None}]}
versions = {"deepskyproc": "1.3.0", "astrocore": "2.1.0"}
logs = {"deepskyproc": TOOL_LOG, "astrocore": CORE_LOG}
entries = O.overview(items, processed, lib, versions, logs)
by = {e.id: e for e in entries}
check(len(entries) == 7 and "M42" not in by, f"one entry for each night, none for a target ({len(entries)})")
check(by["M42/2026-01-10"].state == O.DONE and by["M42/2026-01-10"].why == "", "processed by this version")
e = by["M42/2026-01-11"]
check(e.state == O.OLDER and "deepskyproc 1.2.0" in e.why, f"made before a results change: older ({e.why})")
e = by["M42/2026-01-12"]
check(e.state == O.OLDER and "astrocore 2.1.0" in e.why, f"made with an older astrocore that changed results ({e.why})")
e = by["M42/2026-01-13"]
check(e.state == O.UNFINISHED and e.run is not None, "a failed or paused run: not new")
e = by["M31/2026-02-02"]
check(e.state == O.DONE and "recorded" in e.why and "astrocore" in e.why,
      f"a moved folder is found by what its run recorded; no astrocore recorded is said ({e.why})")
check(by["M31/2026-02-01"].state == O.NEW and by["M31/2026-02-03"].state == O.NEW, "never processed")
check(O.counts(entries) == {O.NEW: 2, O.DONE: 2, O.OLDER: 2, O.UNFINISHED: 1}, f"the counts ({O.counts(entries)})")
q = O.to_queue(entries)
check(q == {"deepskyproc": ["M31/2026-02-01", "M31/2026-02-03"]}, f"Process what is new: only the new ({q})")
q = O.to_queue(entries, {("deepskyproc", "M42/2026-01-11")})
check(q["deepskyproc"] == ["M42/2026-01-11", "M31/2026-02-01", "M31/2026-02-03"],
      f"an older one only when chosen ({q})")
before = sorted(str(p) for p in tmp.rglob("*"))
O.overview(items, processed, lib, versions, logs)
check(sorted(str(p) for p in tmp.rglob("*")) == before, "the overview changes nothing")



# ---------------------------------------------------------------- the dialog, in the window (real Qt, offscreen)
def window_part() -> None:
    import shutil
    import time
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("SKIP: PySide6 is not installed (the window part)")
        return
    app = QApplication.instance() or QApplication([])
    from astrogui.ui import main_window
    base = Path(tempfile.mkdtemp(prefix="overview_win_"))
    tools = base / "_tools"
    shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc")
    lib2 = base / "Photos"
    (lib2 / "_processed").mkdir(parents=True)
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"library": str(lib2), "tour_seen": True, "tools_dir": str(tools)}), encoding="utf-8")
    w = main_window.MainWindow()
    deadline = time.time() + 60
    while (w._loading or "fakeproc" not in w.tools) and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    check("fakeproc" in w.tools, "the window found the made-up tool")
    d = w.show_overview()
    deadline = time.time() + 60
    while not d.entries and not d.errors and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    states = {e.id: e.state for e in d.entries}
    check(states == {"M1/2026-01-01": O.DONE, "M1/2026-01-02": O.NEW, "M2/2026-02-01": O.NEW},
          f"the dialog lists each night with its state ({states}, {d.errors})")
    check(d.tree.topLevelItemCount() == 3 and d.process_btn.isEnabled(), "shown, with Process what is new")
    asked = []
    d.ask = lambda text: asked.append(text) or False
    before = len(w.queue.jobs)
    check(d.process_new() == [] and len(w.queue.jobs) == before and "2 folders" in asked[0],
          "it asks first, and Not now queues nothing")
    d.ask = lambda text: True
    jobs = d.process_new()
    app.processEvents()
    added = w.queue.jobs[before:]
    check(len(jobs) == 1 and len(added) == 1 and added[0].options["--only"] == ["M1/2026-01-02", "M2/2026-02-01"]
          and added[0].status == "queued" and added[0].root == str(lib2),
          f"after Add to the queue, one run of the tool for the new folders, not started ({[j.options for j in added]})")
    d.reject()
    w.queue.shutdown()
    w.close()


window_part()

print()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)

"""Tools ▸ Disk use… (#1252): on a made-up _processed with two tools, nights and a combined run, a link back into
_processed, a hard-linked file, an unreadable folder and the `_` folders: every byte counted once, targets and runs
largest first, by tool, starred runs and each night's newest run marked, short figures said, Cancel, and the window.

    QT_QPA_PLATFORM=offscreen python tests/diskuse_check.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("ASTROGUI_HOME", tempfile.mkdtemp(prefix="astrogui_home_"))

from astrogui.core import diskuse as D  # noqa: E402

fails: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


def put(p: Path, n: int) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * n)


def run(folder: Path, tool: str, n: int) -> Path:
    put(folder / "finished" / "natural.jpg", n)
    (folder / "cover.json").write_text(json.dumps({"tool": tool}), encoding="utf-8")
    return folder


base = Path(tempfile.mkdtemp(prefix="diskuse_"))
proc = base / "Photos" / "_processed"
cover = len(json.dumps({"tool": "deepskyproc"}))
cover_c = len(json.dumps({"tool": "cometproc"}))
m42a = run(proc / "M42" / "2026-01-15_processed-20260116-0100_v1.0", "deepskyproc", 1000)
m42b = run(proc / "M42" / "2026-01-15_processed-20260117-0100_v1.1", "deepskyproc", 3000)
comb = run(proc / "M42" / "combined_processed-20260118-0100_v1.1", "deepskyproc", 5000)
(m42a / "starred.txt").write_bytes(b"keep\n")          # bytes: the same size on every system
neo = run(proc / "C2020 F3" / "2020-07-18_processed-20260101-0100_v0.3", "cometproc", 2000)
put(proc / "M42" / "notes.txt", 7)                         # a file of the target's own, outside its runs
put(proc / "_plans" / "_sky" / "sky.json", 400)
put(proc / "_calibration" / "masters" / "bias.fits", 900)
os.symlink(proc / "M42", proc / "C2020 F3" / "link to M42")                 # a link back in: not counted
os.symlink(proc, base / "Photos" / "Results")                              # outside _processed anyway
os.link(comb / "finished" / "natural.jpg", comb / "finished" / "same.jpg")  # a hard link: counted once

use = D.measure(proc)
by = {t.name: t for t in use.targets}
check([t.name for t in use.targets] == ["M42", "C2020 F3"], f"targets, largest first ({[t.name for t in use.targets]})")
m = by.get("M42")
want_m42 = 1000 + 3000 + 5000 + 3 * cover + len("keep\n") + 7
check(m is not None and m.bytes == want_m42, f"M42 counted once: its runs, star file and its own file ({m and m.bytes} vs {want_m42})")
check(m is not None and [r.bytes for r in m.runs] == sorted((r.bytes for r in m.runs), reverse=True),
      "its runs largest first")
check(by["C2020 F3"].bytes == 2000 + cover_c, "the link back into _processed isn't followed")
check(list(use.by_tool) == ["deepskyproc", "cometproc"] and use.by_tool["cometproc"] == 2000 + cover_c,
      f"by tool, largest first ({use.by_tool})")
other = {label: b for label, _p, b in use.other}
check(other.get(D.OTHER["_calibration"]) == 900 and other.get(D.OTHER["_plans"]) == 400, f"the _ folders ({other})")
check(use.total == want_m42 + 2000 + cover_c + 900 + 400, "the total adds up")
runs_ = {r.path.name: r for r in m.runs}
check(runs_[m42a.name].starred and not runs_[m42a.name].newest, "a starred run is marked, and isn't the night's newest")
check(runs_[m42b.name].newest and runs_[comb.name].newest, "each night's newest run is marked (and the combined one)")
check(D.note(runs_[m42a.name]) == "starred", "the note says starred")
check(use.complete and use.free is not None and use.free > 0, "complete, with the free space")

real = os.scandir


class AsOnWindows:
    """A listing entry as Windows gives it: its stat has no inode, device or link count (#1427)."""

    def __init__(self, e):
        self._e = e

    def __getattr__(self, name):
        return getattr(self._e, name)

    def stat(self, *, follow_symlinks=True):
        s = self._e.stat(follow_symlinks=follow_symlinks)
        kept = {k: getattr(s, k) for k in dir(s) if k.startswith("st_")}      # Windows' file attributes too
        return types.SimpleNamespace(**{**kept, "st_ino": 0, "st_dev": 0, "st_nlink": 0})


class Listing(list):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def windows_scandir(p):
    with real(p) as it:
        return Listing(AsOnWindows(e) for e in it)


os.scandir = windows_scandir
try:
    use_win = D.measure(proc)
finally:
    os.scandir = real
check(use_win.total == use.total, f"listed as on Windows, a hard link is still counted once ({use_win.total} vs {use.total})")


def denied(p):
    if str(p).endswith("C2020 F3"):
        raise PermissionError(13, "denied", str(p))
    return real(p)


os.scandir = denied
try:
    use2 = D.measure(proc)
finally:
    os.scandir = real
check(not use2.complete and any("couldn't be read" in s for s in use2.short), f"an unreadable folder is said ({use2.short})")

use3 = D.measure(proc, cancel=lambda: True)
check(use3.cancelled and not use3.complete and use3.total < use.total, "Cancel stops it and says the figures are short")
use4 = D.measure(base / "nowhere")
check(not use4.complete and use4.total == 0, "no _processed: said, nothing counted")


def window_part() -> None:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("SKIP: PySide6 is not installed (the window part)")
        return
    app = QApplication.instance() or QApplication([])
    from astrogui.ui.diskuse_dialog import DiskUseDialog
    shown = []
    d = DiskUseDialog(proc, reveal=shown.append)
    d.start()
    deadline = time.time() + 30
    while d.usage is None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    check(d.usage is not None and d.tree.topLevelItemCount() == 4, "the dialog lists the targets and the _ folders")
    top = d.tree.topLevelItem(0)
    check(top.text(0) == "M42" and top.childCount() == 3 and "_processed takes" in d.status.text()
          and "free on its disk" in d.status.text(), "largest first, with its runs and the free space")
    check(d.tools_lab.text().startswith("By tool: deepskyproc"), "by tool under it")
    d.tree.setCurrentItem(top.child(0))
    check(d.show_btn.isEnabled() and d.show_selected() and shown and shown[-1] == comb,
          "Show in folder opens the selected run's folder")
    d.reject()

    from astrogui.ui import main_window
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"library": str(base / "Photos"), "tour_seen": True, "tools_dir": str(base / "no tools")}),
        encoding="utf-8")
    w = main_window.MainWindow()
    dlg = w.show_disk_use()
    deadline = time.time() + 30
    while dlg.usage is None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    check(dlg.usage is not None and dlg.usage.processed == proc, "Tools ▸ Disk use… measures the library's _processed")
    dlg.reject()
    w.close()


window_part()

print()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)

"""Finish it yourself… in the Results tab (#1539), with real Qt (offscreen) and made-up runs:

* a run's linear pictures are the ones its tool's info lists, with the formats of one picture on one line;
* a run that did only its last stages shows the stack of the earlier run it used;
* a night of planet captures shows each capture's;
* the button is greyed, and says why, for a run with none;
* the dialog says what has been done to each, and Show in folder shows the chosen file.

    python tests/linear_check.py
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import linear  # noqa: E402
from astrogui.core.discovery import Launcher, Tool  # noqa: E402
from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.ui.cards import GAP, PAD  # noqa: E402
from astrogui.ui.linear_dialog import LinearDialog  # noqa: E402
from astrogui.ui.results_panel import ResultsPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


tmp = Path(tempfile.mkdtemp(prefix="linearcheck_"))
processed = tmp / "_processed"


def entry(kind, of, files, stage=""):
    return {"kind": kind, "of": of, "files": files, "done": f"{of} done", "left": f"{of} left", "stage": stage}


INFO = {"deepskyproc": {"title": "Deep sky", "linear_files": [
            entry("untouched", "All nights together", ["*/combined.fits", "*/combined_float32.tif"], "integrate"),
            entry("prepared", "Ready to stretch", ["*/finished/linear_calibrated.fits"]),
            entry("untouched", "One night", ["stacks/*/stack.fits"], "stacks")]},
        "cometproc": {"title": "Comets", "linear_files": [
            entry("untouched", "The comet", ["stacks/comet/stack.fits"], "stacks"),
            entry("prepared", "Ready to stretch", ["finished/comet_linear_float32.tif", "finished/stars_linear_float32.tif"])]},
        "planetproc": {"title": "Planets", "linear_files": [entry("untouched", "The stack", ["stack_linear.tif"])]},
        "astroplan": {"title": "Planner"}}
tools = {name: Tool(name, tmp, None, Launcher([sys.executable], "python", ""), info) for name, info in INFO.items()}


def run(name: str, tool: str, *files: str, reused: dict | None = None, inside: str = "") -> Path:
    folder = processed / name
    (folder / inside).mkdir(parents=True, exist_ok=True)
    for f in files:
        (folder / inside / f).parent.mkdir(parents=True, exist_ok=True)
        (folder / inside / f).write_bytes(b"0" * 2048)
    (folder / inside / "session.json").write_text(json.dumps({"tool": tool, "reused": reused or {}}), encoding="utf-8")
    return folder


def seen(folder):
    return [(p.of, p.where, [f.name for f in p.files], p.untouched) for p in linear.pictures(folder, tools)]


full = run("M31/combined_processed-20261201-2000_v1.0.0", "deepskyproc", "50mm/combined.fits", "50mm/combined_float32.tif",
           "300mm/combined.fits", "300mm/finished/linear_calibrated.fits")
check(seen(full) == [("All nights together", "300mm", ["combined.fits"], True),
                     ("All nights together", "50mm", ["combined.fits", "combined_float32.tif"], True),
                     ("Ready to stretch", "300mm", ["linear_calibrated.fits"], False)],
      f"a run's pictures, one for each optics, with a picture's formats together: {seen(full)}")
again = run("M31/combined_processed-20261202-2000_v1.0.0", "deepskyproc", "300mm/finished/linear_calibrated.fits", reused={"integrate": str(full)})
check([s[:2] for s in seen(again)] == [("All nights together", "300mm"), ("All nights together", "50mm"), ("Ready to stretch", "300mm")]
      and linear.pictures(again, tools)[0].files[0].is_relative_to(full)
      and linear.pictures(again, tools)[2].files[0].is_relative_to(again),
      "a run that only finished again: the stack it used, in the earlier run, and its own prepared picture")
comet = run("C2020/2026-12-01_processed-20261201-2000_v1.0.0", "cometproc", "stacks/comet/stack.fits")
later = run("C2020/2026-12-01_processed-20261203-2000_v1.0.0", "cometproc", "finished/comet_linear_float32.tif",
            "finished/stars_linear_float32.tif", reused={"stacks": str(comet / "stacks")})
check(seen(later) == [("The comet", "comet", ["stack.fits"], True), ("Ready to stretch", "", ["comet_linear_float32.tif"], False),
                      ("Ready to stretch", "", ["stars_linear_float32.tif"], False)],
      f"two pictures of one format are two pictures; a reused stacks folder is found too: {seen(later)}")
night = run("Jupiter/2026-12-03_processed-20261203-2200_v1.0.0", "planetproc", "stack_linear.tif", inside="cap1")
run("Jupiter/2026-12-03_processed-20261203-2200_v1.0.0", "planetproc", "stack_linear.tif", inside="cap2")
check([s[1] for s in seen(night)] == ["cap1", "cap2"], "a night of captures: one for each capture")
none = run("M42/2026-12-01_processed-20261204-2000_v1.0.0", "deepskyproc")
check("no linear picture" in linear.why_none(none, tools) and not linear.why_none(full, tools), "a run without one says why")
plan = run("Plan/2026-12-01_processed-20261204-2000_v1.0.0", "astroplan")
check("leaves no linear picture" in linear.why_none(plan, tools), "and so does a tool that makes none")
moved = run("M31/combined_processed-20261205-2000_v1.0.0", "deepskyproc", reused={"integrate": str(tmp / "gone")})
check(seen(moved) == [] and linear.why_none(moved, tools), "an earlier run that is gone is no error")

app = QApplication.instance() or QApplication([])
apply_dark_theme(app)
panel = ResultsPanel()
panel.tools = tools
panel.set_root(processed)
panel.show_folder(full)
check(panel.linear_btn.isEnabled(), "the Results tab's button is on for a run that has them")
dlg = panel.open_linear()
check(isinstance(dlg, LinearDialog) and dlg.list.count() == 3 and "combined.fits" in dlg.list.item(0).text()
      and "All nights together, 300mm (1 of 3, untouched)" in dlg.list.item(0).text()
      and "combined.fits (FITS, 2 KB) or combined_float32.tif (TIFF, 2 KB)" in dlg.list.item(1).text().replace("2.0", "2"),
      f"it lists them, with their sizes: {dlg.list.item(0).text()!r}" if dlg else "the dialog opens")
shown = []
dlg.show_file = lambda path, parent=None: shown.append(path)
check(dlg.show_btn.isEnabled() and "All nights together left" in dlg.list.item(0).text(), "the first is chosen, and each says what is left to do")
# each picture is a card of its own, with a gap to the next (#1756)
check("3 pictures to choose from" in dlg.head.text() and "more done" not in dlg.head.text(), f"it says how many there are: {dlg.head.text()!r}")
steps = LinearDialog("x", [linear.pictures(full, tools)[0], linear.pictures(full, tools)[2]])
one = LinearDialog("x", linear.pictures(full, tools)[:1])
check("more done" in steps.head.text() and one.head.isHidden(), "and that they are steps of one picture only when they are; one alone needs no count")


def cards() -> list:
    app.processEvents()
    return [dlg.list.visualItemRect(dlg.list.item(i)) for i in range(3)]


heights = []              # at the widest
for width in (1100, 720, 420):
    dlg.resize(width, 900)
    rects = cards()
    im = dlg.list.viewport().grab().toImage()
    between = [im.pixelColor(rects[0].center().x(), r.bottom() - GAP // 2) for r in rects[:2]]
    inside = im.pixelColor(rects[1].right() - 20, rects[1].bottom() - GAP - 6)
    check(all(c == dlg.list.palette().base().color() for c in between) and inside != between[0], f"{width} px wide: the list shows between two cards")
    check(all(r.width() <= dlg.list.viewport().width() for r in rects), "and no card is wider than the list")
    heights = heights or [r.height() for r in rects]
check(cards()[1].height() > heights[1], "a card grows when its lines wrap")
dlg.list.setFocus()
QTest.keyClick(dlg.list, Qt.Key.Key_Down)
check(dlg.chosen().where == "50mm", "the arrow keys choose the next card")
im = dlg.list.viewport().grab().toImage()
dots = [im.pixelColor(r.left() + 1 + PAD + 6, r.top() + 1 + PAD + 8) for r in cards()]
check(dots[1] != dots[0] and dots[0] == dots[2], "the chosen card has a dot in its ring, so it doesn't rest on the colour")
dlg.list.setCurrentRow(2)
dlg.show_btn.click()
dlg.copy_btn.click()
want = full / "300mm/finished/linear_calibrated.fits"
check(shown == [want], "Show in folder shows the chosen file")
check(Path(QApplication.clipboard().text()) == want, "Copy path copies where it is")
dlg.close()
panel.show_folder(none)
check(not panel.linear_btn.isEnabled() and "no linear picture" in panel.linear_btn.toolTip() and panel.open_linear() is None,
      "greyed for a run with none, and it says why")
shutil.rmtree(tmp, ignore_errors=True)
print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)

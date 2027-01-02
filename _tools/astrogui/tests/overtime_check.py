#!/usr/bin/env python3
"""One target's results from different nights, side by side in date order (#232).

    python tests/overtime_check.py

A `_processed` folder with runs of one target over three years (a night run twice, a combined run, a run with no
cover and one with no picture at all), and another target. The Qt-free part (astrogui.core.overtime): the
nights in date order, each with its newest run and its picture. With real Qt (offscreen): the dialog, and the
Over time… button in Results. The Qt part prints SKIP when PySide6 isn't installed.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

from astrogui.core import overtime  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


processed = Path(tempfile.mkdtemp(prefix="overtime_")) / "_processed"


def make_run(obj, night_dir, stamp, version="1.8.0", date=None, cover=True, finished=True, tool="deepskyproc",
             base=None):
    run = processed / obj / night_dir / f"{base or night_dir}_processed-{stamp}_v{version}"
    run.mkdir(parents=True)
    if date is not None:
        (run / "session.json").write_text(json.dumps({"date": date, "tool": tool, "version": version}))
    if finished:
        (run / "finished").mkdir()
        (run / "finished" / "natural.jpg").write_bytes(b"")
        (run / "finished" / "bold.jpg").write_bytes(b"")
    if cover:
        (run / "cover.json").write_text(json.dumps({"picture": "finished/natural.jpg"}))
    return run


r2022 = make_run("M31", "2022-10-01", "20221002-0900", "1.0.0", date="2022-10-01")
r2023a = make_run("M31", "2023-09-20", "20230921-0900", "1.4.0", date="2023-09-20")
r2023b = make_run("M31", "2023-09-20", "20240105-2100", "1.6.0", date="2023-09-20", cover=False)  # again, later
r2024 = make_run("M31", "2024-11-02", "20241103-0800", "1.8.0", date=None, finished=False, cover=False)  # no picture
(r2024 / "stack.jpg").write_bytes(b"")
r2025 = make_run("M31", "2025-08-30", "20250831-0800", "1.8.0", date=None, finished=False, cover=False)
comb = make_run("M31", "combined", "20250901-1000", "1.8.0", date="combined")
make_run("M42", "2024-01-05", "20240106-0100", date="2024-01-05")
(processed / "_tmp").mkdir()

# ---------------------------------------------------------------- the nights (Qt-free)
nights = overtime.nights_of(processed, "M31")
check([n.night for n in nights] == ["2022-10-01", "2023-09-20", "2024-11-02", "2025-08-30"],
      f"one target's nights, oldest first, a combined run left out ({[n.night for n in nights]})")
by = {n.night: n for n in nights}
check(by["2023-09-20"].run.path == r2023b and by["2023-09-20"].earlier == 1,
      "a night processed twice shows its newest run, and counts the earlier one")
check(by["2022-10-01"].picture == r2022 / "finished" / "natural.jpg", "the run's cover picture")
check(by["2023-09-20"].picture == r2023b / "finished" / "bold.jpg", "no cover: the first finished picture")
check(by["2024-11-02"].picture == r2024 / "stack.jpg", "no finished folder: the first picture in the run")
check(by["2025-08-30"].picture is None, "a run with no picture yet has none")
check(by["2024-11-02"].tool == "" and by["2022-10-01"].tool == "deepskyproc",
      "the tool from session.json, when it is there (the night from the folder's name otherwise)")
check(by["2022-10-01"].caption == "2022-10-01\ndeepskyproc v1.0.0"
      and "1 earlier run" in by["2023-09-20"].caption, "each night's caption")
check(overtime.night_of(overtime.parse_run(comb, processed)) == "", "a combined run has no one night")
check(overtime.targets(processed) == ["M31", "M42"], "the targets with results (not _tmp)")
check(overtime.nights_of(processed, "Nothing") == [] and overtime.nights_of(processed, "") == [],
      "a target with no runs has no nights")

# ---------------------------------------------------------------- the dialog (real Qt)
try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    print()
    print("FAILED: " + "; ".join(fails) if fails else "All over-time checks passed.")
    sys.exit(1 if fails else 0)

app = QApplication.instance() or QApplication(sys.argv)
img = QImage(1200, 800, QImage.Format.Format_RGB32)
img.fill(QColor(90, 90, 90))
for p in (r2022 / "finished" / "natural.jpg", r2023b / "finished" / "bold.jpg", r2024 / "stack.jpg"):
    img.save(str(p), "JPG", 90)

from astrogui.ui.overtime_dialog import OverTimeDialog  # noqa: E402
from astrogui.ui.results_panel import ResultsPanel  # noqa: E402

dlg = OverTimeDialog(processed, "M31")
dlg.show()
app.processEvents()
check(dlg.list.count() == 4 and dlg.list.item(0).text().startswith("2022-10-01"), "the dialog shows the nights in order")
check(not dlg.list.item(0).icon().isNull() and dlg.list.item(3).icon().isNull(), "with each night's picture")
check("4 nights" in dlg.head.text() and "2022-10-01 to 2025-08-30" in dlg.head.text(), f"its heading: {dlg.head.text()}")
check(dlg.list.currentRow() == 3, "the newest night is selected")
opened = []
dlg.open_run.connect(opened.append)
dlg.list.setCurrentRow(1)
dlg.open_btn.click()
check(opened == [str(r2023b)], "Show in Results opens that night's run")
dlg.target.setCurrentText("M42")
app.processEvents()
check(dlg.list.count() == 1 and "M42 over time" == dlg.windowTitle(), "another target from the list")
dlg.close()

rp = ResultsPanel()
rp.set_root(processed)
rp.show_folder(r2022)
app.processEvents()
check(rp.run_row.offers(rp.overtime_btn), "Results offers Over time… for a target with several nights")
d = rp.open_over_time()
check(d is not None and d.target.currentText() == "M31" and d.list.count() == 4, "...which opens that target")
shown = []
rp.select_folder = shown.append
d.open_run.disconnect()
d.open_run.connect(rp.select_folder)
d.list.setCurrentRow(0)
d.open_btn.click()
check(shown == [str(r2022)], "...and a night opens in Results")
d.close()
rp.show_folder(processed / "M42" / "2024-01-05" / "2024-01-05_processed-20240106-0100_v1.8.0")
check(not rp.run_row.offers(rp.overtime_btn), "a target with one night doesn't")

print()
print("FAILED: " + "; ".join(fails) if fails else "All over-time checks passed.")
sys.exit(1 if fails else 0)

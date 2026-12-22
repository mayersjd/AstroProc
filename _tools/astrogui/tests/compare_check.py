"""Compare two runs (#213): their pictures over each other with a before/after slider, or side by side, and the
settings that differ, in one window (real Qt, offscreen).

    python tests/compare_check.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QMouseEvent
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import runs  # noqa: E402
from astrogui.ui.compare_dialog import CompareDialog, fit  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def picture(p: Path, colour, w=400, h=200) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(*colour))
    img.save(str(p))
    return p


app = QApplication.instance() or QApplication([])
TOOLS = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp(prefix="comparecheck_"))
proc = tmp / "lib" / "_processed"
a = proc / "M42" / "combined_processed-20261205-2100_v1.5.0"
b = proc / "M42" / "combined_processed-20261201-2100_v1.4.0"
picture(a / "finished" / "natural.jpg", (200, 30, 30))          # this run: red
picture(a / "finished" / "hdr.jpg", (30, 30, 200))
picture(b / "finished" / "hdr.jpg", (30, 200, 30), 800, 400)    # the other run: green, twice the size
picture(b / "finished" / "natural.jpg", (30, 200, 30), 800, 400)
(a / "cover.json").write_text(json.dumps({"tool": "deepskyproc", "picture": "finished/natural.jpg"}))
look = {"stretch": "normal", "saturation": 1.25}
(a / "report.json").write_text(json.dumps({"options": {**look, "stretch": "gentle"}}))
(b / "report.json").write_text(json.dumps({"options": look}))
run_a, run_b = runs.parse_run(a, proc), runs.parse_run(b, proc)

dlg = CompareDialog(TOOLS, run_a, run_b, processed=proc)
dlg.resize(900, 700)
dlg.show()
app.processEvents()
check(dlg.windowTitle() == "Compare runs" and "This run" in dlg.head.text(), "one window: Compare runs")
check(dlg.pick_a.currentText() == "finished/natural.jpg", f"this run's cover first ({dlg.pick_a.currentText()})")
check(dlg.pick_b.currentText() == "finished/natural.jpg",
      f"the other run's picture of the same name, so the same look is compared ({dlg.pick_b.currentText()})")
check(not dlg.view.a.isNull() and not dlg.view.b.isNull(), "both pictures are read")
check(dlg.mode_btns["Slider"].isChecked() and dlg.slider.isEnabled() and dlg.view.split == 0.5, "Slider to begin with, at half")


def colour_at(x_frac: float) -> QColor:
    img = dlg.view.grab().toImage()
    r = dlg.view.frame()
    return QColor(img.pixel(int(r.x() + r.width() * x_frac), int(r.center().y())))


left, right = colour_at(0.25), colour_at(0.75)
check(left.red() > 150 and right.green() > 150, f"this run left of the line, the other right of it ({left.name()}, {right.name()})")
dlg.slider.setValue(900)
app.processEvents()
check(abs(dlg.view.split - 0.9) < 1e-6 and colour_at(0.75).red() > 150, "the slider moves the line")
r = dlg.view.frame()
pos = QPointF(r.x() + r.width() * 0.2, r.center().y())
ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos, pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier)
dlg.view.mousePressEvent(ev)
check(abs(dlg.view.split - 0.2) < 0.01 and dlg.slider.value() == 200, "a click on the picture moves the line, and the slider")
check(fit(dlg.view.b.size(), r).size() == r.size(), "a bigger picture of the other run fills the same place")
dlg.mode_btns["Side by side"].click()
app.processEvents()
check(dlg.view.side_by_side and not dlg.slider.isEnabled(), "Side by side; the slider is off")
img = dlg.view.grab().toImage()
w, h = img.width(), img.height()
check(QColor(img.pixel(w // 4, h // 2)).red() > 150 and QColor(img.pixel(3 * w // 4, h // 2)).green() > 150,
      "this run on the left, the other on the right")
dlg.pick_a.setCurrentIndex(dlg.pick_a.findText("finished/hdr.jpg"))
app.processEvents()
check(QColor(dlg.view.grab().toImage().pixel(w // 4, h // 2)).blue() > 150, "another picture of this run, picked")
check(dlg.table.rowCount() == 1 and dlg.table.item(0, 0).text() == "finish.stretch"
      and "1 setting differ" in dlg.settings_head.text(), "the settings that differ, below")
dlg.close()

bare = proc / "M42" / "2026-11-01_processed-20261101-2000_v1.3.0"
bare.mkdir(parents=True)
d2 = CompareDialog(TOOLS, run_a, runs.parse_run(bare, proc), processed=proc)
d2.show()
app.processEvents()
check(d2.pick_b.count() == 0 and d2.view.b.isNull() and not d2.view.a.isNull(),
      "a run with no picture: its side says so, the other still shows")
d2.close()

print()
print("ALL OK" if not fails else f"FAILED: {len(fails)}")
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""A click on a finished picture says which known object is there (#1291).

    python tests/chartobjects_check.py

A finished folder as deepskyproc writes it (report.json's chart.objects and crop) and one as cometproc does
(finish.json's objects); then the Qt-free lookup (astrogui.core.chartobjects), and the picture viewer with real
Qt (offscreen): real clicks on an object, on bare sky and at the end of a drag. The objects and the pictures
are made here. The Qt part prints SKIP when PySide6 isn't installed.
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

from astrogui.core import chartobjects as CO  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


OBJECTS = [
    {"name": "M 42", "label": "M 42 Great Orion Nebula", "type": "cluster with nebula", "x": 800.0, "y": 500.0,
     "ra_deg": 83.822, "dec_deg": -5.391, "size_arcmin": 90.0, "magnitude": 4.0},
    {"name": "Hatysa", "label": "Hatysa", "type": "star", "x": 820.0, "y": 620.0, "ra_deg": 83.858, "dec_deg": -5.91,
     "magnitude": 2.8, "list": "stars", "note": "ι Ori"},
    {"name": "(1025) Riema", "label": "(1025) Riema  mag 15.9", "type": "asteroid", "x": 1500.0, "y": 900.0, "ra_deg": 81.617,
     "dec_deg": -7.475, "magnitude": 15.9, "list": "asteroids", "approximate": True, "motion_arcsec_h": 60.5},
    {"name": "LDN 1641", "label": "LDN 1641", "type": "dark nebula", "x": 300.0, "y": 850.0, "ra_deg": 84.5, "dec_deg": -7.0,
     "size_arcmin": 60.0, "list": "ldn", "note": "opacity 4 of 6"},
]
root = Path(tempfile.mkdtemp(prefix="objects_"))
deep, comet = root / "deep" / "finished", root / "comet" / "finished"
deep.mkdir(parents=True)
comet.mkdir(parents=True)
(deep / "report.json").write_text(json.dumps({"crop": {"rows": [0, 1000], "cols": [0, 1600], "size": [1600, 1000]},
                                              "chart": {"objects": OBJECTS, "scale_arcsec_px": 12.0}}), encoding="utf-8")
(comet / "finish.json").write_text(json.dumps({"crop": {"x": [100, 900], "y": [50, 650]}, "objects": OBJECTS[1:2],
                                               "sky": {"solved_scale_arcsec_px": 5.0}}), encoding="utf-8")

# ---------------------------------------------------------------- which pictures, and what is where
full = CO.load(deep / "natural.jpg", 1600, 1000)
check(full is not None and full.at(1503, 905, 24)["name"] == "(1025) Riema", "an object is found near its middle")
check(full.at(815, 615, 24)["name"] == "Hatysa", "the nearest one, inside a larger object's outline")
check(full.at(620, 480, 24)["name"] == "M 42", "a click inside an outline finds the object")
check(full.at(1200, 100, 24) is None, "bare sky: nothing")
half = CO.load(deep / "chart.jpg", 800, 500)
check(half is not None and half.at(750, 450, 12)["name"] == "(1025) Riema" and abs(half.radius(OBJECTS[0]) - 112.5) < 0.1,
      "chart.jpg can be smaller: places and sizes follow")
check(CO.load(deep / "compare.jpg", 700, 440) is None and CO.load(deep / "background_model.jpg", 800, 500) is None,
      "pictures of another size: nothing")
check(CO.load(comet / "composite.jpg", 800, 600).at(820, 620, 5)["name"] == "Hatysa", "cometproc's pictures too")
check(CO.load(comet / "tail_sun_right.jpg", 800, 600) is None, "not the picture that is turned")
check(CO.load(root / "natural.jpg", 1600, 1000) is None, "a folder with no report: nothing")
(root / "report.json").write_text("{not json", encoding="utf-8")
check(CO.load(root / "natural.jpg", 1600, 1000) is None, "a damaged report: nothing, no error")
(root / "report.json").write_text(json.dumps({"crop": {"size": [1600, 1000]}, "chart": {"objects": [
    {"name": "NGC 1977", "label": "NGC 1977", "type": "nebula", "x": 10.0, "y": 10.0}]}}), encoding="utf-8")
old = CO.load(root / "natural.jpg", 1600, 1000)
check(old is not None and CO.text(old.at(12, 12, 24)) == ["NGC 1977", "Nebula"], "an earlier run's shorter list still works")

# ---------------------------------------------------------------- the words
check(CO.text(OBJECTS[0]) == ["M 42 Great Orion Nebula", "Cluster with nebula, 1.5° across, magnitude 4.0",
                              "RA 05h 35.3m, Dec −05° 23′"], f"a nebula ({CO.text(OBJECTS[0])})")
check(CO.text(OBJECTS[1])[1] == "Star ι Ori, magnitude 2.8", f"a star ({CO.text(OBJECTS[1])})")
t = CO.text(OBJECTS[2])
check(t[0] == "(1025) Riema" and t[1] == "Asteroid, magnitude 15.9, moving 60″ an hour"
      and t[2].endswith("at the middle of the captures (approximate)"), f"an asteroid ({t})")
check(CO.text(OBJECTS[3])[1] == "Dark nebula, 60′ across, Lynds's list of dark nebulae (opacity 4 of 6)",
      f"a dark nebula ({CO.text(OBJECTS[3])})")
check(CO._place(359.9999, -0.001) == "RA 00h 00.0m, Dec +00° 00′", "positions round without 24h or −0°")

# ---------------------------------------------------------------- the viewer (real Qt)
try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QToolTip
except ImportError:
    print("SKIP: PySide6 is not installed (the viewer part)")
    QApplication = None
if QApplication is not None:
    app = QApplication.instance() or QApplication(sys.argv)
    shown = []
    QToolTip.showText = staticmethod(lambda pos, text, *a, **k: shown.append(text))
    QToolTip.hideText = staticmethod(lambda: shown.append(None))
    from astrogui.ui.results_panel import ImageViewer

    for name, w, h in (("natural.jpg", 1600, 1000), ("compare.jpg", 700, 440)):
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(QColor(20, 20, 30))
        img.save(str(deep / name))
    v = ImageViewer([str(deep / "natural.jpg"), str(deep / "compare.jpg")], 0)
    v.resize(900, 700)
    v.show()
    app.processEvents()
    pic = v if hasattr(v, "view") else v.tabs.widget(0) if hasattr(v, "tabs") else v.findChildren(object)[0]
    from astrogui.ui.file_viewer import PictureView
    pic = pic if isinstance(pic, PictureView) else v.findChild(PictureView)
    port = pic.view.viewport()

    def on(x, y):
        return pic.view.mapFromScene(x, y)

    check("Click an object" in pic.line, "the line under the picture says that objects can be clicked")
    QTest.mouseClick(port, Qt.MouseButton.LeftButton, pos=on(1500, 900))
    check(shown[-1] and shown[-1].startswith("(1025) Riema\nAsteroid"), "a click on an asteroid says what it is")
    check(pic.ring is not None and abs(pic.ring.rect().center().x() - 1500) < 1 and "(1025) Riema" in (pic.lab.toolTip() or pic.lab.text()),
          "it is ringed, and the line under the picture says it too")
    first = pic.ring
    QTest.mouseClick(port, Qt.MouseButton.LeftButton, pos=on(600, 480))
    check(shown[-1].startswith("M 42") and pic.ring is not first and abs(pic.ring.rect().width() - 450) < 1,
          "the ring moves to the next one, as large as the object")
    QTest.mouseClick(port, Qt.MouseButton.LeftButton, pos=on(1250, 60))
    check(shown[-1] is None and pic.ring is None and "Click an object" in (pic.lab.toolTip() or pic.lab.text()), "bare sky clears it")
    n = len(shown)
    QTest.mousePress(port, Qt.MouseButton.LeftButton, pos=on(1500, 900) - QPoint(60, 0))
    QTest.mouseMove(port, on(1500, 900))
    QTest.mouseRelease(port, Qt.MouseButton.LeftButton, pos=on(1500, 900))
    check(not any(shown[n:]), "dragging the picture isn't a click")
    pic.step(1)
    check(pic.objects is None and "Click an object" not in pic.line, "a picture without them has no hint")
    QTest.mouseClick(port, Qt.MouseButton.LeftButton, pos=on(300, 200))
    check(pic.ring is None, "and a click there does nothing")
    pic.step(1)
    check(pic.ring is None and pic.objects is not None, "back at the first one, no old ring")
    v.close()

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)

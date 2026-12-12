#!/usr/bin/env python3
"""A contact sheet's thumbnails say why each frame was rejected, on hover (#225).

    python tests/contactsheet_check.py

A night's folder as the frame tools write it (contact_sheets/tiles.json and manifest.csv); then the Qt-free
lookup (astrogui.core.contactsheet), and the picture viewer with real Qt (offscreen): pointing at a rejected
frame shows its reasons, between thumbnails shows nothing. The viewer part prints SKIP when PySide6 isn't
installed.
"""
import csv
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

from astrogui.core import contactsheet  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# A night's folder as deepskyproc writes it (astrocore.inventory.write_contact_sheets and write_manifest; their
# side is tested in astrocore's test_contact_sheet_tiles.py): sheets of 6 columns of 60 x 40 thumbnails, each
# with 52 pixels of labels under it, 6 pixels apart.
night = Path(tempfile.mkdtemp(prefix="sheet_")) / "2026-01-15_processed"
(night / "contact_sheets").mkdir(parents=True)
TW, TH, PAD = 60, 40 + 52, 6
FIELDS = ["path", "cls", "auto_class", "quality", "notes"]
FRAMES = [  # name, cls, auto_class, quality, notes
    ("IMG_0000.CR2", "light", "light", "ok", ""),
    ("IMG_0001.CR2", "reject", "reject", "soft (FWHM 5.1 vs 3.0 px); elongated stars (1.62: trailing/wind?)", ""),
    ("IMG_0002.CR2", "reject", "reject", "few stars (6 vs 40: cloud/haze?)", "satellite trail"),
    ("IMG_0003.CR2", "reject", "light", "ok", ""),                                     # rejected by hand
    ("IMG_0004.CR2", "light", "reject", "bright sky (1.6x median)", ""),               # put back by hand
]


def path_of(name):
    return f"/library/M31/2026-01-15/{name}"


def write_manifest(frames=FRAMES):
    with open(night / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for name, cls, auto, quality, notes in frames:
            w.writerow({"path": path_of(name), "cls": cls, "auto_class": auto, "quality": quality, "notes": notes})


def tiles(names):
    return [{"x": PAD + (i % 6) * (TW + PAD), "y": PAD + (i // 6) * (TH + PAD), "w": TW, "h": TH,
             "path": path_of(n), "name": n} for i, n in enumerate(names)]


def write_tiles():
    (night / "contact_sheets" / "tiles.json").write_text(json.dumps({"version": 1, "sheets": {
        "reject.jpg": tiles([f[0] for f in FRAMES if f[1] == "reject"]),
        "light.jpg": tiles([f[0] for f in FRAMES if f[1] == "light"])}}))


write_manifest()
write_tiles()
reject_jpg = night / "contact_sheets" / "reject.jpg"
reject_jpg.write_bytes(b"")              # the picture itself is drawn in the viewer part

# ---------------------------------------------------------------- the lookup (Qt-free)
sheet = contactsheet.load(reject_jpg)
check(sheet is not None and len(sheet.tiles) == 3, "the reject sheet's three thumbnails are known")


def centre(name, s=sheet):
    t = next(t for t in s.tiles if t["name"] == name)
    return t["x"] + t["w"] / 2, t["y"] + t["h"] / 2


text = sheet.text_at(*centre("IMG_0001.CR2"))
check(text == "IMG_0001.CR2: reject\nRejected because:\n• soft (FWHM 5.1 vs 3.0 px)\n"
              "• elongated stars (1.62: trailing/wind?)", f"a rejected frame: its reasons, one a line ({text!r})")
text = sheet.text_at(*centre("IMG_0002.CR2"))
check("few stars (6 vs 40: cloud/haze?)" in text and text.endswith("satellite trail"), f"and its notes ({text!r})")
text = sheet.text_at(*centre("IMG_0003.CR2"))
check(text == "IMG_0003.CR2: reject\nRejected: set by hand (measured as light)", f"rejected by hand ({text!r})")
check(sheet.text_at(1, 1) is None, "between the thumbnails: nothing")
light = contactsheet.load(night / "contact_sheets" / "light.jpg")
text = light.text_at(*centre("IMG_0004.CR2", light))
check("Graded as poor:\n• bright sky (1.6x median)" in text and "Class set by hand (measured as reject)" in text,
      f"a frame put back by hand says so ({text!r})")
text = light.text_at(*centre("IMG_0000.CR2", light))
check(text == "IMG_0000.CR2: light", f"a good frame: its name and class ({text!r})")

# the manifest is read when the sheet is opened: a class changed by hand since shows as it now is
write_manifest([(n, "light" if n == "IMG_0002.CR2" else c, a, q, no) for n, c, a, q, no in FRAMES])
text = contactsheet.load(reject_jpg).text_at(*centre("IMG_0002.CR2"))
check(text.startswith("IMG_0002.CR2: light\nGraded as poor:") and "Class set by hand" in text,
      f"a class changed in manifest.csv since shows as it now is ({text!r})")
write_manifest()

# a library that moved: the manifest's paths no longer match the tiles', the file names still do
moved = contactsheet.Sheet([{**t, "path": "/elsewhere/" + t["name"]} for t in sheet.tiles], sheet.rows)
check(moved.text_at(*centre("IMG_0001.CR2")).startswith("IMG_0001.CR2: reject"), "found by name after a move")
(night / "contact_sheets" / "other.jpg").write_bytes(b"")
check(contactsheet.load(night / "contact_sheets" / "other.jpg") is None, "a picture with no tiles: nothing to show")
check(contactsheet.load(night / "stack.jpg") is None, "a picture with no tiles.json beside it: nothing to show")
(night / "contact_sheets" / "tiles.json").write_text("{not json")
check(contactsheet.load(reject_jpg) is None, "a damaged tiles.json: nothing to show, no error")
write_tiles()
(night / "manifest.csv").unlink()
check(contactsheet.load(reject_jpg).text_at(*centre("IMG_0001.CR2")) == "IMG_0001.CR2\nNot in manifest.csv",
      "no manifest.csv: the name and that it isn't there")
write_manifest()

# ---------------------------------------------------------------- the viewer (real Qt)
try:
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QColor, QImage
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

    img = QImage(6 * (TW + PAD) + PAD, TH + 2 * PAD, QImage.Format.Format_RGB32)
    img.fill(QColor(24, 24, 24))
    img.save(str(reject_jpg))
    stack = night / "stack.jpg"
    img.save(str(stack))
    dlg = ImageViewer([str(stack), str(reject_jpg)], 1)
    dlg.show()
    app.processEvents()
    check(dlg.sheet is not None and "Point at a frame" in dlg.lab.text(),
          "a contact sheet opens with its thumbnails known, and says to point at a frame")
    shown.clear()
    dlg._hover(QPointF(*centre("IMG_0001.CR2")), QPoint(0, 0))
    check(shown and shown[-1] and shown[-1].startswith("IMG_0001.CR2: reject\nRejected because:"),
          "pointing at a rejected frame shows why")
    dlg._hover(QPointF(1, 1), QPoint(0, 0))
    check(shown[-1] is None, "between the thumbnails the tip goes")
    # through the view itself: a real mouse move over the frame, at the view's own scale
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    shown.clear()
    vp = dlg.view.mapFromScene(QPointF(*centre("IMG_0002.CR2")))
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(vp), QPointF(dlg.view.viewport().mapToGlobal(vp)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(dlg.view.viewport(), ev)
    app.processEvents()
    check(shown and shown[-1] and shown[-1].startswith("IMG_0002.CR2: reject"),
          f"a mouse move over the view finds the frame at the view's scale ({shown[-1:]!r})")
    dlg.step(-1)
    shown.clear()
    dlg._hover(QPointF(*centre("IMG_0001.CR2")), QPoint(0, 0))
    check(dlg.sheet is None and not any(shown) and "Point at" not in dlg.lab.text(), "another picture: no tips")
    dlg.close()

if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nALL OK")

#!/usr/bin/env python3
"""The file viewer (#81): result files open inside AstroProc, a tab each.

    python tests/fileview_check.py

First the Qt-free loaders (astrogui.core.fileview): a CSV saved without edits is byte-identical, an edited
save changes only that cell and leaves a .bak, a file changed on disk is caught; the JSON tree's rows;
16-bit and 32-bit TIFF and FITS (a compressed, multi-part file too) stretched to 8 bits; SER, NPY and NPZ
summaries from their headers. Then the window with real Qt (offscreen): each kind opens in its own tab, a
file already open shows its tab, a CSV in a run that is still being written is read-only and says why,
and saving over a file changed on disk asks first. The files are made here, with no metadata. The Qt part
prints SKIP when PySide6 isn't installed, the TIFF and FITS parts when numpy or astropy isn't.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

from astrogui.core import fileview as FV  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


d = Path(tempfile.mkdtemp(prefix="fileview_"))

# ------------------------------------------------------------------------------------------ CSV
SRC = (b'\xef\xbb\xbfpath,cls,notes\r\n"M31, frame 1.CR2",light,\r\nM31_2.CR2,reject,"two\r\nlines, ""quoted"""\r\n'
       b'M31_3.CR2;x,light,ok')
csv_path = d / "manifest.csv"
csv_path.write_bytes(SRC)
doc = FV.read_csv(csv_path)
check(doc.rows[1][0] == "M31, frame 1.CR2" and doc.rows[2][2] == 'two\r\nlines, "quoted"' and doc.bom
      and doc.delimiter == ",", "a CSV reads with its byte-order mark, quoted commas and a field over two lines")
FV.save_csv(doc, [list(r) for r in doc.rows])
check(csv_path.read_bytes() == SRC, "saved without edits, it is byte-identical")
rows = [list(r) for r in doc.rows]
rows[3][1] = "reject"
FV.save_csv(doc, rows)
check(csv_path.read_bytes() == SRC.replace(b"M31_3.CR2;x,light,ok", b"M31_3.CR2;x,reject,ok"),
      "an edited save changes only that cell (the other records keep their bytes and line endings)")
check((d / "manifest.csv.bak").read_bytes() == SRC, "the file as it was is in manifest.csv.bak")
time.sleep(0.02)
csv_path.write_bytes(csv_path.read_bytes() + b"\r\n")
try:
    FV.save_csv(doc, rows)
    check(False, "a file changed on disk since it was read is caught")
except FV.ChangedOnDisk:
    check(True, "a file changed on disk since it was read is caught")
lf = d / "unix.csv"
lf.write_bytes(b"a;b\n1;2\n3;4\n")
ldoc = FV.read_csv(lf)
FV.save_csv(ldoc, [["a", "b"], ["1", "9"], ["3", "4"]])
check(lf.read_bytes() == b"a;b\n1;9\n3;4\n", "a semicolon CSV with LF endings keeps both")

# ----------------------------------------------------------------------------------------- JSON
report = {"tool": "planetproc", "status": "ok", "stacks": [{"id": "a", "frames": 120}, {"id": "b"}], "n": None}
jp = d / "report.json"
jp.write_text(json.dumps(report), encoding="utf-8")
value, _text, err = FV.read_json(jp)
rows = FV.json_rows(value)
check(err is None and ("stacks", "[2]", report["stacks"]) in rows and ("n", "null", None) in rows,
      "a JSON file's rows: lists and objects with their sizes, values as JSON")
bad = d / "bad.json"
bad.write_text("{not json", encoding="utf-8")
check(FV.read_json(bad)[2] is not None, "a file that isn't JSON says why")

# --------------------------------------------------------------------------------- summaries
try:
    import numpy as np
except ImportError:
    np = None
    print("SKIP: numpy is not installed (summaries, TIFF and FITS)")
if np is not None:
    a = np.random.default_rng(1).random((40, 60)).astype(np.float32) ** 4
    np.save(d / "noise.npy", a)
    np.savez(d / "arrays.npz", stack=a, frames=np.arange(7))
    check(FV.summary(d / "noise.npy")[0] == "numpy array: 40 x 60, float32", "an NPY file's shape and type")
    check(FV.summary(d / "arrays.npz")[:3] == ["numpy archive: 2 arrays", "stack: 40 x 60, float32", "frames: 7, int64"],
          "an NPZ file's arrays")
    head = (b"LUCAM-RECORDER" + struct.pack("<7i", 0, 8, 0, 640, 480, 8, 300) + b"\0" * 40
            + b"Camera X".ljust(40, b"\0") + b"\0" * 56)
    (d / "jupiter.ser").write_bytes(head + bytes(640 * 480))
    check(FV.summary(d / "jupiter.ser")[:2] == ["SER video: 300 frames of 640 x 480, 8-bit, Bayer RGGB", "Camera: Camera X"],
          "a SER video's frames, size and colour from its header")
    u8, note = FV.stretch(a)
    check(u8.dtype == np.uint8 and u8.shape == a.shape and "asinh" in note and u8.max() == 255,
          "linear data is stretched (asinh) to 8 bits")

try:
    from astropy.io import fits
except ImportError:
    fits = None
    print("SKIP: astropy is not installed (FITS)")
if fits is not None and np is not None:
    data = (a * 3000).astype(np.int16)
    fits.HDUList([fits.PrimaryHDU(), fits.CompImageHDU(data, name="SCI"),
                  fits.BinTableHDU.from_columns([fits.Column(name="x", format="E", array=np.arange(3.0))])]
                 ).writeto(d / "compressed.fits", overwrite=True)
    fv = FV.read_fits(d / "compressed.fits")
    check(fv.data is not None and fv.data.shape == (40, 60) and np.array_equal(fv.data, data) and len(fv.parts) == 3
          and "part 1" in fv.note, "a compressed, multi-part FITS file: its picture, header and parts")
    fits.writeto(d / "colour.fits", np.random.default_rng(2).random((3, 20, 30)).astype(np.float32), overwrite=True)
    check(FV.stretch(FV.read_fits(d / "colour.fits").data)[0].shape == (20, 30, 3), "a 3-plane FITS cube shows in colour")
    fits.HDUList([fits.PrimaryHDU(), fits.BinTableHDU.from_columns([fits.Column(name="x", format="E",
                                                                                array=np.arange(3.0))])]
                 ).writeto(d / "table.fits", overwrite=True)
    check(FV.read_fits(d / "table.fits").data is None, "a FITS file of tables only has no picture, and says so")

# ---------------------------------------------------------------------------------- the window
try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the window part)")
    QApplication = None
if QApplication is not None:
    app = QApplication.instance() or QApplication(sys.argv)
    from astrogui.ui import file_viewer as UI

    asked = []
    answer = {"value": True}
    UI.ask_choice = lambda parent, title, text, yes, no: asked.append((title, text)) or answer["value"]
    for name in ("final.png", "preview.jpg"):
        img = QImage(64, 48, QImage.Format.Format_RGB32)
        img.fill(QColor(40, 40, 40))
        img.save(str(d / name))
    (d / "notes.md").write_text("# Notes\n\nA *night*.", encoding="utf-8")
    (d / "run.log").write_text("\n".join(f"line {i}" for i in range(400)) + "\nthe end", encoding="utf-8")
    (d / "index.html").write_text("<h1>Index</h1><p>runs</p>", encoding="utf-8")
    csv_path.write_bytes(SRC)
    writing = {"on": False}
    viewer = UI.FileViewer(writing=lambda p: writing["on"])
    files = [d / n for n in ("final.png", "report.json", "manifest.csv", "notes.md", "run.log", "index.html")]
    if np is not None:
        files += [d / "noise.npy", d / "jupiter.ser"]
    for f in files:
        viewer.open_file(f, [str(d / "final.png"), str(d / "preview.jpg")])
    viewer.show()
    app.processEvents()
    names = [viewer.tabs.tabText(i) for i in range(viewer.tabs.count())]
    check(names == [f.name for f in files], f"each file opens in its own tab ({names})")
    kinds = [type(viewer.tabs.widget(i)).__name__ for i in range(viewer.tabs.count())]
    check(kinds[:6] == ["PictureView", "JsonTab", "CsvTab", "RichTab", "TextTab", "RichTab"],
          f"each kind in its own view ({kinds})")
    viewer.open_file(d / "report.json")
    check(viewer.tabs.count() == len(files) and viewer.tabs.currentIndex() == 1, "a file already open shows its tab")
    pic = viewer.tabs.widget(0)
    pic.step(1)
    check(pic.path.endswith("preview.jpg") and viewer.tabs.tabText(0) == "preview.jpg",
          "Right on a picture shows the folder's next picture, and the tab follows")
    from PySide6.QtWidgets import QApplication as _QA, QPushButton as _QB
    check(pic.copy_picture() and not _QA.clipboard().image().isNull(), "Copy picture puts the picture on the clipboard (#221)")
    copy = next(b for b in viewer.tabs.widget(1).findChildren(_QB) if b.text() == "Copy path")
    copy.click()
    check(_QA.clipboard().text() == str(d / "report.json"), "every tab has Copy path, which copies the file's path (#221)")
    log = viewer.tabs.widget(4)
    check(log.text.textCursor().atEnd(), "a log opens at its end")
    log.find.setText("line 12")
    check(log.find_next() and log.text.textCursor().selectedText() == "line 12", "Find finds in a text file")
    js = viewer.tabs.widget(1)
    check(js.tree.topLevelItemCount() == 4 and js.tree.topLevelItem(2).childCount() == 2, "a JSON file as a tree")
    md = viewer.tabs.widget(3)
    check("Notes" in md.browser.toPlainText() and "#" not in md.browser.toPlainText(), "Markdown is rendered")

    tab = viewer.tabs.widget(2)
    check(not tab.save_btn.isEnabled(), "Save is greyed until a cell is edited")
    tab.model.item(2, 1).setText("reject")
    app.processEvents()
    check(tab.save_btn.isEnabled() and viewer.tabs.tabText(2).endswith("*"), "an edit enables Save and marks the tab")
    tab.table.sortByColumn(0, UI.Qt.SortOrder.DescendingOrder)
    check(tab.save() and csv_path.read_bytes() == SRC.replace(b"M31_3.CR2;x,light,ok", b"M31_3.CR2;x,reject,ok"),
          "saving a sorted table writes the file in its own order, with only the edited cell changed")
    check(not viewer.tabs.tabText(2).endswith("*"), "after saving, the tab is no longer marked")
    time.sleep(0.02)
    csv_path.write_bytes(csv_path.read_bytes() + b"\r\n")
    tab.model.item(0, 2).setText("checked")
    answer["value"] = False
    asked.clear()
    check(not tab.save() and asked and "changed on disk" in asked[-1][1],
          "saving over a file changed on disk asks first, and doesn't save on no")
    answer["value"] = True
    check(tab.save() and b"checked" in csv_path.read_bytes(), "and saves over it on yes")

    writing["on"] = True
    other = d / "other.csv"
    other.write_bytes(b"a,b\r\n1,2\r\n")
    ro = viewer.open_file(other)
    check(not ro.save_btn.isEnabled() and ro.line.text().startswith("Read only")
          and ro.table.editTriggers() == UI.QAbstractItemView.EditTrigger.NoEditTriggers,
          "a CSV a run is still writing opens read-only, and says why")
    writing["on"] = False

    if np is not None:
        np.save(d / "tiff_src.npy", a)            # OpenCV writes the TIFFs: AstroProc's own Python doesn't have it
        sys.path.insert(0, str(HERE.parent.parent / "sample_data"))
        from run_samples import python_for
        write = ("import sys, cv2, numpy as np; d = sys.argv[1]; a = np.load(d + '/tiff_src.npy'); "
                 "cv2.imwrite(d + '/stack16.tif', (a * 65535).astype(np.uint16)); cv2.imwrite(d + '/stack32.tif', a)")
        got = subprocess.run([python_for("deepskyproc"), "-c", write, str(d)], capture_output=True, text=True)
        if "ModuleNotFoundError" in got.stderr:
            print("SKIP: OpenCV isn't installed (it writes the TIFFs here)")
        else:
            check(got.returncode == 0, f"the TIFFs are written {got.stderr[-300:]}")
            for name in ("stack16.tif", "stack32.tif"):
                t = viewer.open_file(d / name)
                check(t.item.pixmap().width() == 60 and "stretched" in t.lab.text(),
                      f"a {name[5:7]}-bit TIFF shows stretched for display")
    if fits is not None and np is not None:
        t = viewer.open_file(d / "compressed.fits")
        check(t.item.pixmap().width() == 60 and "SCI" in t.header.toPlainText() and not t.header.isHidden(),
              "a FITS picture shows with its header and parts beside it")

    answer["value"] = False
    tab.model.item(0, 2).setText("again")
    asked.clear()
    i = viewer.tabs.indexOf(tab)
    viewer.close_tab(i)
    check(asked and asked[-1][0] == "Close table" and viewer.tabs.indexOf(tab) < 0,
          "closing a table with unsaved edits asks to save first")
    n = viewer.tabs.count()
    (d / "unknown.xyz").write_bytes(b"?")
    viewer.open_file(d / "unknown.xyz")
    check(viewer.tabs.count() == n, "a kind the viewer doesn't show goes to the system's program, not a tab")
    viewer.close()
    check(viewer.tabs.count() == 0, "closing the window closes its tabs")

    from astrogui.ui.results_panel import ImageViewer
    iv = ImageViewer([str(d / "final.png"), str(d / "preview.jpg")], 0)
    iv.step(1)
    check(iv.index == 1 and iv.windowTitle() == "preview.jpg", "the stages' picture window still steps through pictures")

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)

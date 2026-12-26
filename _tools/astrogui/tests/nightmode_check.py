"""Night mode (#1253), with real Qt (offscreen): View ▸ Night mode (Ctrl+Shift+N) draws the whole window, its
dialogs, menus and tooltips in red only, and turning it off gives back exactly the same window.

* every tab, the main dialogs, a menu and a tooltip, drawn on the screen with night mode on: no pixel has more
  than NIGHT_LEAK (of 255) of green or blue, and each still shows something (its red isn't flat);
* a dialog opened while it is on is covered too, and a list scrolled under it draws as a full repaint does;
* off again: every tab is the same, pixel for pixel, and the palette and stylesheet are the ones from before;
* it is off at each start, its shortcut is free, and the Results tab says when it is on.

    python tests/nightmode_check.py

Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("QT_SCALE_FACTOR", None)
import realfonts  # noqa: E402,F401  (before the QApplication: it says where the fonts are)

try:
    import numpy as np
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QAction, QImage, QShortcut
    from PySide6.QtWidgets import QApplication, QDialog, QListWidget, QToolTip, QVBoxLayout
except ImportError as e:
    print("SKIP: PySide6 or numpy is not installed (%s)" % e)
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
from astrogui.ui import common  # noqa: E402

common.apply_dark_theme(app)


def settle(n=4):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.02)


def screen(win, activate: bool = True) -> np.ndarray:
    """What the window shows on the screen, as rows of (B, G, R, A): Qt's own grab of the window's backing
    store, which is what the system shows (a widget's grab() would draw it again instead). The window is made
    the active one first, since an inactive window draws its selection a shade darker."""
    if activate:            # not a menu or a tooltip: making them active closes them
        win.activateWindow()
    settle()
    win.repaint()
    settle()
    im = app.primaryScreen().grabWindow(win.winId()).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())
    return a[:, :im.width() * 4].reshape(im.height(), im.width(), 4).copy()


def red_only(a: np.ndarray, what: str) -> None:
    leak = int(max(a[..., 0].max(), a[..., 1].max())) if a.size else 0
    spread = int(a[..., 2].max()) - int(a[..., 2].min()) if a.size else 0
    check(a.size and leak <= common.NIGHT_LEAK and spread > 40,
          f"{what}: red only (green and blue at most {leak}, red from {a[..., 2].min()} to {a[..., 2].max()})")


# -- the whole window, with the gear and a tool
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
SUITE = HERE.parent.parent
if (SUITE / "astrocore").is_dir() and (SUITE / "sample_data" / "sample_gear.json").is_file():
    shutil.copytree(SUITE / "astrocore", tools_dir / "astrocore",
                    ignore=shutil.ignore_patterns(".venv", "__pycache__", "tests", "*.fits", "*.png"))
    shutil.copy2(SUITE / "sample_data" / "sample_gear.json", tools_dir / "astro_gear.json")
(lib / "_processed").mkdir()
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

from astrogui.ui.dialogs import AboutDialog  # noqa: E402
from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.resize(1300, 860)
w.show()
t0 = time.time()
while time.time() - t0 < 60 and (w._loading or not w.tools):
    app.processEvents()
    time.sleep(0.05)
settle()

check(not w.night_action.isChecked() and w.night is None, "night mode is off at the start")
check(w.night_action.shortcut().toString() == "Ctrl+Shift+N", "its shortcut is Ctrl+Shift+N")
keys = [a.shortcut().toString() for a in w.findChildren(QAction) if a is not w.night_action]
keys += [s.key().toString() for s in w.findChildren(QShortcut)]
check("Ctrl+Shift+N" not in keys, "no other action or shortcut of the window has Ctrl+Shift+N")
check("Ctrl+Shift+N" in w.night_action.toolTip(), "its tooltip names the shortcut")

pal0, sheet0 = app.palette(), app.styleSheet()
tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
msg0 = w.statusBar().currentMessage()
before = {}
for _ in range(2):          # twice round: the first showing of a tab can still settle its layout
    for i, name in enumerate(tabs):
        w.tabs.setCurrentIndex(i)
        before[name] = screen(w)
check(any(int(a[..., 0].max()) > 100 for a in before.values()), "the normal window has colour (blue) to take away")

# -- on
w.night_action.trigger()
check(w.night_action.isChecked() and w.night is not None and w.night.on, "View ▸ Night mode turns it on")
for i, name in enumerate(tabs):
    w.tabs.setCurrentIndex(i)
    red_only(screen(w), f"the {name} tab")
    if w.tabs.widget(i) is w.results_panel:
        check(w.results_panel.night_lab.isVisible() and "Night mode is on" in w.results_panel.night_lab.text(),
              "the Results tab says night mode is on")
t0 = time.perf_counter()
for _ in range(5):
    w.repaint()
    app.processEvents()
print(f"     (a full repaint of the window in night mode: {(time.perf_counter() - t0) / 5 * 1000:.0f} ms)")

about = AboutDialog(w.tools, w.tools_dir, w)            # opened after night mode was turned on
about.show()
red_only(screen(about), "the About box, opened while it is on")
about.close()
for fn, what in ((w.show_overview, "Library overview…"), (w.show_disk_use, "Disk use…")):
    dlg = fn()
    if dlg is not None:
        t0 = time.time()
        while time.time() - t0 < 20 and getattr(dlg, "_thread", None) is not None and dlg._thread.is_alive():
            settle(1)
        red_only(screen(dlg), f"the {what} dialog")
        dlg.close()
w.check_setup()
red_only(screen(w.doctor_dialog), "the Check setup dialog")
w.doctor_dialog.close()

menu = w.menuBar().actions()[0].menu()
menu.popup(w.mapToGlobal(QPoint(10, 10)))
red_only(screen(menu, False), "the File menu")
check(app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus), "menus show no icons meanwhile")
menu.hide()
QToolTip.showText(w.mapToGlobal(QPoint(40, 40)), "A tooltip, as AstroProc shows them", w)
settle()
tips = [t for t in app.topLevelWidgets() if t.inherits("QTipLabel") and t.isVisible()]
check(bool(tips), "a tooltip shows")
if tips:
    red_only(screen(tips[0], False), "a tooltip")
QToolTip.hideText()

# a scrolled list draws as a full repaint does (Qt may move what is on screen instead of drawing it again)
box = QDialog(w)
lw = QListWidget(box)
lw.addItems([f"Line {i}: M42, NGC 7000, the Moon" for i in range(300)])
QVBoxLayout(box).addWidget(lw)
box.resize(400, 300)
box.show()
settle()
lw.verticalScrollBar().setValue(37)
settle()
im = app.primaryScreen().grabWindow(box.winId()).toImage().convertToFormat(QImage.Format.Format_ARGB32)
scrolled = np.frombuffer(im.constBits(), np.uint8).copy()
again = screen(box)
check(np.array_equal(scrolled, again.reshape(-1)[:scrolled.size]) and scrolled.size == again.size,
      "a list scrolled in night mode shows the same as when drawn again")
red_only(again, "a list in a dialog")
box.close()

# -- off: exactly the same window
w.night_action.trigger()
check(not w.night_action.isChecked() and not w.night.on, "Ctrl+Shift+N again turns it off")
check(not w.results_panel.night_lab.isVisible(), "the Results tab's line is gone")
check(app.palette() == pal0 and app.styleSheet() == sheet0, "the palette and stylesheet are the ones from before")
check(not app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus), "menus show their icons again")
w.statusBar().showMessage(msg0)       # in place of "Night mode is off."
for i, name in enumerate(tabs):
    w.tabs.setCurrentIndex(i)
    after = screen(w)
    same = after.shape == before[name].shape and np.array_equal(after, before[name])
    check(same, f"the {name} tab is the same as before, pixel for pixel"
          + ("" if same else f" ({int((after != before[name]).any(axis=2).sum())} pixels differ)"))
check(all(c.graphicsEffect() is None for c in w.children() if hasattr(c, "graphicsEffect")),
      "no effect is left on the window")

# -- the red of a colour: its grey, scaled; nothing else
from astrogui.ui.nightmode import red_of, red_style  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402

c = red_of(QColor(222, 226, 232))
check(c.green() == 0 and c.blue() == 0 and 170 < c.red() <= common.NIGHT_RED, f"text becomes dim red ({c.name()})")
check(red_of(QColor(0, 0, 0)).name() == "#000000", "black stays black")
s = red_style("QToolTip { background-color: #30353e; color: white; }")
check("#30353e" not in s and "white" not in s and s.count("#") == 2, f"a stylesheet's colours are mapped ({s})")

w.close()
settle()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)

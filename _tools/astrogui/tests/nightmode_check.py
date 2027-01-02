"""Night mode (#1253), with real Qt (offscreen): View ▸ Night mode (Ctrl+Shift+N) draws the whole window, its
dialogs, menus and tooltips in red only, and turning it off gives back exactly the same window.

* every tab, the main dialogs, a menu and a tooltip, drawn on the screen with night mode on: no pixel has more
  than NIGHT_LEAK (of 255) of green or blue, and each still shows something (its red isn't flat);
* a dialog opened while it is on is covered too, and a list scrolled under it draws as a full repaint does;
* text can be read (#1550): in every tab and dialog, each label, button, box and field with text has at least the
  contrast its kind needs (NEED), measured on the screen with the fonts in tests/screenshots, and an empty check box
  and a field can be seen;
* nothing moves or changes its size (#1612);
* a combo box's list, a calendar and the suggestions under a field are red only and readable too;
* Ctrl+Shift+N, pressed: it works in the main window and, once for each press, with another window in front, one that has
  to be answered first included, with a menu or a list open, and that window looks the same after it (#1551);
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
import realfonts  # noqa: E402  (before the QApplication: it says where the fonts are)

# the contrast is measured on the letters: with thin strokes that never reach their full colour it would be the font's (#1587)
realfonts.use_bundled_fonts(Path(os.environ["ASTROGUI_HOME"]))

try:
    import numpy as np
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QAction, QImage, QKeyEvent, QPalette, QShortcut
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog,
                                   QDialogButtonBox, QLabel, QLineEdit, QListWidget, QPushButton, QRadioButton, QSlider,
                                   QToolTip, QVBoxLayout, QWidget)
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
app.setCursorFlashTime(0)        # a text cursor that blinks would make two pictures of one window differ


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


def contrast(a: float, b: float) -> float:
    """WCAG 2's contrast ratio of two reds (0-255, no green or blue)."""
    def lum(r):
        r /= 255
        return 0.2126 * (r / 12.92 if r <= 0.04045 else ((r + 0.055) / 1.055) ** 2.4)
    hi, lo = max(lum(a), lum(b)), min(lum(a), lum(b))
    return (hi + 0.05) / (lo + 0.05)


def places(win) -> list:
    """Where each part of the window is, and how large."""
    return [(type(x).__name__, x.mapTo(win, QPoint(0, 0)).toTuple(), x.size().toTuple()) for x in win.findChildren(QWidget) if x.isVisibleTo(win)]


# Pure red on black has 5.25 at most, so WCAG's 4.5 is within reach of plain text only.
NEED = {"text": 3.5, "muted": 2.8, "disabled": 1.7}


def kind_of(x) -> str:
    if not x.isEnabled():
        return "disabled"
    placeholder = isinstance(x, QLineEdit) and not x.text()
    return "muted" if placeholder or x.objectName() in ("muted", "empty") else "text"


def readable(win, what: str, a: np.ndarray | None = None) -> None:
    """Every label, button, box and field of the window that shows text, whole, stands out from what is behind it: its
    lightest or darkest strokes against its commonest red."""
    a = screen(win) if a is None else a
    twice = [x for x in win.findChildren(QWidget) if x.graphicsEffect() is not None and x.parentWidget() is not win
             and x.window() is win]
    check(not twice, f"{what}: nothing inside a part has a filter of its own ({len(twice)})")
    worst, bad, n = {}, [], 0
    for x in win.findChildren(QLabel) + win.findChildren(QAbstractButton) + win.findChildren(QLineEdit):
        text = x.text() or (x.placeholderText() if isinstance(x, QLineEdit) else "")
        if not text.strip() or not x.isVisibleTo(win) or (isinstance(x, QLabel) and "<" in text):
            continue        # rich text has colours of its own
        if x.visibleRegion().boundingRect() != x.rect() or x.width() < 12:
            continue        # partly scrolled out of view
        p = x.mapTo(win, QPoint(0, 0))
        r = a[p.y() + 3:p.y() + x.height() - 3, p.x() + 3:p.x() + x.width() - 3, 2]
        if r.size < 60:
            continue
        back = int(np.bincount(r.ravel()).argmax())
        c = max(contrast(float(np.sort(r.ravel())[-8]), back), contrast(float(np.sort(r.ravel())[7]), back))
        k = kind_of(x)
        n += 1
        worst[k] = min(worst.get(k, 99), c)
        if c < NEED[k]:
            bad.append(f"{type(x).__name__} {text[:30]!r} ({k}) {c:.1f}")
    said = ", ".join(f"{k} {v:.1f}" for k, v in sorted(worst.items()))
    check(n and not bad, f"{what}: {n} texts can be read (lowest contrast: {said})"
          + (f": too low in {len(bad)}: {'; '.join(bad[:6])}" if bad else ""))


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

from astrogui.core import linear, realsample  # noqa: E402
from astrogui.ui.dialogs import AboutDialog, AppSettingsDialog  # noqa: E402
from astrogui.ui.linear_dialog import LinearDialog  # noqa: E402
from astrogui.ui.sample_dialog import SampleDialog  # noqa: E402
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

w.progress._colour_bar("done")          # as after a run: green, a palette of the bar's own (#1576)
HIGH = QPalette.ColorRole.Highlight
bar0 = w.progress.bar.palette().color(HIGH)
check(bar0.name() == common.STATUS_COLOUR["done"], "the progress bar has its run's status colour")

pal0, sheet0 = app.palette(), app.styleSheet()
tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
msg0 = w.statusBar().currentMessage()
before, laid_out = {}, {}
for _ in range(2):          # twice round: the first showing of a tab can still settle its layout
    for i, name in enumerate(tabs):
        w.tabs.setCurrentIndex(i)
        before[name] = screen(w)
        laid_out[name] = places(w)
check(any(int(a[..., 0].max()) > 100 for a in before.values()), "the normal window has colour (blue) to take away")

# -- on
w.night_action.trigger()
check(w.night_action.isChecked() and w.night is not None and w.night.on, "View ▸ Night mode turns it on")
check(w.progress.bar.palette().color(HIGH) == bar0, "the progress bar keeps its status colour")
for i, name in enumerate(tabs):
    w.tabs.setCurrentIndex(i)
    a = screen(w)
    red_only(a, f"the {name} tab")
    readable(w, f"the {name} tab", a)
    if w.tabs.widget(i) is w.results_panel:
        check(w.results_panel.night_lab.isVisible() and "Night mode is on" in w.results_panel.night_lab.text(),
              "the Results tab says night mode is on")
        continue                                              # that line takes its room
    now = places(w)
    moved = [f"{b} -> {n[1:]}" for b, n in zip(laid_out[name], now, strict=False) if b != n]
    check(not moved and len(now) == len(laid_out[name]), f"the {name} tab: every part is where it was, and as large ({len(moved)} moved: {moved[:3]})")
t0 = time.perf_counter()
for _ in range(5):
    w.repaint()
    app.processEvents()
print(f"     (a full repaint of the window in night mode: {(time.perf_counter() - t0) / 5 * 1000:.0f} ms)")


def stands_out(a: np.ndarray, what: str) -> None:
    r = a[..., 2]
    c = contrast(float(np.sort(r.ravel())[-20]), int(np.bincount(r.ravel()).argmax()))
    check(c >= NEED["text"], f"{what}: its text can be read (contrast {c:.1f})")


about = AboutDialog(w.tools, w.tools_dir, w)            # opened after night mode was turned on
about.show()
red_only(screen(about), "the About box, opened while it is on")
readable(about, "the About box")
about.close()
sets = AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {}, parent=w)
sets.show()
red_only(screen(sets), "AstroProc settings")
readable(sets, "AstroProc settings")
sets.close()
pick = SampleDialog([(s, "" if i else "Its tool isn't set up yet.") for i, s in enumerate(realsample.read_sets(SUITE))], ("Deep-sky processing", ""),
                    tools_dir.parent / "samples", w)
pick.show()
red_only(screen(pick), "Try the sample")
readable(pick, "Try the sample")
pick.close()
own = LinearDialog("M 42", [linear.Picture(of, "300mm", (lib / f"{of}.fits",), "Stacked", "The stretch", i == 0) for i, of in enumerate(("All nights", "Ready"))], w)
own.show()
red_only(screen(own), "Finish it yourself…")
readable(own, "Finish it yourself…")
cards = own.list.geometry()
stands_out(screen(own)[cards.top():cards.bottom(), cards.left():cards.right()], "its cards")
own.close()
for fn, what in ((w.show_overview, "Library overview…"), (w.show_disk_use, "Disk use…")):
    dlg = fn()
    if dlg is not None:
        t0 = time.time()
        while time.time() - t0 < 20 and getattr(dlg, "_thread", None) is not None and dlg._thread.is_alive():
            settle(1)
        red_only(screen(dlg), f"the {what} dialog")
        readable(dlg, f"the {what} dialog")
        dlg.close()
w.check_setup()
red_only(screen(w.doctor_dialog), "the Check setup dialog")
readable(w.doctor_dialog, "the Check setup dialog")
w.doctor_dialog.close()


menu = w.menuBar().actions()[0].menu()
menu.popup(w.mapToGlobal(QPoint(10, 10)))
red_only(screen(menu, False), "the File menu")
stands_out(screen(menu, False), "the File menu")
check(app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus), "menus show no icons meanwhile")
menu.hide()
QToolTip.showText(w.mapToGlobal(QPoint(40, 40)), "A tooltip, as AstroProc shows them", w)
settle()
tips = [t for t in app.topLevelWidgets() if t.inherits("QTipLabel") and t.isVisible()]
check(bool(tips), "a tooltip shows")
if tips:
    red_only(screen(tips[0], False), "a tooltip")
    stands_out(screen(tips[0], False), "a tooltip")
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

# the controls one by one, and the windows they open
box = QDialog(w)
lay = QVBoxLayout(box)
combo, date, field = QComboBox(), QDateEdit(), QLineEdit()
combo.addItems(["M42", "NGC 7000", "the Moon"])
date.setCalendarPopup(True)
field.setCompleter(QCompleter(["Copernicus", "Clavius", "Tycho"], field))
empty, off, radio, main = QCheckBox("empty"), QCheckBox("empty, disabled"), QRadioButton("empty"), QPushButton("Run now")
off.setEnabled(False)
main.setObjectName("primary")
for x in (combo, date, field, empty, off, radio, main):
    lay.addWidget(x)
slide = QSlider(Qt.Orientation.Horizontal)
slide.setRange(0, 2)
slide.setValue(1)
lay.addWidget(slide)
lay.addWidget(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel))
failed = QLabel("Failed")
failed.setStyleSheet(f"color: {common.STATUS_COLOUR['failed']}")
lay.addWidget(failed)
box.show()
a = screen(box)
red_only(a, "a dialog of controls")
readable(box, "a dialog of controls", a)
for x, need in ((empty, 1.7), (radio, 1.7), (off, 1.15)):
    p = x.mapTo(box, QPoint(0, 0))
    r = a[p.y():p.y() + x.height(), p.x():p.x() + 16, 2]
    c = contrast(int(r.max()), int(np.bincount(r.ravel()).argmax()))
    check(c >= need, f"the box or ring of {type(x).__name__} {x.text()!r} can be seen ({c:.1f})")
p = slide.mapTo(box, QPoint(0, 0))
r = a[p.y():p.y() + slide.height(), p.x() + slide.width() // 2 - 3:p.x() + slide.width() // 2 + 4, 2]
c = contrast(int(np.median(r[r.shape[0] // 2])), int(a[p.y() + 1, p.x() + 1, 2]))
check(c >= 1.7, f"a slider's handle can be seen ({c:.1f})")
p = field.mapTo(box, QPoint(0, 0))
inside, around = int(a[p.y() + 5, p.x() + field.width() - 8, 2]), int(a[p.y() + 5, 3, 2])
check(inside - around >= 12, f"an empty field is lighter than the window round it (red {inside} on {around})")


def popups() -> list:
    return [t for t in app.topLevelWidgets() if t.isVisible() and t not in (w, box) and t.width() > 20]


for opener, what in ((combo.showPopup, "a combo box's list"),
                     (lambda: QTest.mouseClick(date, Qt.MouseButton.LeftButton, pos=QPoint(date.width() - 6, 8)),
                      "a calendar"),
                     (lambda: (field.setFocus(), QTest.keyClicks(field, "C")), "the suggestions under a field")):
    opener()
    settle(10)
    pops = popups()
    check(len(pops) == 1, f"{what} opens")
    for t in pops:
        red_only(screen(t, False), what)
        stands_out(screen(t, False), what)
        t.hide()
    settle()
box.close()

# -- off: exactly the same window
w.night_action.trigger()
check(not w.night_action.isChecked() and not w.night.on, "Ctrl+Shift+N again turns it off")
check(not w.results_panel.night_lab.isVisible(), "the Results tab's line is gone")
check(app.palette() == pal0 and app.styleSheet() == sheet0, "the palette and stylesheet are the ones from before")
check(not app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus), "menus show their icons again")
check(w.progress.bar.palette().color(HIGH) == bar0, "the progress bar still has its status colour")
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
check(c.green() == 0 and c.blue() == 0 and c.red() >= 240, f"text becomes nearly full red ({c.name()})")
points = [y for _x, y in common.NIGHT_CURVE]
check(points == sorted(points) and common.NIGHT_CURVE[0][0] == 0 and common.NIGHT_CURVE[-1][0] == 255,
      "the curve covers every grey and never turns back")
check(red_of(QColor(0, 0, 0)).name() == "#000000", "black stays black")
s = red_style("QToolTip { background-color: #30353e; color: white; }")
check("#30353e" not in s and "white" not in s and s.count("#") == 2, f"a stylesheet's colours are mapped ({s})")

# -- the keys, pressed as the system sends them, in every window (#1551)
def press(win, repeat: bool = False) -> int:
    """Ctrl+Shift+N to the window that is in front; returns how often night mode changed, and leaves it off."""
    seen = []
    w.night_action.toggled.connect(seen.append)
    mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    if repeat:          # a key held down, as Qt gives it to the control in front
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_N, mods, "N", True)
        app.sendEvent(win.focusWidget() or win, ev)
    else:
        QTest.keyClick(win.windowHandle(), Qt.Key.Key_N, mods)
    settle()
    w.night_action.toggled.disconnect(seen.append)
    if w.night_action.isChecked():
        w.night_action.trigger()
        settle()
    return len(seen)


w.activateWindow()
settle()
check(press(w) == 1, "Ctrl+Shift+N, pressed in the main window, turns night mode on once")


def in_front(dlg, what: str) -> None:
    dlg.show()
    dlg.activateWindow()
    settle()
    was = screen(dlg)
    n = press(dlg)
    check(n == 1, f"... and with {what} in front ({n} times)")
    check(press(dlg, repeat=True) == 0, f"... but not again and again while it is held down in {what}")
    now = screen(dlg)
    check(was.shape == now.shape and np.array_equal(was, now), f"{what} looks the same after it")


w.show_help()
in_front(w.help_window, "the Help window")
w.help_window.close()
w.check_setup()
in_front(w.doctor_dialog, "Check setup")
w.doctor_dialog.close()
sets = AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {}, parent=w)
sets.setModal(True)
in_front(sets, "a dialog that has to be answered first (AstroProc settings)")
sets.close()
box = QDialog(w)
box.setModal(True)
combo = QComboBox()
combo.addItems(["M42", "NGC 7000"])
QVBoxLayout(box).addWidget(combo)
box.show()
settle()
combo.showPopup()
settle(10)
pops = [t for t in app.topLevelWidgets() if t.isVisible() and t not in (w, box) and t.width() > 20]
check(len(pops) == 1 and press(pops[0]) == 1, "... and with a combo box's list open")
combo.hidePopup()
box.close()
menu.popup(w.mapToGlobal(QPoint(10, 10)))
settle()
check(press(menu) == 1, "... and with a menu open")
menu.hide()

w.close()
settle()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)

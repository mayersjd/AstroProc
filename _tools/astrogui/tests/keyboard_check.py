"""The window from the keyboard alone (#1700), with real Qt (offscreen) and the made-up library of screenshots_check.py.

* Tab stops at every control of every tab, and Shift+Tab goes back through them;
* they come from top to bottom, whenever they were made: the sliders of a picture in the Finish tab, a tool's settings;
* Tab goes on from an empty command line, and completes the word in one with text;
* each control has a name that a screen reader can say.

    python tests/keyboard_check.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(tempfile.mkdtemp(prefix="astrogui_home_"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.update(ASTROGUI_HOME=str(HOME), ASTROGUI_NO_OPEN="1")
sys.path[:0] = [str(HERE.parent), str(HERE)]

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractButton, QAbstractScrollArea, QAbstractItemView, QApplication, QLabel, QPlainTextEdit, QTabBar, QWidget
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from screenshots_check import make_library  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
tools, lib = make_library(HOME / "made")
(HOME / "settings.json").write_text(json.dumps({"tools_dir": str(tools), "library": str(lib), "tour_seen": 99, "update_check": False}))
from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.resize(1300, 900)
w.show()
end = time.time() + 60
while (w._loading or not w.tools) and time.time() < end:
    app.processEvents()
    time.sleep(0.02)
w.activateWindow()
line = next(c for c in w.findChildren(QWidget) if c.accessibleName() == "Command line")


def said(c: QWidget) -> str:
    """What a screen reader has to go by: the control's own words, its name, or the label beside it."""
    words = c.text() if isinstance(c, QAbstractButton) else ""
    label = next((lab.text() for lab in w.findChildren(QLabel) if lab.buddy() is c), "")
    return c.accessibleName() or words or label


def one_of(c: QWidget) -> list[QWidget]:
    """The buttons that c is one of when only one of them can be on: Tab stops at one, and the arrow keys go to the others."""
    if not isinstance(c, QAbstractButton) or not c.isCheckable():
        return []
    if c.group() is not None:
        return c.group().buttons() if c.group().exclusive() else []
    return [b for b in c.parent().findChildren(QAbstractButton) if b.autoExclusive() and b.group() is None] if c.autoExclusive() else []


def stops(page: QWidget) -> list[QWidget]:
    return [c for c in page.findChildren(QWidget) if c.isVisible() and c.isEnabled() and c.focusProxy() is None and c.window() is w
            and not isinstance(c.parent(), QTabBar)
            and (c.focusPolicy() & Qt.FocusPolicy.TabFocus) == Qt.FocusPolicy.TabFocus]


def press(key=Qt.Key.Key_Tab, mod=Qt.KeyboardModifier.NoModifier) -> QWidget:
    QTest.keyClick(app.focusWidget() or w, key, mod)
    return app.focusWidget()


def round_trip(page: QWidget) -> list[QWidget]:
    """Every control that Tab stops at, from the command line until it is back there."""
    line.clear()
    line.setFocus()
    got = []
    for _ in range(600):
        f = press()
        if f is line:
            break
        if not got or got[-1] is not f:             # (a table goes through its own cells first)
            got.append(f)
    return got


def visit(name: str, page: QWidget) -> list[QWidget]:
    want, got = stops(page), round_trip(page)
    missed = [f"{type(c).__name__} {said(c)!r}" for c in want if c not in got and not set(one_of(c)) & set(got)]
    check(want and not missed, f"{name}: Tab stops at all of its {len(want)} controls {missed[:5]}")
    silent = [f"{type(c).__name__} {c.toolTip()[:40]!r}" for c in want if not said(c) and not isinstance(c, (QTabBar, QLabel))
              and (not isinstance(c, QAbstractScrollArea) or isinstance(c, (QAbstractItemView, QPlainTextEdit)))]
    check(not silent, f"{name}: a screen reader can name each {silent[:9]}")
    return got


for tool in ("fakeproc", "astroplan"):
    row = next(i for i in range(w.tool_list.count()) if w.tool_list.item(i).data(Qt.ItemDataRole.UserRole) == tool)
    w.tool_list.setCurrentRow(row)
    for i in range(w.tabs.count()):
        if not w.tabs.isTabEnabled(i):
            continue
        w.tabs.setCurrentIndex(i)
        for _ in range(20):
            app.processEvents()
            time.sleep(0.02)
        visit(f"{w.tabs.tabText(i)} ({tool})", w.tabs.currentWidget())

# the sliders of a picture, made when it is opened
number = {"help": "What it does", "type": "float", "min": 0, "max": 1, "step": 0.05, "value": 0.4}
page = w.finish_panel.page
w.tabs.setCurrentWidget(next(w.tabs.widget(i) for i in range(w.tabs.count()) if w.tabs.tabText(i) == "Finish"))
w.finish_panel.pages.setCurrentWidget(page)
page.run_folder, page.tool = HOME, w.tools["fakeproc"]
page._fill({"looks": [{"name": "red", "title": "Red", "made": True}], "size": [800, 400], "scale": 0.5, "object": "M 0", "presets": True,
            "settings": {"a.level": 0.4, "a.glow": 0.4, "finish.looks": ["red"]},
            "groups": [{"name": g, "title": g, "text": "", "looks": [], "recipe": False, "edits": [{**number, "key": f"a.{k}", "label": k}]}
                       for g, k in (("Brightness", "level"), ("Glow", "glow"))]})
app.processEvents()
got = visit("Finish, with a picture", w.tabs.currentWidget())
rows = [c for c in got for r in page.rows if c in (r.number, r.slider)]
check(rows == [c for r in page.rows for c in (r.number, r.slider)], f"its sliders in their order on the page ({len(rows)})")
check(got.index(rows[-1]) < got.index(page.presets_btn), "and before the buttons under them")
check(all(said(c) in ("level", "glow") for c in rows), "a slider and its number box are named after what they change")
line.setFocus()
back = [press(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier) for _ in range(len(got))]
check(all(c in back for c in rows), "Shift+Tab goes back through them")

line.setText("fakeproc run --mo")
line.setCursorPosition(len(line.text()))
line.setFocus()
check(press() is line and line.text() == "fakeproc run --mode ", "with something typed, Tab completes it")

w.close()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
